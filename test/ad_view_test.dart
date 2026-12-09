import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:google_mobile_ads/google_mobile_ads.dart';
// SDK codec is required to mock its platform boundary, as in Google's SDK tests.
// ignore: implementation_imports
import 'package:google_mobile_ads/src/ad_instance_manager.dart';
import 'package:my_shukatu/ads/ad_consent_controller.dart';
import 'package:my_shukatu/ads/ad_runtime.dart';
import 'package:my_shukatu/ads/ad_telemetry.dart';
import 'package:my_shukatu/config/ad_config.dart';
import 'package:my_shukatu/widgets/ad_visibility_scope.dart';
import 'package:my_shukatu/widgets/managed_ad_view.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late AdRuntime runtime;
  late _Consent gateway;
  final calls = <MethodCall>[];

  setUp(() async {
    calls.clear();
    gateway = _Consent();
    runtime = AdRuntime(
      supportedPlatform: () => true,
      consent: AdConsentController(
        gateway: gateway,
        initializeSdk: () async {},
      ),
    );
    await runtime.initialize();
    instanceManager = AdInstanceManager('plugins.flutter.io/google_mobile_ads');
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(instanceManager.channel, (call) async {
          calls.add(call);
          if (call.method == 'AdSize#getAnchoredAdaptiveBannerAdSize') {
            return 50;
          }
          if (call.method == 'loadBannerAd' || call.method == 'disposeAd') {
            return null;
          }
          throw StateError('Unexpected SDK call: ${call.method}');
        });
  });

  tearDown(() {
    runtime.dispose();
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(instanceManager.channel, null);
  });

  Widget slot(bool visible) => MaterialApp(
    home: Scaffold(
      body: AdVisibilityScope(
        visible: visible,
        child: ManagedAdView(
          format: AdFormatKind.banner,
          placement: AdPlacement.home,
          adUnitId: AdConfig.androidBanner,
          runtime: runtime,
        ),
      ),
    ),
  );

  testWidgets(
    'hidden slots make no request; visible slots share a test-ad request',
    (tester) async {
      await tester.pumpWidget(slot(false));
      await tester.pump();
      expect(calls.where((call) => call.method == 'loadBannerAd'), isEmpty);
      await tester.pumpWidget(slot(true));
      await tester.pump();
      await tester.pump();
      final requests =
          calls.where((call) => call.method == 'loadBannerAd').toList();
      expect(requests, hasLength(1));
      expect(requests.single.arguments['adUnitId'], AdConfig.bannerUnitId);
      expect(
        requests.single.arguments['adUnitId'],
        isNot(AdConfig.androidBanner),
      );
      await tester.pump();
      expect(
        calls.where((call) => call.method == 'loadBannerAd'),
        hasLength(1),
      );
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pump();
      expect(calls.where((call) => call.method == 'disposeAd'), hasLength(1));
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'SDK refresh callbacks keep the same banner alive until unmount',
    (tester) async {
      await tester.pumpWidget(slot(true));
      await tester.pump();
      await tester.pump();
      final request = calls.singleWhere(
        (call) => call.method == 'loadBannerAd',
      );
      final id = request.arguments['adId'] as int;
      final banner = instanceManager.adFor(id)! as BannerAd;
      banner.listener.onAdLoaded!(banner);
      banner.listener.onAdLoaded!(
        banner,
      ); // SDK auto-refresh uses the same object.
      banner.listener.onAdFailedToLoad!(
        banner,
        LoadAdError(3, 'test', 'synthetic no fill', null),
      );
      expect(instanceManager.adFor(id), same(banner));
      expect(calls.where((call) => call.method == 'disposeAd'), isEmpty);
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pump();
      expect(calls.where((call) => call.method == 'disposeAd'), hasLength(1));
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'missing consent blocks even a visible slot at the SDK boundary',
    (tester) async {
      gateway.allowed = false;
      await runtime.consent.initialize();
      await tester.pumpWidget(slot(true));
      await tester.pump();
      await tester.pump();
      expect(calls, isEmpty);
      await tester.pumpWidget(const SizedBox.shrink());
      expect(tester.takeException(), isNull);
    },
  );
}

class _Consent implements ConsentGateway {
  bool allowed = true;
  @override
  Future<void> update() async {}
  @override
  Future<void> requiredForm() async {}
  @override
  Future<void> privacyForm() async {}
  @override
  Future<bool> canRequestAds() async => allowed;
  @override
  Future<bool> privacyRequired() async => false;
}
