import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:google_mobile_ads/google_mobile_ads.dart';

abstract interface class ConsentGateway {
  Future<void> update();
  Future<void> requiredForm();
  Future<void> privacyForm();
  Future<bool> canRequestAds();
  Future<bool> privacyRequired();
}

class GoogleConsentGateway implements ConsentGateway {
  Future<void> _callback(
    FutureOr<void> Function(void Function(FormError?)) start,
  ) {
    final completer = Completer<void>();
    unawaited(
      Future<void>.sync(
        () => start((error) {
          if (completer.isCompleted) return;
          if (error == null) {
            completer.complete();
          } else {
            completer.completeError(StateError('Consent form unavailable'));
          }
        }),
      ).catchError((Object error, StackTrace stack) {
        if (!completer.isCompleted) completer.completeError(error, stack);
      }),
    );
    return completer.future;
  }

  @override
  Future<void> update() {
    final completer = Completer<void>();
    const testDevice = String.fromEnvironment('UMP_TEST_DEVICE_ID');
    const forceEea = bool.fromEnvironment('UMP_DEBUG_EEA');
    ConsentInformation.instance.requestConsentInfoUpdate(
      ConsentRequestParameters(
        consentDebugSettings:
            !kReleaseMode && testDevice.isNotEmpty
                ? ConsentDebugSettings(
                  testIdentifiers: [testDevice],
                  debugGeography:
                      forceEea
                          ? DebugGeography.debugGeographyEea
                          : DebugGeography.debugGeographyDisabled,
                )
                : null,
      ),
      () {
        if (!completer.isCompleted) completer.complete();
      },
      (error) {
        if (!completer.isCompleted) {
          completer.completeError(StateError('Consent update unavailable'));
        }
      },
    );
    return completer.future.timeout(const Duration(seconds: 20));
  }

  @override
  Future<void> requiredForm() =>
      _callback(ConsentForm.loadAndShowConsentFormIfRequired);
  @override
  Future<void> privacyForm() => _callback(ConsentForm.showPrivacyOptionsForm);
  @override
  Future<bool> canRequestAds() => ConsentInformation.instance.canRequestAds();
  @override
  Future<bool> privacyRequired() async =>
      await ConsentInformation.instance.getPrivacyOptionsRequirementStatus() ==
      PrivacyOptionsRequirementStatus.required;
}

class AdConsentController extends ChangeNotifier {
  AdConsentController({
    ConsentGateway? gateway,
    Future<void> Function()? initializeSdk,
  }) : gateway = gateway ?? GoogleConsentGateway(),
       initializeSdk = initializeSdk ?? _initializeSdk;

  final ConsentGateway gateway;
  final Future<void> Function() initializeSdk;
  Future<void>? _pending;
  Completer<void>? _privacyComplete;
  Future<void> get privacySettled =>
      _privacyComplete?.future ?? Future<void>.value();
  bool _sdkReady = false;
  bool _allowed = false;
  bool _disposed = false;
  bool busy = false;
  bool privacyRequired = false;
  int revision = 0;
  bool get ready => _allowed && _sdkReady && !busy;

  static Future<void> _initializeSdk() async {
    await MobileAds.instance.initialize().timeout(const Duration(seconds: 35));
  }

  Future<void> initialize() =>
      _pending ??= _run(false).whenComplete(() => _pending = null);
  Future<void> showPrivacyOptions() =>
      _pending ??= _run(true).whenComplete(() => _pending = null);

  Future<void> _run(bool privacy) async {
    if (_disposed) return;
    _privacyComplete = Completer<void>();
    busy = true;
    _allowed = false;
    revision++;
    notifyListeners();
    try {
      if (privacy) {
        await gateway.privacyForm();
      } else {
        await gateway.update();
        await gateway.requiredForm();
      }
    } catch (_) {
      // UMP may retain a valid previous decision. Always ask the SDK, never
      // substitute a preference or assume that an error means consent.
    }
    _finishPrivacy();
    if (_disposed) return;
    try {
      _allowed = await gateway.canRequestAds();
      privacyRequired = await gateway.privacyRequired();
      if (_disposed) return;
      if (_allowed && !_sdkReady) {
        await initializeSdk();
        _sdkReady = true;
      }
    } catch (_) {
      _allowed = false;
    }
    busy = false;
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _finishPrivacy();
    super.dispose();
  }

  void _finishPrivacy() {
    final completion = _privacyComplete;
    if (completion != null && !completion.isCompleted) completion.complete();
  }
}
