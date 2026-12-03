import 'package:flutter_test/flutter_test.dart';
import 'package:akatikito_mobile/l10n/strings.dart';
import 'package:akatikito_mobile/services/engine_client.dart';

void main() {
  test('Pairing URI parser extracts url, lan_url, pin, and token', () {
    final parsed = EngineClient.parsePairingUri(
      'akatikito://pair?url=http%3A%2F%2F100.64.0.5%3A18765&lan_url=http%3A%2F%2F192.168.1.10%3A18765&pin=123456&token=abcXYZ',
    );
    expect(parsed, isNotNull);
    expect(parsed!['url'], 'http://100.64.0.5:18765');
    expect(parsed['lan_url'], 'http://192.168.1.10:18765');
    expect(parsed['pin'], '123456');
    expect(parsed['token'], 'abcXYZ');
  });

  test('Pairing URI parser rejects invalid or incomplete URIs', () {
    expect(EngineClient.parsePairingUri('https://example.com'), isNull);
    expect(EngineClient.parsePairingUri('akatikito://pair?url=http://1.2.3.4'), isNull);
  });

  test('All 6 languages have strict 100% key parity without fallback', () {
    final baseKeys = MobileStrings.raw('el').keys.toSet();
    expect(baseKeys.length, greaterThan(20));
    for (final lang in MobileStrings.languages.keys) {
      final rawMap = MobileStrings.raw(lang);
      final missing = baseKeys.difference(rawMap.keys.toSet());
      expect(missing, isEmpty, reason: 'Language $lang is missing keys: $missing');
      for (final k in baseKeys) {
        expect((rawMap[k] ?? '').trim().isNotEmpty, isTrue, reason: 'Empty value for $lang.$k');
      }
    }
  });
}
