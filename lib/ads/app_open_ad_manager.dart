import 'dart:async';
import 'dart:io';

import 'package:google_mobile_ads/google_mobile_ads.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../config/ad_config.dart';
import 'ad_cache_controller.dart';
import 'ad_runtime.dart';
import 'ad_telemetry.dart';

typedef PresentAppOpen<T> =
    Future<void> Function(
      T ad,
      void Function() shown,
      void Function() impression,
      void Function() dismissed,
      void Function() failed,
    );

/// Presentation decisions are synchronous: never wait for a network request.
class AppOpenController<T> {
  AppOpenController({
    required this.cache,
    required this.present,
    required this.release,
    required this.readLastShown,
    required this.writeLastShown,
    required this.allowed,
    required this.onShowingChanged,
    DateTime Function()? now,
    AdTelemetry? telemetry,
  }) : now = now ?? DateTime.now,
       telemetry = telemetry ?? AdTelemetry.instance;

  static const cooldown = Duration(hours: 6);
  static const maxCacheAge = Duration(hours: 4);
  final AdCacheController<T> cache;
  final PresentAppOpen<T> present;
  final void Function(T) release;
  final Future<int?> Function() readLastShown;
  final Future<void> Function(int) writeLastShown;
  final bool Function() allowed;
  final void Function(bool) onShowingChanged;
  final DateTime Function() now;
  final AdTelemetry telemetry;
  bool _historyReady = false;
  bool _showing = false;
  bool _disposed = false;
  DateTime? _lastShown;
  Future<void>? _history;
  Timer? _warmup;
  void Function()? _finishActive;
  bool get showing => _showing;

  Future<void> initialize() => _history ??= _readHistory();
  Future<void> _readHistory() async {
    try {
      final millis = await readLastShown();
      if (_disposed) return;
      _lastShown =
          millis == null ? null : DateTime.fromMillisecondsSinceEpoch(millis);
      _historyReady = true;
      refresh();
    } catch (_) {
      /* Unknown cooldown history blocks full-screen ads. */
    }
  }

  void refresh() {
    if (_disposed) return;
    _warmup?.cancel();
    _warmup = null;
    if (!allowed() || !_historyReady || _showing) {
      cache.setActive(false);
      return;
    }
    // Avoid fetching immediately after a show when it would expire before the
    // six-hour cooldown. A five-minute margin keeps the useful window intact.
    final warmAt = _lastShown?.add(
      cooldown - maxCacheAge + const Duration(minutes: 5),
    );
    if (warmAt != null && now().isBefore(warmAt)) {
      cache.setActive(false);
      _warmup = Timer(warmAt.difference(now()), refresh);
    } else {
      cache.setActive(true);
    }
  }

  bool tryShow({required bool safeScreen}) {
    void skip(AdSkipReason reason) => telemetry.record(
      AdAction.skipped,
      AdFormatKind.appOpen,
      AdPlacement.appResume,
      reason: reason,
    );
    telemetry.record(
      AdAction.opportunity,
      AdFormatKind.appOpen,
      AdPlacement.appResume,
    );
    if (_disposed || !allowed()) {
      skip(AdSkipReason.consent);
      return false;
    }
    if (_showing) {
      skip(AdSkipReason.busy);
      return false;
    }
    if (!safeScreen) {
      skip(AdSkipReason.unsafeScreen);
      return false;
    }
    if (!_historyReady) {
      skip(AdSkipReason.historyUnavailable);
      return false;
    }
    if (_lastShown != null && now().difference(_lastShown!) < cooldown) {
      skip(AdSkipReason.cooldown);
      return false;
    }
    final ad = cache.take();
    if (ad == null) {
      skip(AdSkipReason.notReady);
      refresh(); // prepare a later opportunity; never show when this completes
      return false;
    }
    _showing = true;
    onShowingChanged(true);
    var finished = false;
    void finish() {
      if (finished) return;
      finished = true;
      _finishActive = null;
      release(ad);
      _showing = false;
      onShowingChanged(false);
      refresh();
    }

    _finishActive = finish;
    void failed() {
      if (finished) return;
      telemetry.record(
        AdAction.showFailed,
        AdFormatKind.appOpen,
        AdPlacement.appResume,
      );
      finish();
    }

    unawaited(
      Future<void>.sync(
        () => present(
          ad,
          () {
            if (finished || _disposed) return;
            _lastShown = now();
            unawaited(
              Future<void>.sync(
                () => writeLastShown(_lastShown!.millisecondsSinceEpoch),
              ).catchError((Object _) {}),
            );
          },
          () {
            if (!finished) {
              telemetry.record(
                AdAction.impression,
                AdFormatKind.appOpen,
                AdPlacement.appResume,
              );
            }
          },
          finish,
          failed,
        ),
      ).catchError((Object _) => failed()),
    );
    return true;
  }

