import 'dart:async';
import 'dart:io';
import 'package:flutter/foundation.dart';
import 'engine_client.dart';

enum TransferDirection { upload, download }

enum TransferStatus { queued, running, completed, failed, cancelled }

enum TransferFilter { all, active, queue, recent }

@immutable
class TransferItem {
  final String id;
  final String name;
  final TransferDirection direction;
  final TransferStatus status;
  final int bytesTransferred;
  final int totalBytes;
  final String localPath;
  final String remotePath;
  final String savedUri;
  final String error;
  final bool isFolderZip;
  final DateTime createdAt;

  const TransferItem({
    required this.id,
    required this.name,
    required this.direction,
    required this.status,
    required this.createdAt,
    this.bytesTransferred = 0,
    this.totalBytes = 0,
    this.localPath = '',
    this.remotePath = '',
    this.savedUri = '',
    this.error = '',
    this.isFolderZip = false,
  });

  double? get progress {
    if (status == TransferStatus.completed) return 1.0;
    if (totalBytes <= 0) return null;
    return (bytesTransferred / totalBytes).clamp(0.0, 1.0);
  }

  bool get isActive => status == TransferStatus.running;
  bool get isQueued => status == TransferStatus.queued;
  bool get isRecent =>
      status == TransferStatus.completed ||
      status == TransferStatus.failed ||
      status == TransferStatus.cancelled;

  TransferItem copyWith({
    TransferStatus? status,
    int? bytesTransferred,
    int? totalBytes,
    String? localPath,
    String? savedUri,
    String? error,
  }) {
    return TransferItem(
      id: id,
      name: name,
      direction: direction,
      status: status ?? this.status,
      createdAt: createdAt,
      bytesTransferred: bytesTransferred ?? this.bytesTransferred,
      totalBytes: totalBytes ?? this.totalBytes,
      localPath: localPath ?? this.localPath,
      remotePath: remotePath,
      savedUri: savedUri ?? this.savedUri,
      error: error ?? this.error,
      isFolderZip: isFolderZip,
    );
  }
}

typedef DownloadSaver = Future<String> Function(String localPath, String fileName);

/// Persistent in-memory transfer queue that keeps running uploads/downloads
/// even when the user leaves the Transfers screen.
class TransferManager {
  final EngineClient client;
  final ValueNotifier<List<TransferItem>> transfers =
      ValueNotifier<List<TransferItem>>(const []);

  final Map<String, Directory> _downloadDirs = {};
  final Map<String, DownloadSaver?> _downloadSavers = {};
  final Set<String> _cancelledIds = {};
  bool _pumping = false;
  int _seq = 0;

  TransferManager(this.client);

  int get activeCount =>
      transfers.value.where((t) => t.isActive || t.isQueued).length;

  List<TransferItem> filtered(TransferFilter filter) {
    final items = transfers.value;
    switch (filter) {
      case TransferFilter.all:
        return items;
      case TransferFilter.active:
        return items.where((t) => t.isActive).toList();
      case TransferFilter.queue:
        return items.where((t) => t.isQueued).toList();
      case TransferFilter.recent:
        return items.where((t) => t.isRecent).toList();
    }
  }

  String _nextId() => 'tr-${DateTime.now().microsecondsSinceEpoch}-${++_seq}';

  void _updateItem(String id, TransferItem Function(TransferItem) transform) {
    final list = List<TransferItem>.from(transfers.value);
    final idx = list.indexWhere((t) => t.id == id);
    if (idx < 0) return;
    list[idx] = transform(list[idx]);
    transfers.value = List.unmodifiable(list);
  }

  Future<String> enqueueUpload({
    required File file,
    required String name,
    required String remoteRelPath,
  }) async {
    int size = 0;
    try {
      size = await file.length();
    } catch (_) {}
    final id = _nextId();
    final item = TransferItem(
      id: id,
      name: name,
      direction: TransferDirection.upload,
      status: TransferStatus.queued,
      totalBytes: size,
      localPath: file.path,
      remotePath: remoteRelPath,
      createdAt: DateTime.now(),
    );
    transfers.value = List.unmodifiable([item, ...transfers.value]);
    unawaited(_pumpQueue());
    return id;
  }

  String enqueueDownload({
    required String remoteRelPath,
    required Directory destDir,
    bool isFolderZip = false,
    String? displayName,
    DownloadSaver? saveToDownloads,
  }) {
    final id = _nextId();
    final raw = remoteRelPath.replaceAll('\\', '/').split('/').last;
    final baseName = (raw.isEmpty || raw == '.') ? 'project' : raw;
    final label = displayName ??
        (isFolderZip
            ? (baseName.endsWith('.zip') ? baseName : '$baseName.zip')
            : baseName);
    _downloadDirs[id] = destDir;
    _downloadSavers[id] = saveToDownloads;
    final item = TransferItem(
      id: id,
      name: label,
      direction: TransferDirection.download,
      status: TransferStatus.queued,
      remotePath: remoteRelPath,
      isFolderZip: isFolderZip,
      createdAt: DateTime.now(),
    );
    transfers.value = List.unmodifiable([item, ...transfers.value]);
    unawaited(_pumpQueue());
    return id;
  }

