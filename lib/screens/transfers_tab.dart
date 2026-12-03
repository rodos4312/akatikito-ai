part of '../main.dart';

extension _TransfersScreenExt on _AkatikitoMobileAppState {
  void _openTransfersScreen(BuildContext ctx) {
    if (_client.hasPcConnection) {
      _refreshPcProjects();
      if (_client.usePcCore) {
        _refreshTree(_currentTreePath);
      }
    }
    Navigator.of(ctx).push(
      MaterialPageRoute<void>(
        builder: (_) => _TransfersPage(state: this),
      ),
    );
  }

  Future<void> _enqueueMultiUpload(FileType type) async {
    if (!_client.hasPcConnection) {
      _toast('⚠️ Χρειάζεται σύζευξη με το PC πρώτα (QR).');
      return;
    }
    try {
      // compressionQuality: 0 preserves original bytes for photos & videos (MEU pattern).
      final picked = await FilePicker.platform.pickFiles(
        type: type,
        allowMultiple: true,
        withData: false,
        compressionQuality: 0,
      );
      if (picked == null || picked.files.isEmpty) return;
      final prefix = _client.usePcCore && _currentTreePath != '.' && _currentTreePath.isNotEmpty
          ? _currentTreePath
          : 'from_mobile';
      int added = 0;
      for (final f in picked.files) {
        final path = f.path;
        if (path == null || path.isEmpty) continue;
        await _transferManager.enqueueUpload(
          file: File(path),
          name: f.name,
          remoteRelPath: '$prefix/${f.name}',
        );
        added++;
      }
      if (added > 0) {
        _toast('📤 Προστέθηκαν $added αρχεία στην ουρά αποστολής.');
      }
    } catch (e) {
      _toast('⚠️ $e');
    }
  }

  void _enqueuePcDownload(String remotePath, {bool isFolderZip = false}) {
    if (!_client.hasPcConnection) {
      _toast('⚠️ Χρειάζεται σύζευξη με το PC πρώτα.');
      return;
    }
    final baseDir = _client.localWorkspace.isNotEmpty
        ? Directory('${_client.localWorkspace}/downloads')
        : Directory('${Directory.systemTemp.path}/akatikito_downloads');
    _transferManager.enqueueDownload(
      remoteRelPath: remotePath,
      destDir: baseDir,
      isFolderZip: isFolderZip,
      saveToDownloads: (localPath, fileName) async {
        try {
          const ch = MethodChannel('akatikito/engine');
          final saved = await ch.invokeMethod<dynamic>('saveToDownloads', {
            'sourcePath': localPath,
            'fileName': fileName,
          });
          if (saved is Map && saved['ok'] == true) {
            return (saved['uri'] ?? localPath).toString();
          }
        } catch (_) {}
        return localPath;
      },
    );
    _toast(isFolderZip ? '📦 Προστέθηκε ZIP στην ουρά λήψης.' : '📥 Προστέθηκε στην ουρά λήψης.');
  }

  Future<void> _openTransferUri(String uri, {bool share = false}) async {
    if (uri.isEmpty) return;
    try {
      const ch = MethodChannel('akatikito/engine');
      final res = await ch.invokeMethod<dynamic>('openUri', {
        'uri': uri,
        'share': share,
      });
      if (res is Map && res['ok'] != true && res['error'] != null) {
        _toast('⚠️ ${res['error']}');
      }
    } catch (e) {
      _toast('⚠️ $e');
    }
  }
}

class _TransfersPage extends StatefulWidget {
  final _AkatikitoMobileAppState state;
  const _TransfersPage({required this.state});

  @override
  State<_TransfersPage> createState() => _TransfersPageState();
}

class _TransfersPageState extends State<_TransfersPage> {
  TransferFilter _filter = TransferFilter.all;
  bool _checkingPc = false;
  bool _pcReachable = false;

  @override
  void initState() {
    super.initState();
    _pcReachable = widget.state._pcOnline;
    _probePc();
  }

