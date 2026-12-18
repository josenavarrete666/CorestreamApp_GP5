import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../data/http_platform_interface.dart';
import 'biometric_session_lock.dart';

class BiometricSessionAccess {
  BiometricSessionAccess(
      this.device, this._cookies, this._prefs, this.origin, this._storage);

  final DeviceBiometrics device;
  final SessionCookies _cookies;
  final SharedPreferences _prefs;
  final Uri origin;
  final FlutterSecureStorage _storage;

  String get _key => 'corestream.session:${origin.origin}';
  String get _marker => 'biometric_session_saved:${origin.origin}';
  bool get saved => _prefs.getBool(_marker) == true;
  bool _remembering = false;
  Future<void> _mutations = Future<void>.value();

  Future<bool> activate() async {
    _remembering = true;
    await persist();
    _remembering = _remembering && saved;
    return _remembering;
  }

  Future<bool> load() async {
    try {
      final snapshot = await _storage.read(key: _key);
      _remembering =
          snapshot != null && await _cookies.restoreSnapshot(origin, snapshot);
      return _remembering;
    } on PlatformException {
      return false;
    } on MissingPluginException {
      return false;
    }
  }

  Future<void> persist() => _serialize(() async {
        if (!_remembering) return;
        final snapshot = await _cookies.snapshot(origin);
        if (snapshot == null) return;
        await _storage.write(key: _key, value: snapshot);
        if (_remembering) await _prefs.setBool(_marker, true);
      });

  Future<void> forget() {
    final hadSession = _remembering || saved;
    _remembering = false;
    if (!hadSession) return _mutations;
    return _serialize(() async {
      await _prefs.remove(_marker);
      await _storage.delete(key: _key);
    });
  }

  Future<void> _serialize(Future<void> Function() action) {
    return _mutations = _mutations.then((_) async {
      try {
        await action();
      } on PlatformException {
        // The app continues to offer password sign-in.
      } on MissingPluginException {
        // The app continues to offer password sign-in.
      }
    });
  }
}