  void cancel(String id) {
    _cancelledIds.add(id);
    _updateItem(id, (item) {
      if (item.status == TransferStatus.queued ||
          item.status == TransferStatus.running) {
        return item.copyWith(status: TransferStatus.cancelled, error: '');
      }
      return item;
    });
  }

  void retry(String id) {
    _cancelledIds.remove(id);
    _updateItem(id, (item) {
      if (item.status == TransferStatus.failed ||
          item.status == TransferStatus.cancelled) {
        return item.copyWith(
          status: TransferStatus.queued,
          bytesTransferred: 0,
          error: '',
        );
      }
      return item;
    });
    unawaited(_pumpQueue());
  }

  void clearFinished() {
    final remaining = transfers.value.where((t) => !t.isRecent).toList();
    transfers.value = List.unmodifiable(remaining);
  }

  Future<void> _pumpQueue() async {
    if (_pumping) return;
    _pumping = true;
    try {
      while (true) {
        final next = transfers.value
            .where((t) => t.status == TransferStatus.queued)
            .toList();
        if (next.isEmpty) break;
        // Process FIFO (oldest queued item first).
        final item = next.last;
        if (_cancelledIds.contains(item.id)) {
          _updateItem(
            item.id,
            (cur) => cur.copyWith(status: TransferStatus.cancelled),
          );
          continue;
        }
        await _runItem(item);
      }
    } finally {
      _pumping = false;
    }
  }

  Future<void> _runItem(TransferItem item) async {
    _updateItem(
      item.id,
      (cur) => cur.copyWith(status: TransferStatus.running, error: ''),
    );
    try {
      if (item.direction == TransferDirection.upload) {
        final res = await client.uploadFileToPc(
          File(item.localPath),
          item.remotePath,
          onProgress: (sent, total) {
            if (_cancelledIds.contains(item.id)) return;
            _updateItem(
              item.id,
              (cur) => cur.copyWith(
                bytesTransferred: sent,
                totalBytes: total > 0 ? total : cur.totalBytes,
              ),
            );
          },
        );
        if (_cancelledIds.contains(item.id)) return;
        if (res['ok'] == true) {
          _updateItem(
            item.id,
            (cur) => cur.copyWith(
              status: TransferStatus.completed,
              bytesTransferred:
                  cur.totalBytes > 0 ? cur.totalBytes : cur.bytesTransferred,
            ),
          );
        } else {
          _updateItem(
            item.id,
            (cur) => cur.copyWith(
              status: TransferStatus.failed,
              error: (res['error'] ?? 'Αποτυχία αποστολής').toString(),
            ),
          );
        }
      } else {
        final destDir = _downloadDirs[item.id] ?? Directory.systemTemp;
        final res = await client.downloadFileFromPc(
          item.remotePath,
          destDir,
          isFolderZip: item.isFolderZip,
          onProgress: (received, total) {
            if (_cancelledIds.contains(item.id)) return;
            _updateItem(
              item.id,
              (cur) => cur.copyWith(
                bytesTransferred: received,
                totalBytes: total > 0 ? total : cur.totalBytes,
              ),
            );
          },
        );
        if (_cancelledIds.contains(item.id)) return;
        if (res['ok'] == true) {
          final localPath = (res['path'] ?? '').toString();
          final fileName = (res['fileName'] ?? item.name).toString();
          final size = (res['size'] as num?)?.toInt() ?? item.bytesTransferred;
          String savedUri = localPath;
          final saver = _downloadSavers[item.id];
          if (saver != null && localPath.isNotEmpty) {
            try {
              final uri = await saver(localPath, fileName);
              if (uri.isNotEmpty) savedUri = uri;
            } catch (_) {}
          }
          _updateItem(
            item.id,
            (cur) => cur.copyWith(
              status: TransferStatus.completed,
              bytesTransferred: size,
              totalBytes: size,
              localPath: localPath,
              savedUri: savedUri,
            ),
          );
        } else {
          _updateItem(
            item.id,
            (cur) => cur.copyWith(
              status: TransferStatus.failed,
              error: (res['error'] ?? 'Αποτυχία λήψης').toString(),
            ),
          );
        }
      }
    } catch (e) {
      if (!_cancelledIds.contains(item.id)) {
        _updateItem(
          item.id,
          (cur) => cur.copyWith(
            status: TransferStatus.failed,
            error: e.toString(),
          ),
        );
      }
    }
  }

  void dispose() {
    transfers.dispose();
  }
}

String formatTransferBytes(int bytes) {
  if (bytes <= 0) return '0 B';
  if (bytes < 1024) return '$bytes B';
  if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(1)} KB';
  return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
}
