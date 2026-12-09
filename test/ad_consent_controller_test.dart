import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:flutter/services.dart';
import 'package:my_shukatu/ads/ad_consent_controller.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test(
    'a platform form exception completes instead of hanging initialization',
    () async {
      const channel = MethodChannel('plugins.flutter.io/google_mobile_ads/ump');
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(channel, (_) async {
            throw MissingPluginException('Synthetic transport failure');
          });
      await expectLater(
        GoogleConsentGateway().requiredForm(),
        throwsA(isA<MissingPluginException>()),
      );
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(channel, null);
    },
  );

  test(
    'disposing while consent is pending never initializes the SDK',
    () async {
      final gateway = _Gateway()..allowed = true;
      gateway.form = Completer<void>();
      var starts = 0;
      final controller = AdConsentController(
        gateway: gateway,
        initializeSdk: () async {
          starts++;
        },
      );
      final pending = controller.initialize();
      await Future<void>.delayed(Duration.zero);
      controller.dispose();
      gateway.form!.complete();
      await pending;
      expect(starts, 0);
    },
  );
  test(
    'unknown or denied consent never initializes the advertising SDK',
    () async {
      final gateway = _Gateway();
      var starts = 0;
      final controller = AdConsentController(
        gateway: gateway,
        initializeSdk: () async {
          starts++;
        },
      );
      expect(controller.ready, isFalse);
      await controller.initialize();
      expect(controller.ready, isFalse);
      expect(starts, 0);
      controller.dispose();
    },
  );

  test(
    'concurrent initialization shares the consent form and SDK startup',
    () async {
      final gateway = _Gateway()..allowed = true;
      gateway.form = Completer<void>();
      var starts = 0;
      final controller = AdConsentController(
        gateway: gateway,
        initializeSdk: () async {
          starts++;
        },
      );
      final first = controller.initialize();
      final second = controller.initialize();
      await Future<void>.delayed(Duration.zero);
      expect(controller.busy, isTrue);
      expect(controller.ready, isFalse);
      expect(starts, 0);
      gateway.form!.complete();
      await Future.wait([first, second]);
      expect(gateway.updates, 1);
      expect(starts, 1);
      expect(controller.ready, isTrue);
      controller.dispose();
    },
  );

  test(
    'a failed update does not invent consent; a valid UMP decision may be reused',
    () async {
      final gateway = _Gateway()..updateFails = true;
      var starts = 0;
      final controller = AdConsentController(
        gateway: gateway,
        initializeSdk: () async {
          starts++;
        },
      );
      await controller.initialize();
      expect(controller.ready, isFalse);
      gateway.allowed = true;
      await controller.initialize();
      expect(controller.ready, isTrue);
      expect(starts, 1);
      controller.dispose();
    },
  );

  test(
    'privacy changes block requests during the form and revoke old ads',
    () async {
      final gateway = _Gateway()..allowed = true;
      final controller = AdConsentController(
        gateway: gateway,
        initializeSdk: () async {},
      );
      await controller.initialize();
      final previous = controller.revision;
      gateway.form = Completer<void>();
      final updating = controller.showPrivacyOptions();
      expect(controller.ready, isFalse);
      expect(controller.revision, greaterThan(previous));
      gateway.allowed = false;
      gateway.form!.complete();
      await updating;
      expect(controller.ready, isFalse);
      expect(controller.privacyRequired, isTrue);
      controller.dispose();
    },
  );

  test(
    'SDK failures are isolated and a later consent refresh can retry',
    () async {
      var attempts = 0;
      final controller = AdConsentController(
        gateway: _Gateway()..allowed = true,
        initializeSdk: () async {
          if (++attempts == 1) throw StateError('SDK unavailable');
        },
      );
      await controller.initialize();
      expect(controller.ready, isFalse);
      await controller.initialize();
      expect(controller.ready, isTrue);
      expect(attempts, 2);
      controller.dispose();
    },
  );

  test(
    'notification permissions can proceed after UMP without waiting for SDK startup',
    () async {
      final sdk = Completer<void>();
      final controller = AdConsentController(
        gateway: _Gateway()..allowed = true,
        initializeSdk: () => sdk.future,
      );
      final initializing = controller.initialize();
      await controller.privacySettled;
      expect(controller.ready, isFalse);
      sdk.complete();
      await initializing;
      expect(controller.ready, isTrue);
      controller.dispose();
    },
  );
}

class _Gateway implements ConsentGateway {
  bool allowed = false;
  bool updateFails = false;
  int updates = 0;
  Completer<void>? form;
  @override
  Future<void> update() async {
    updates++;
    if (updateFails) throw StateError('unavailable');
  }

  @override
  Future<void> requiredForm() => form?.future ?? Future<void>.value();
  @override
  Future<void> privacyForm() => requiredForm();
  @override
  Future<bool> canRequestAds() async => allowed;
  @override
  Future<bool> privacyRequired() async => true;
}
