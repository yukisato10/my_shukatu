import 'dart:async';

import 'package:flutter/foundation.dart';

import '../config/ad_config.dart';
import 'ad_consent_controller.dart';

class AdRuntime extends ChangeNotifier {
  AdRuntime({AdConsentController? consent, bool Function()? supportedPlatform})
    : consent = consent ?? AdConsentController(),
      _supportedPlatform =
          supportedPlatform ?? (() => AdConfig.supportedPlatform) {
    this.consent.addListener(notifyListeners);
  }
  static final instance = AdRuntime();
  final AdConsentController consent;
  final bool Function() _supportedPlatform;
  bool _foreground = true;
  bool _fullscreen = false;
  bool _suppressResume = false;
  bool get foreground => _foreground;
  bool get fullscreen => _fullscreen;
  bool get ready =>
      AdConfig.adsEnabled && _supportedPlatform() && consent.ready;
  void suppressNextAppOpen() {
    _suppressResume = true;
  }

  bool takeResumePermission() {
    final allowed = !_suppressResume;
    _suppressResume = false;
    return allowed;
  }

  void setForeground(bool value) {
    if (_foreground == value) return;
    _foreground = value;
    notifyListeners();
  }

  void setFullscreen(bool value) {
    if (_fullscreen == value) return;
    _fullscreen = value;
    notifyListeners();
  }

  Future<void> initialize() async {
    if (!AdConfig.adsEnabled || !_supportedPlatform()) return;
    try {
      await consent.initialize();
    } catch (_) {
      /* Ads never block the app. */
    }
  }

  void showPrivacyOptions() {
    unawaited(consent.showPrivacyOptions().catchError((Object _) {}));
  }

  @override
  void dispose() {
    consent.removeListener(notifyListeners);
    consent.dispose();
    super.dispose();
  }
}
