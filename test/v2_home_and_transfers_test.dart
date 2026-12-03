import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:akatikito_mobile/main.dart';
import 'package:akatikito_mobile/services/engine_client.dart';
import 'package:akatikito_mobile/services/transfer_manager.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('TransferManager enqueues, uploads with progress, filters, and clears finished', () async {
    final tmpDir = await Directory.systemTemp.createTemp('akati_tr_test_');
    try {
      final sampleFile = File('${tmpDir.path}/hello.txt');
      await sampleFile.writeAsString('Akatikito Mobile V2 test payload');

      final client = EngineClient()
        ..pcUrl = 'http://192.168.1.50:18765'
        ..pcSessionToken = 'tok-123'
        ..httpClient = MockClient((req) async {
          expect(req.url.path, '/api/mobile/files/upload');
          return http.Response(jsonEncode({'ok': true, 'path': 'from_mobile/hello.txt'}), 200);
        });

      final manager = TransferManager(client);
      final id = await manager.enqueueUpload(
        file: sampleFile,
        name: 'hello.txt',
        remoteRelPath: 'from_mobile/hello.txt',
      );

      // Wait for queue pump to complete.
      for (int i = 0; i < 40; i++) {
        final cur = manager.transfers.value.firstWhere((t) => t.id == id);
        if (cur.status == TransferStatus.completed) break;
        await Future<void>.delayed(const Duration(milliseconds: 20));
      }

      final item = manager.transfers.value.firstWhere((t) => t.id == id);
      expect(item.status, TransferStatus.completed);
      expect(item.progress, 1.0);
      expect(manager.filtered(TransferFilter.recent).length, 1);
      expect(manager.filtered(TransferFilter.active), isEmpty);

      manager.clearFinished();
      expect(manager.transfers.value, isEmpty);
      manager.dispose();
    } finally {
      await tmpDir.delete(recursive: true);
    }
  });

  testWidgets('Home Dashboard renders MEU 2x3 tiles, top Phone/PC switcher, and opens Transfers screen', (tester) async {
    SharedPreferences.setMockInitialValues({
      'ui_lang': 'el',
      'provider': 'DeepSeek',
      'model': 'deepseek-chat',
    });
    FlutterSecureStorage.setMockInitialValues({
      'local_api_key_deepseek': 'sk-test-saved-key',
    });

    final client = EngineClient();
    await tester.pumpWidget(AkatikitoMobileApp(client: client));
    await tester.pumpAndSettle();

    // 1st screen: Execution status card + top switcher + 6 MEU tiles.
    expect(find.byKey(const ValueKey('akatikito-home-status')), findsOneWidget);
    expect(find.text('Κινητό'), findsOneWidget);
    expect(find.text('PC'), findsOneWidget);
    expect(find.byKey(const ValueKey('akatikito-home-chat')), findsOneWidget);
    expect(find.byKey(const ValueKey('akatikito-home-files')), findsOneWidget);
    expect(find.byKey(const ValueKey('akatikito-home-transfers')), findsOneWidget);
    expect(find.byKey(const ValueKey('akatikito-home-tasks')), findsOneWidget);
    expect(find.byKey(const ValueKey('akatikito-home-history')), findsOneWidget);
    expect(find.byKey(const ValueKey('akatikito-home-tools')), findsOneWidget);

    // Tap "Συνομιλίες" tile and verify the Sessions drawer opens cleanly.
    await tester.tap(find.byKey(const ValueKey('akatikito-home-history')));
    await tester.pumpAndSettle();
    expect(find.byType(Drawer), findsOneWidget);
    Navigator.of(tester.element(find.byType(Drawer))).pop();
    await tester.pumpAndSettle();

    // Open Transfers screen from Home tile.
    await tester.tap(find.byKey(const ValueKey('akatikito-home-transfers')));
    await tester.pumpAndSettle();
    expect(find.text('Μεταφορές'), findsWidgets);
    expect(find.text('Φωτό / Βίντεο'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
