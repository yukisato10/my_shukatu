import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:google_mobile_ads/google_mobile_ads.dart';

import '../ads/ad_cache_controller.dart';
import '../ads/ad_runtime.dart';
import '../ads/ad_telemetry.dart';
import '../config/ad_config.dart';
import 'ad_visibility_scope.dart';

class ManagedAdView extends StatefulWidget {
  const ManagedAdView({
    super.key,
    required this.format,
    required this.placement,
    required this.adUnitId,
    this.enabled = true,
    this.placeholderHeight = 0,
    this.runtime,
  });
  final AdFormatKind format;
  final AdPlacement placement;
  final String adUnitId;
  final bool enabled;
  final double placeholderHeight;
  final AdRuntime? runtime;
  @override
  State<ManagedAdView> createState() => _ManagedAdViewState();
}

class _ViewAd {
  _ViewAd(this.ad, this.size);
  final AdWithView ad;
  final AdSize size;
}

class _ManagedAdViewState extends State<ManagedAdView> {
  AdRuntime get _runtime => widget.runtime ?? AdRuntime.instance;
  late AdCacheController<_ViewAd> _cache;
  ScrollPosition? _scroll;
  AdWithView? _pendingAd;
  Completer<_ViewAd>? _pendingResult;
  final _released = Expando<bool>();
  bool _scheduled = false;
  bool _scopeVisible = true;
  bool _routeVisible = true;
  bool _keyboard = false;
  int _width = 0;
  int _revision = -1;
  AdSkipReason? _lastSkip;
  bool _eligible = false;
  int _viewGeneration = 0;
  bool get _native => widget.format == AdFormatKind.native;

  @override
  void initState() {
    super.initState();
    _createCache();
    _runtime.addListener(_schedule);
  }

  void _createCache() {
    _cache = AdCacheController<_ViewAd>(
      load: _load,
      release: (value) => _release(value.ad),
      allowed: () => _runtime.ready,
      format: widget.format,
      placement: widget.placement,
      ttl: const Duration(hours: 1),
    );
    _cache.addListener(_schedule);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _scopeVisible = AdVisibilityScope.of(context);
    _routeVisible = ModalRoute.of(context)?.isCurrent ?? true;
    _keyboard = MediaQuery.viewInsetsOf(context).bottom > 0;
    final width =
        (MediaQuery.sizeOf(context).width -
                MediaQuery.paddingOf(context).horizontal)
            .truncate();
    if (!_native && width != _width) {
      _cache.invalidate();
      _cancelPending();
    }
    _width = width;
    final position = Scrollable.maybeOf(context)?.position;
    if (position != _scroll) {
      _scroll?.removeListener(_schedule);
      _scroll = position;
      _scroll?.addListener(_schedule);
    }
    _schedule();
  }

