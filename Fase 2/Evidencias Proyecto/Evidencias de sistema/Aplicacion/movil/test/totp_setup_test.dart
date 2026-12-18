import 'package:corestream_mobile/providers.dart';
import 'package:corestream_mobile/ui/totp_setup.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  testWidgets('El QR y la copia manual entregan la misma clave TOTP',
      (tester) async {
    const secret = 'JBSWY3DPEHPK3PXP';
    final prefs = await _preferences();
    tester.view.physicalSize = const Size(360, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    String? copied;
    tester.binding.defaultBinaryMessenger
        .setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') {
        copied = (call.arguments as Map)['text'] as String;
      }
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger
        .setMockMethodCallHandler(SystemChannels.platform, null));

    await tester.pumpWidget(ProviderScope(
      overrides: [prefsProvider.overrideWithValue(prefs)],
      child: const MaterialApp(
          home: Scaffold(
              body: SingleChildScrollView(
        child: TotpSetup(
            secret: secret,
            account: 'alguien+qa@example.com',
            recoveryCode: 'RECOVERY-FOR-TEST'),
      ))),
    ));
    expect(find.byKey(const Key('mfa_qr')), findsOneWidget);
    final payload = tester.widget<TotpSetup>(find.byType(TotpSetup)).provisioningUri;
    expect(payload.scheme, 'otpauth');
    expect(payload.host, 'totp');
    expect(payload.pathSegments.single, 'CoreStream:alguien+qa@example.com');
    expect(payload.queryParameters, {'secret': secret, 'issuer': 'CoreStream'});
    expect(find.byKey(const Key('mfa_setup_key')), findsNothing);
    await tester.tap(find.text('¿Estás en el mismo teléfono? Usa la clave'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('mfa_setup_key')), findsOneWidget);
    await tester.tap(find.text('Copiar clave'));
    await tester.pumpAndSettle();
    expect(copied, secret);
    expect(find.byKey(const Key('mfa_recovery_code')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}

Future<SharedPreferences> _preferences() {
  SharedPreferences.setMockInitialValues({});
  return SharedPreferences.getInstance();
}