  Future<void> _probePc() async {
    if (!widget.state._client.hasPcConnection) return;
    setState(() => _checkingPc = true);
    final ok = await widget.state._client.probeBestPcUrl();
    if (!mounted) return;
    setState(() {
      _pcReachable = ok;
      _checkingPc = false;
    });
    if (ok) {
      await widget.state._refreshPcProjects();
      if (mounted) setState(() {});
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = widget.state;
    final cs = Theme.of(context).colorScheme;
    final hasPc = s._client.hasPcConnection;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Μεταφορές'),
        actions: [
          IconButton(
            tooltip: 'Ανανέωση',
            onPressed: _checkingPc ? null : _probePc,
            icon: _checkingPc
                ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.refresh_rounded),
          ),
        ],
      ),
      body: SafeArea(
        top: false,
        child: ValueListenableBuilder<List<TransferItem>>(
          valueListenable: s._transferManager.transfers,
          builder: (context, allItems, _) {
            final activeCount = allItems.where((t) => t.isActive).length;
            final queueCount = allItems.where((t) => t.isQueued).length;
            final recentCount = allItems.where((t) => t.isRecent).length;
            final visible = s._transferManager.filtered(_filter);

            return ListView(
              padding: const EdgeInsets.all(16),
              children: [
                // 1. PC Connection Header Card
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Row(
                          children: [
                            Icon(
                              Icons.circle,
                              size: 11,
                              color: !hasPc
                                  ? Colors.amberAccent
                                  : (_pcReachable ? Colors.greenAccent.shade400 : Colors.redAccent),
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: Text(
                                !hasPc
                                    ? 'Χρειάζεται σύζευξη PC (QR)'
                                    : (_pcReachable
                                        ? 'PC Online · ${s._client.pcUrl.contains('100.') ? 'Tailscale' : 'LAN'}'
                                        : 'PC Εκτός σύνδεσης'),
                                style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 14.5),
                              ),
                            ),
                            if (!hasPc)
                              FilledButton.tonalIcon(
                                onPressed: () async {
                                  await s._openQrScanner(context);
                                  await _probePc();
                                },
                                icon: const Icon(Icons.qr_code_scanner, size: 16),
                                label: const Text('QR'),
                              ),
                          ],
                        ),
                        if (hasPc && s._pcRecentProjects.isNotEmpty) ...[
                          const SizedBox(height: 10),
                          DropdownButtonFormField<String>(
                            value: s._pcRecentProjects.contains(s._pcCurrentProject)
                                ? s._pcCurrentProject
                                : s._pcRecentProjects.first,
                            isExpanded: true,
                            decoration: const InputDecoration(
                              labelText: '📁 Ενεργό Project PC',
                              border: OutlineInputBorder(),
                              isDense: true,
                            ),
                            items: s._pcRecentProjects.map((p) {
                              final norm = p.replaceAll('\\', '/').replaceAll(RegExp(r'/+$'), '');
                              final label = norm.contains('/') ? norm.split('/').last : norm;
                              return DropdownMenuItem(
                                value: p,
                                child: Text(label, overflow: TextOverflow.ellipsis),
                              );
                            }).toList(),
                            onChanged: (v) async {
                              if (v != null && v != s._pcCurrentProject) {
                                await s._switchPcProject(v);
                                if (mounted) setState(() {});
                              }
                            },
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 12),

                // 2. Send Actions (Files + Original-quality Media)
                Row(
                  children: [
                    Expanded(
                      child: FilledButton.icon(
                        onPressed: hasPc ? () => s._enqueueMultiUpload(FileType.any) : null,
                        icon: const Icon(Icons.upload_file_rounded, size: 18),
                        label: const Text('Αρχεία'),
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: OutlinedButton.icon(
                        onPressed: hasPc ? () => s._enqueueMultiUpload(FileType.media) : null,
                        icon: const Icon(Icons.photo_library_outlined, size: 18),
                        label: const Text('Φωτό / Βίντεο'),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 14),

                // 3. Filter Pills (All / Active / Queue / Recent)
                SingleChildScrollView(
                  scrollDirection: Axis.horizontal,
                  child: Row(
                    children: [
                      _filterChip('Όλα (${allItems.length})', TransferFilter.all),
                      const SizedBox(width: 6),
                      _filterChip('Ενεργές ($activeCount)', TransferFilter.active),
                      const SizedBox(width: 6),
                      _filterChip('Ουρά ($queueCount)', TransferFilter.queue),
                      const SizedBox(width: 6),
                      _filterChip('Πρόσφατα ($recentCount)', TransferFilter.recent),
                      if (recentCount > 0) ...[
                        const SizedBox(width: 8),
                        TextButton(
                          onPressed: s._transferManager.clearFinished,
                          child: const Text('Καθαρισμός'),
                        ),
                      ],
                    ],
                  ),
                ),
                const SizedBox(height: 10),

                // 4. Queue Items
                if (visible.isEmpty)
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(20),
                      child: Text(
                        'Δεν υπάρχουν μεταφορές σε αυτή την κατηγορία.\nΕπίλεξε «Αρχεία» ή «Φωτό / Βίντεο» για αποστολή στο PC.',
                        textAlign: TextAlign.center,
                        style: TextStyle(fontSize: 13, color: cs.onSurfaceVariant),
                      ),
                    ),
                  )
                else
                  for (final item in visible) _buildTransferCard(context, item),

                const SizedBox(height: 16),

                // 5. Download from PC Folder Browser (live synced via _dataRevision)
                if (hasPc && _pcReachable) ...[
                  const Divider(),
                  ValueListenableBuilder<int>(
                    valueListenable: s._dataRevision,
                    builder: (context, _, __) {
                      final parentPath = s._currentTreePath == '.' || !s._currentTreePath.contains('/')
                          ? '.'
                          : s._currentTreePath.substring(0, s._currentTreePath.lastIndexOf('/'));
                      return ExpansionTile(
                        initiallyExpanded: true,
                        tilePadding: EdgeInsets.zero,
                        leading: Icon(Icons.download_rounded, color: cs.primary),
                        title: const Text('Λήψη αρχείου από PC', style: TextStyle(fontWeight: FontWeight.w600)),
                        trailing: TextButton.icon(
                          onPressed: () => s._enqueuePcDownload(s._currentTreePath, isFolderZip: true),
                          icon: const Icon(Icons.folder_zip_outlined, size: 16),
                          label: const Text('ZIP'),
                        ),
                        children: [
                          if (s._currentTreePath != '.')
                            ListTile(
                              dense: true,
                              contentPadding: const EdgeInsets.symmetric(horizontal: 4),
                              leading: const Icon(Icons.arrow_upward_rounded, size: 19),
                              title: Text('.. (${s._currentTreePath})', maxLines: 1, overflow: TextOverflow.ellipsis),
                              onTap: () => s._refreshTree(parentPath),
                            ),
                          if (s._treeEntries.isEmpty)
                            Padding(
                              padding: const EdgeInsets.symmetric(vertical: 12),
                              child: Text(
                                'Δεν βρέθηκαν αρχεία σε αυτόν τον φάκελο. Πάτα ανανέωση ή διάλεξε Project.',
                                style: TextStyle(fontSize: 12.5, color: cs.onSurfaceVariant),
                              ),
                            )
                          else
                            for (final e in s._treeEntries)
                              if (e is Map)
                                Builder(
                                  builder: (_) {
                                    final isDir = e['type'] == 'dir' || e['is_dir'] == true;
                                    final entryPath = (e['path'] ?? e['name'] ?? '').toString();
                                    return ListTile(
                                      dense: true,
                                      contentPadding: const EdgeInsets.symmetric(horizontal: 4),
                                      leading: Icon(
                                        isDir ? Icons.folder_outlined : Icons.insert_drive_file_outlined,
                                        size: 20,
                                        color: isDir ? cs.primary : cs.onSurfaceVariant,
                                      ),
                                      title: Text((e['name'] ?? '').toString(), maxLines: 1, overflow: TextOverflow.ellipsis),
                                      onTap: isDir ? () => s._refreshTree(entryPath) : null,
                                      trailing: isDir
                                          ? IconButton(
                                              tooltip: 'Λήψη φακέλου ως ZIP',
                                              icon: const Icon(Icons.folder_zip_outlined, size: 18),
                                              onPressed: () => s._enqueuePcDownload(entryPath, isFolderZip: true),
                                            )
                                          : IconButton(
                                              tooltip: 'Λήψη στο κινητό',
                                              icon: Icon(Icons.download_rounded, size: 19, color: cs.primary),
                                              onPressed: () => s._enqueuePcDownload(entryPath),
                                            ),
                                    );
                                  },
                                ),
                        ],
                      );
                    },
                  ),
                ],
              ],
            );
          },
        ),
      ),
    );
  }

