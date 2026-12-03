import 'dart:convert';
import 'dart:io';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:akatikito_mobile/services/engine_client.dart';

void main() {
  test('poll returns auth_expired on HTTP 401 without retrying in a loop', () async {
    int callCount = 0;
    final mock = MockClient((req) async {
      callCount++;
      return http.Response(jsonEncode({'error': 'Unauthorized'}), 401);
    });

    final client = EngineClient()
      ..usePcCore = true
      ..pcUrl = 'http://192.168.1.10:18765'
      ..pcSessionToken = 'expired-token'
      ..httpClient = mock;

    final res = await client.poll(0);
    expect(res['auth_expired'], isTrue);
    expect(callCount, 1);
  });

  test('copyLocalFolderToPc skips 0-byte empty files and uploads non-empty files', () async {
    final uploadedPaths = <String>[];
    final mock = MockClient.streaming((req, bodyStream) async {
      final bytes = await bodyStream.toBytes();
      final rel = Uri.decodeComponent(req.headers['X-File-Path'] ?? '');
      if (bytes.isEmpty) {
        return http.StreamedResponse(
          Stream.value(utf8.encode(jsonEncode({'error': 'Empty file not allowed'}))),
          400,
        );
      }
      uploadedPaths.add(rel);
      return http.StreamedResponse(
        Stream.value(utf8.encode(jsonEncode({'ok': true, 'path': rel, 'size': bytes.length}))),
        200,
      );
    });

    final tmpDir = await Directory.systemTemp.createTemp('akatikito_mobile_copy_');
    try {
      await File('${tmpDir.path}/__init__.py').writeAsBytes([]);
      await File('${tmpDir.path}/main.py').writeAsString('print("hello")\n');
      final sub = await Directory('${tmpDir.path}/sub').create();
      await File('${sub.path}/.gitkeep').writeAsBytes([]);
      await File('${sub.path}/notes.txt').writeAsString('ok');

      final client = EngineClient()
        ..usePcCore = true
        ..pcUrl = 'http://192.168.1.10:18765'
        ..pcSessionToken = 'valid-token'
        ..httpClient = mock;

      final res = await client.copyLocalFolderToPc(tmpDir, 'from_mobile/proj');
      expect(res['ok'], isTrue);
      expect(res['uploaded'], 2);
      expect(uploadedPaths, containsAll(['from_mobile/proj/main.py', 'from_mobile/proj/sub/notes.txt']));
    } finally {
      await tmpDir.delete(recursive: true);
    }
  });

  test('isAllowedUrl permits cleartext HTTP only for loopback, RFC1918 LAN, and Tailscale', () {
    expect(EngineClient.isAllowedUrl('http://127.0.0.1:18765'), isTrue);
    expect(EngineClient.isAllowedUrl('http://localhost:8080'), isTrue);
    expect(EngineClient.isAllowedUrl('http://192.168.1.50:18765'), isTrue);
    expect(EngineClient.isAllowedUrl('http://10.0.0.5:18765'), isTrue);
    expect(EngineClient.isAllowedUrl('http://100.64.12.3:18765'), isTrue);
    expect(EngineClient.isAllowedUrl('http://my-pc.tail1234.ts.net:18765'), isTrue);
    expect(EngineClient.isAllowedUrl('https://api.deepseek.com/v1'), isTrue);
    // Public internet cleartext HTTP must be rejected!
    expect(EngineClient.isAllowedUrl('http://api.deepseek.com/v1'), isFalse);
    expect(EngineClient.isAllowedUrl('http://8.8.8.8:18765'), isFalse);
  });
}
