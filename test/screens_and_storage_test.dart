import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:akatikito_mobile/main.dart';
import 'package:akatikito_mobile/services/engine_client.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('Migrates legacy plaintext pc_session_token into FlutterSecureStorage', (tester) async {
    SharedPreferences.setMockInitialValues({
      'ui_lang': 'en',
      'pc_url': 'http://100.64.0.9:18765',
      'pc_session_token': 'legacy-secret-token-123',
    });
    FlutterSecureStorage.setMockInitialValues({});

    final client = EngineClient();
    await tester.pumpWidget(AkatikitoMobileApp(client: client));
    await tester.pumpAndSettle();

    expect(client.pcUrl, 'http://100.64.0.9:18765');
    expect(client.pcSessionToken, 'legacy-secret-token-123');

    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getString('pc_session_token'), isNull);

    const secure = FlutterSecureStorage();
    expect(await secure.read(key: 'pc_session_token'), 'legacy-secret-token-123');
  });

  testWidgets('Loads encrypted token from FlutterSecureStorage and renders all 5 screens', (tester) async {
    SharedPreferences.setMockInitialValues({
      'ui_lang': 'en',
      'pc_url': 'http://192.168.1.44:18765',
    });
    FlutterSecureStorage.setMockInitialValues({
      'pc_session_token': 'encrypted-token-xyz',
    });

    final client = EngineClient();
    await tester.pumpWidget(AkatikitoMobileApp(client: client));
    await tester.pumpAndSettle();

    expect(client.pcSessionToken, 'encrypted-token-xyz');

    final navBar = find.byType(NavigationBar);
    expect(navBar, findsOneWidget);

    final destinations = find.descendant(
      of: navBar,
      matching: find.byType(NavigationDestination),
    );
    expect(destinations, findsNWidgets(5));

    // Visit every screen tab (Chat, Brain, Agenda, Files, Settings) and verify clean rendering
    for (int i = 0; i < 5; i++) {
      await tester.tap(destinations.at(i));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull, reason: 'Tab index $i threw a rendering exception');
    }
  });
}