  Widget _filterChip(String label, TransferFilter target) {
    return ChoiceChip(
      label: Text(label, style: const TextStyle(fontSize: 12)),
      selected: _filter == target,
      onSelected: (_) => setState(() => _filter = target),
      visualDensity: VisualDensity.compact,
    );
  }

  Widget _buildTransferCard(BuildContext ctx, TransferItem item) {
    final s = widget.state;
    final cs = Theme.of(ctx).colorScheme;
    final isUp = item.direction == TransferDirection.upload;
    final statusIcon = switch (item.status) {
      TransferStatus.running => isUp ? '📤' : '📥',
      TransferStatus.queued => '⏳',
      TransferStatus.completed => '✅',
      TransferStatus.failed => '⚠️',
      TransferStatus.cancelled => '✖️',
    };
    final pct = item.progress != null ? '${(item.progress! * 100).round()}%' : '';

    return Card(
      margin: const EdgeInsets.only(bottom: 8),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    '$statusIcon ${item.name}',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontWeight: FontWeight.w500, fontSize: 13.5),
                  ),
                ),
                if (pct.isNotEmpty && item.isActive)
                  Text(pct, style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: cs.primary)),
              ],
            ),
            if (item.isActive) ...[
              const SizedBox(height: 6),
              LinearProgressIndicator(value: item.progress, minHeight: 4),
            ],
            const SizedBox(height: 6),
            Row(
              children: [
                Expanded(
                  child: Text(
                    item.status == TransferStatus.failed
                        ? item.error
                        : item.status == TransferStatus.cancelled
                            ? 'Ακυρώθηκε'
                            : item.totalBytes > 0
                                ? '${formatTransferBytes(item.bytesTransferred)} / ${formatTransferBytes(item.totalBytes)} · ${isUp ? 'Κινητό → PC' : 'PC → Κινητό'}'
                                : (isUp ? 'Κινητό → PC' : 'PC → Κινητό'),
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 11.5,
                      color: item.status == TransferStatus.failed ? cs.error : cs.onSurfaceVariant,
                    ),
                  ),
                ),
                if (item.isActive || item.isQueued)
                  TextButton(
                    onPressed: () => s._transferManager.cancel(item.id),
                    child: const Text('Ακύρωση'),
                  ),
                if (item.status == TransferStatus.failed || item.status == TransferStatus.cancelled)
                  TextButton(
                    onPressed: () => s._transferManager.retry(item.id),
                    child: const Text('Επανάληψη'),
                  ),
                if (item.status == TransferStatus.completed &&
                    item.direction == TransferDirection.download &&
                    item.savedUri.isNotEmpty) ...[
                  TextButton(
                    onPressed: () => s._openTransferUri(item.savedUri, share: false),
                    child: const Text('Άνοιγμα'),
                  ),
                  IconButton(
                    tooltip: 'Κοινοποίηση',
                    icon: const Icon(Icons.share_outlined, size: 18),
                    onPressed: () => s._openTransferUri(item.savedUri, share: true),
                  ),
                ],
              ],
            ),
          ],
        ),
      ),
    );
  }
}
