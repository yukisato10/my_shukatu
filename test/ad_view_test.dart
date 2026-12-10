import 'dart:async';

import 'package:flutter/foundation.dart';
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
          if (call.method == 'loadBannerAd' ||
              call.method == 'loadNativeAd' ||
              call.method == 'disposeAd') {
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

  Widget nativeSlot({bool visible = true, AdRuntime? source}) => MaterialApp(
    home: Scaffold(
      body: Column(
        children: [
          AdVisibilityScope(
            visible: visible,
            child: ManagedAdView(
              format: AdFormatKind.native,
              placement: AdPlacement.news,
              adUnitId: AdConfig.iosNative,
              placeholderHeight: 120,
              runtime: source ?? runtime,
            ),
          ),
          const Text('Following article', key: ValueKey('following-article')),
        ],
      ),
    ),
  );

  double nextArticleTop(WidgetTester tester) =>
      tester.getTopLeft(find.byKey(const ValueKey('following-article'))).dy;

  testWidgets(
    'native reservation keeps following articles fixed when the SDK ad arrives',
    (tester) async {
      debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
      addTearDown(() => debugDefaultTargetPlatformOverride = null);
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(
            SystemChannels.platform_views,
            (_) async => null,
          );
      addTearDown(
        () => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
            .setMockMethodCallHandler(SystemChannels.platform_views, null),
      );

      await tester.pumpWidget(nativeSlot());
      final before = nextArticleTop(tester);
      expect(before, 120);
      await tester.pump();
      final request = calls.singleWhere(
        (call) => call.method == 'loadNativeAd',
      );
      final ad =
          instanceManager.adFor(request.arguments['adId'] as int)! as NativeAd;
      ad.listener.onAdLoaded!(ad);
      await tester.pump();
      await tester.pump();
      expect(find.byType(AdWidget), findsOneWidget);
      expect(nextArticleTop(tester), before);
      await tester.pumpWidget(nativeSlot(visible: false));
      await tester.pump();
      expect(find.byType(AdWidget), findsNothing);
      expect(nextArticleTop(tester), before);
      expect(
        calls.where((call) => call.method == 'loadNativeAd'),
        hasLength(1),
      );
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pump();
      debugDefaultTargetPlatformOverride = null;
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'native transient failure keeps the reservation during bounded retries',
    (tester) async {
      await tester.pumpWidget(nativeSlot());
      await tester.pump();
      final before = nextArticleTop(tester);
      final request = calls.singleWhere(
        (call) => call.method == 'loadNativeAd',
      );
      final ad =
          instanceManager.adFor(request.arguments['adId'] as int)! as NativeAd;
      ad.listener.onAdFailedToLoad!(
        ad,
        LoadAdError(2, 'test', 'synthetic transient failure', null),
      );
      await tester.pump();
      await tester.pump();
      expect(nextArticleTop(tester), before);
      expect(
        calls.where((call) => call.method == 'loadNativeAd'),
        hasLength(1),
      );
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pump();
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'permanent native failure removes the empty reservation without repeated expansion',
    (tester) async {
      await tester.pumpWidget(nativeSlot());
      await tester.pump();
      expect(nextArticleTop(tester), 120);
      final request = calls.singleWhere(
        (call) => call.method == 'loadNativeAd',
      );
      final ad =
          instanceManager.adFor(request.arguments['adId'] as int)! as NativeAd;
      // Android/host code 1 is invalid-request: no retry.
      ad.listener.onAdFailedToLoad!(
        ad,
        LoadAdError(1, 'test', 'synthetic invalid request', null),
      );
      await tester.pump();
      await tester.pump();
      expect(nextArticleTop(tester), 0);
      await tester.pumpWidget(nativeSlot(visible: false));
      await tester.pump();
      await tester.pumpWidget(nativeSlot());
      await tester.pump();
      expect(nextArticleTop(tester), 0);
      expect(
        calls.where((call) => call.method == 'loadNativeAd'),
        hasLength(1),
      );
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pump();
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'native reservation starts before consent resolves but never permits a request',
    (tester) async {
      final delayedConsent = _Consent()..pendingUpdate = Completer<void>();
      final pendingRuntime = AdRuntime(
        supportedPlatform: () => true,
        consent: AdConsentController(
          gateway: delayedConsent,
          initializeSdk: () async {},
        ),
      );
      await tester.pumpWidget(nativeSlot(source: pendingRuntime));
      expect(nextArticleTop(tester), 120);
      expect(calls, isEmpty);
      final initialization = pendingRuntime.initialize();
      await tester.pump();
      expect(nextArticleTop(tester), 120);
      expect(calls, isEmpty);
      delayedConsent.allowed = false;
      delayedConsent.pendingUpdate!.complete();
      await initialization;
      await tester.pump();
      expect(nextArticleTop(tester), 0);
      expect(calls, isEmpty);
      await tester.pumpWidget(const SizedBox.shrink());
      pendingRuntime.dispose();
      expect(tester.takeException(), isNull);
    },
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
  Completer<void>? pendingUpdate;
  @override
  Future<void> update() async {
    await pendingUpdate?.future;
  }

  @override
  Future<void> requiredForm() async {}
  @override
  Future<void> privacyForm() async {}
  @override
  Future<bool> canRequestAds() async => allowed;
  @override
  Future<bool> privacyRequired() async => false;
}