  @override
  void didUpdateWidget(ManagedAdView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.runtime != widget.runtime) {
      (oldWidget.runtime ?? AdRuntime.instance).removeListener(_schedule);
      _runtime.addListener(_schedule);
    }
    if (oldWidget.adUnitId != widget.adUnitId ||
        oldWidget.format != widget.format ||
        oldWidget.placement != widget.placement ||
        oldWidget.runtime != widget.runtime) {
      _cache.dispose();
      _cancelPending();
      _createCache();
    }
    _schedule();
  }

  bool _nearViewport() {
    if (!_native) return true;
    final box = context.findRenderObject();
    if (box is! RenderBox || !box.hasSize || !box.attached) return false;
    final offset = box.localToGlobal(Offset.zero);
    final screen = MediaQuery.sizeOf(context);
    // Prefetch only one short scroll ahead, not the whole 200-article list.
    return offset.dx < screen.width &&
        offset.dx + box.size.width > 0 &&
        offset.dy < screen.height + 200 &&
        offset.dy + box.size.height >= -200;
  }

  void _schedule() {
    if (!mounted || _scheduled) return;
    _scheduled = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _scheduled = false;
      if (!mounted) return;
      final runtime = _runtime;
      if (_revision != runtime.consent.revision) {
        _revision = runtime.consent.revision;
        _cache.invalidate();
        _cancelPending();
      }
      final visible =
          widget.enabled &&
          _scopeVisible &&
          _routeVisible &&
          runtime.foreground &&
          !runtime.fullscreen &&
          !_keyboard &&
          _nearViewport();
      final eligible = visible && runtime.ready;
      if (eligible && !_eligible) {
        AdTelemetry.instance.record(
          AdAction.opportunity,
          widget.format,
          widget.placement,
        );
      }
      final skip =
          !visible
              ? AdSkipReason.hidden
              : !runtime.ready
              ? AdSkipReason.consent
              : null;
      if (skip != null && skip != _lastSkip) {
        AdTelemetry.instance.record(
          AdAction.skipped,
          widget.format,
          widget.placement,
          reason: skip,
        );
      }
      _lastSkip = skip;
      _eligible = eligible;
      _cache.setActive(eligible);
      setState(() {});
    });
    WidgetsBinding.instance.ensureVisualUpdate();
  }

  Future<_ViewAd> _load() async {
    final generation = _viewGeneration;
    final size =
        _native
            ? const AdSize(width: 320, height: 120)
            : await AdSize.getCurrentOrientationAnchoredAdaptiveBannerAdSize(
              _width,
            );
    if (!mounted ||
        generation != _viewGeneration ||
        !_runtime.ready ||
        !_eligible ||
        size == null) {
      throw const AdLoadFailure(-1);
    }
    final result = Completer<_ViewAd>();
    var delivered = false;
    _pendingResult = result;
    void loaded(Ad ad) {
      if (delivered) {
        AdTelemetry.instance.record(
          AdAction.refreshLoaded,
          widget.format,
          widget.placement,
        );
        return; // SDK banner refresh reuses the same platform ad object.
      }
      if (identical(_pendingResult, result)) {
        _pendingAd = null;
        _pendingResult = null;
      }
      if (result.isCompleted) {
        _release(ad);
        return;
      }
      delivered = true;
      result.complete(_ViewAd(ad as AdWithView, size));
    }

    void failed(Ad ad, LoadAdError error) {
      if (delivered) {
        // Keep the previous creative. SDK refresh owns its own scheduling.
        AdTelemetry.instance.record(
          AdAction.refreshFailed,
          widget.format,
          widget.placement,
          errorCode: error.code,
        );
        return;
      }
      _release(ad);
      if (identical(_pendingResult, result)) {
        _pendingAd = null;
        _pendingResult = null;
      }
      if (!result.isCompleted) {
        result.completeError(AdLoadFailure(error.code, isIos: Platform.isIOS));
      }
    }

    void impression(Ad ad) => AdTelemetry.instance.record(
      AdAction.impression,
      widget.format,
      widget.placement,
    );
    void opened(Ad ad) => _runtime.suppressNextAppOpen();
    final unitId =
        AdConfig.useTestAds
            ? (_native ? AdConfig.nativeUnitId : AdConfig.bannerUnitId)
            : widget.adUnitId;
    final AdWithView ad;
    if (_native) {
      ad = NativeAd(
        adUnitId: unitId,
        factoryId: 'listTile',
        nativeAdOptions: NativeAdOptions(
          adChoicesPlacement: AdChoicesPlacement.topRightCorner,
        ),
        listener: NativeAdListener(
          onAdLoaded: loaded,
          onAdFailedToLoad: failed,
          onAdImpression: impression,
          onAdClicked: opened,
          onAdOpened: opened,
        ),
        request: const AdRequest(),
      );
    } else {
      ad = BannerAd(
        adUnitId: unitId,
        size: size,
        request: const AdRequest(),
        listener: BannerAdListener(
          onAdLoaded: loaded,
          onAdFailedToLoad: failed,
          onAdImpression: impression,
          onAdClicked: opened,
          onAdOpened: opened,
        ),
      );
    }
    _pendingAd = ad;
    AdTelemetry.instance.record(
      AdAction.request,
      widget.format,
      widget.placement,
    );
    unawaited(
      Future<void>.sync(ad.load).catchError((Object error, StackTrace stack) {
        _release(ad);
        if (identical(_pendingResult, result)) {
          _pendingAd = null;
          _pendingResult = null;
        }
        if (!result.isCompleted) result.completeError(error, stack);
      }),
    );
    return result.future;
  }

  void _release(Ad ad) {
    if (_released[ad] == true) return;
    _released[ad] = true;
    unawaited(ad.dispose().catchError((Object _) {}));
  }

  void _cancelPending() {
    _viewGeneration++;
    final ad = _pendingAd;
    final result = _pendingResult;
    _pendingAd = null;
    _pendingResult = null;
    if (ad != null) _release(ad);
    if (result != null && !result.isCompleted) {
      result.completeError(const AdLoadFailure(-1));
    }
  }

  @override
  void dispose() {
    _runtime.removeListener(_schedule);
    _scroll?.removeListener(_schedule);
    _cache.dispose();
    _cancelPending();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final value = _cache.ad;
    if (!_scopeVisible ||
        !_routeVisible ||
        !_runtime.foreground ||
        _runtime.fullscreen ||
        _keyboard ||
        !_eligible ||
        !_runtime.ready ||
        !_cache.isFresh ||
        value == null) {
      return SizedBox(width: double.infinity, height: _placeholderHeight);
    }
    final ad = SizedBox(
      width: _native ? double.infinity : value.size.width.toDouble(),
      height: value.size.height.toDouble(),
      child: AdWidget(ad: value.ad),
    );
    if (_native) {
      return Container(
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(14),
          color: Theme.of(context).cardColor,
        ),
        child: ad,
      );
    }
    return SafeArea(
      top: false,
      child: Padding(
        padding: const EdgeInsets.only(top: 6),
        child: Center(heightFactor: 1, child: ad),
      ),
    );
  }

  double get _placeholderHeight {
    if (!_native) return widget.placeholderHeight;
    if (!widget.enabled) return 0;
    final value = _cache.ad;
    if (value != null && _cache.isFresh) return value.size.height.toDouble();
    // Reserve the final slot even before the first SDK/consent check finishes.
    // Keep it through retry backoff; repeated failures must not bounce the list.
    final consent = _runtime.consent;
    final initializing = consent.revision == 0 || consent.busy;
    return !_cache.isExhausted && (_runtime.ready || initializing)
        ? widget.placeholderHeight
        : 0;
  }
}