  void dispose() {
    _disposed = true;
    _warmup?.cancel();
    _finishActive?.call();
    cache.dispose();
  }
}

class AppOpenAdManager {
  AppOpenAdManager._();
  static const cooldown = AppOpenController.cooldown;
  static const maxCacheAge = AppOpenController.maxCacheAge;
  static const _lastShownKey = 'app_open_last_shown_millis';
  static AppOpenController<AppOpenAd>? _controller;
  static int _consentRevision = -1;

  static bool get _allowed =>
      AdConfig.appOpenEnabled &&
      AdRuntime.instance.ready &&
      AdRuntime.instance.foreground &&
      !AdRuntime.instance.consent.busy;

  static Future<void> initialize() async {
    if (_controller != null || !AdConfig.appOpenEnabled) return;
    _consentRevision = AdRuntime.instance.consent.revision;
    final cache = AdCacheController<AppOpenAd>(
      load: _load,
      release: _release,
      allowed: () => _allowed,
      format: AdFormatKind.appOpen,
      placement: AdPlacement.appResume,
      ttl: maxCacheAge,
    );
    _controller = AppOpenController<AppOpenAd>(
      cache: cache,
      present: _present,
      release: _release,
      allowed: () => _allowed,
      readLastShown:
          () async =>
              (await SharedPreferences.getInstance()).getInt(_lastShownKey),
      writeLastShown: (millis) async {
        await (await SharedPreferences.getInstance()).setInt(
          _lastShownKey,
          millis,
        );
      },
      onShowingChanged: AdRuntime.instance.setFullscreen,
    );
    AdRuntime.instance.addListener(_refresh);
    await _controller!.initialize();
    _refresh();
  }

  static void _refresh() {
    final controller = _controller;
    if (controller == null) return;
    final revision = AdRuntime.instance.consent.revision;
    if (_consentRevision != revision) {
      _consentRevision = revision;
      controller.cache.invalidate();
    }
    controller.refresh();
  }

  static Future<AppOpenAd> _load() {
    final completer = Completer<AppOpenAd>();
    AdTelemetry.instance.record(
      AdAction.request,
      AdFormatKind.appOpen,
      AdPlacement.appResume,
    );
    unawaited(
      AppOpenAd.load(
        adUnitId: AdConfig.appOpenUnitId,
        request: const AdRequest(),
        adLoadCallback: AppOpenAdLoadCallback(
          onAdLoaded: completer.complete,
          onAdFailedToLoad:
              (error) => completer.completeError(
                AdLoadFailure(error.code, isIos: Platform.isIOS),
              ),
        ),
      ).catchError((Object error, StackTrace stack) {
        if (!completer.isCompleted) completer.completeError(error, stack);
      }),
    );
    return completer.future;
  }

  static Future<void> _present(
    AppOpenAd ad,
    void Function() shown,
    void Function() impression,
    void Function() dismissed,
    void Function() failed,
  ) {
    ad.fullScreenContentCallback = FullScreenContentCallback<AppOpenAd>(
      onAdShowedFullScreenContent: (_) => shown(),
      onAdImpression: (_) => impression(),
      onAdDismissedFullScreenContent: (_) => dismissed(),
      onAdFailedToShowFullScreenContent: (_, error) => failed(),
    );
    return ad.show();
  }

  static void _release(AppOpenAd ad) {
    unawaited(ad.dispose().catchError((Object _) {}));
  }

  static bool showIfAvailable({required bool safeScreen}) =>
      _controller?.tryShow(safeScreen: safeScreen) ?? false;

  static void dispose() {
    AdRuntime.instance.removeListener(_refresh);
    _controller?.dispose();
    _controller = null;
    _consentRevision = -1;
  }
}
