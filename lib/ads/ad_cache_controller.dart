import 'dart:async';

import 'package:flutter/foundation.dart';

import 'ad_telemetry.dart';

enum AdFailureKind { invalidRequest, noFill, transient }

class AdLoadFailure implements Exception {
  const AdLoadFailure(this.code, {this.isIos = false});
  final int code;
  final bool isIos;
  AdFailureKind get kind {
    // iOS no-fill=1, while Android invalid-request=1: never compare the raw
    // integer across platforms when deciding whether a retry is worthwhile.
    if (isIos ? const [0, 10, 12, 20, 21].contains(code) : code == 1) {
      return AdFailureKind.invalidRequest;
    }
    if (code == (isIos ? 1 : 3)) return AdFailureKind.noFill;
    return AdFailureKind.transient;
  }
}

class AdRetryPolicy {
  const AdRetryPolicy({this.maxRetries = 3});
  final int maxRetries;

  Duration? delayAfter(
    int failures, {
    AdFailureKind kind = AdFailureKind.transient,
  }) {
    if (kind == AdFailureKind.invalidRequest || failures > maxRetries) {
      return null;
    }
    final base = kind == AdFailureKind.noFill ? 30 : 5;
    return Duration(seconds: (base * (1 << (failures - 1))).clamp(1, 300));
  }
}

/// One SDK request and one cached object per slot, with bounded retries.
class AdCacheController<T> extends ChangeNotifier {
  AdCacheController({
    required this.load,
    required this.release,
    required this.allowed,
    required this.format,
    required this.placement,
    required this.ttl,
    DateTime Function()? now,
    AdTelemetry? telemetry,
    this.retryPolicy = const AdRetryPolicy(),
  }) : now = now ?? DateTime.now,
       telemetry = telemetry ?? AdTelemetry.instance;

  final Future<T> Function() load;
  final void Function(T) release;
  final bool Function() allowed;
  final AdFormatKind format;
  final AdPlacement placement;
  final Duration ttl;
  final DateTime Function() now;
  final AdTelemetry telemetry;
  final AdRetryPolicy retryPolicy;
  T? _ad;
  DateTime? _loadedAt;
  DateTime? _retryAt;
  DateTime? _exhaustedAt;
  Timer? _retryTimer;
  Timer? _expiryTimer;
  int _generation = 0;
  int _failures = 0;
  bool _loading = false;
  bool _active = false;
  bool _disposed = false;
  bool _exhausted = false;

  T? get ad => _ad;
  bool get isLoading => _loading;
  bool get isExhausted => _exhausted;
  bool get isFresh =>
      _ad != null &&
      _loadedAt != null &&
      !now().isBefore(_loadedAt!) &&
      now().difference(_loadedAt!) < ttl;

  void setActive(bool active) {
    if (_disposed) return;
    final reappeared = active && !_active;
    _active = active;
    if (!active) {
      _retryTimer?.cancel();
      _retryTimer = null;
      return;
    }
    // A short tab switch cannot bypass the retry limit. A genuine return after
    // a long outage may start one new bounded cycle, never an automatic loop.
    if (reappeared &&
        _exhaustedAt != null &&
        now().difference(_exhaustedAt!) >= const Duration(minutes: 15)) {
      _failures = 0;
      _exhausted = false;
      _exhaustedAt = null;
      _retryAt = null;
    }
    expireIfNeeded();
    _ensureLoaded();
  }

  void expireIfNeeded() {
    if (_ad == null || isFresh) return;
    _releaseCached();
    telemetry.record(AdAction.expired, format, placement);
    if (!_disposed) notifyListeners();
  }

  T? take() {
    expireIfNeeded();
    if (!_active || !allowed() || !isFresh) return null;
    final result = _ad;
    _ad = null;
    _loadedAt = null;
    _expiryTimer?.cancel();
    notifyListeners();
    return result;
  }

  void _ensureLoaded() {
    if (_disposed ||
        !_active ||
        !allowed() ||
        _loading ||
        _ad != null ||
        _exhausted) {
      return;
    }
    final retryAt = _retryAt;
    if (retryAt != null && now().isBefore(retryAt)) {
      _retryTimer ??= Timer(retryAt.difference(now()), () {
        _retryTimer = null;
        _ensureLoaded();
      });
      return;
    }
    _retryAt = null;
    _loading = true;
    final generation = _generation;
    final started = now();
    telemetry.record(
      AdAction.loadAttempt,
      format,
      placement,
      attempt: _failures + 1,
    );
    unawaited(
      Future<T>.sync(load).then(
        (ad) {
          if (!_disposed && generation == _generation) _loading = false;
          if (_disposed || generation != _generation || !allowed()) {
            release(ad);
            return;
          }
          _loading = false;
          _failures = 0;
          _ad = ad;
          _loadedAt = now();
          telemetry.record(
            AdAction.loaded,
            format,
            placement,
            latencyMs: now().difference(started).inMilliseconds,
          );
          _expiryTimer = Timer(ttl, () {
            expireIfNeeded();
            _ensureLoaded();
          });
          notifyListeners();
        },
        onError: (Object error, StackTrace stack) {
          if (_disposed || generation != _generation) return;
          _loading = false;
          final code = error is AdLoadFailure ? error.code : null;
          final kind =
              error is AdLoadFailure ? error.kind : AdFailureKind.transient;
          _failures++;
          telemetry.record(
            AdAction.loadFailed,
            format,
            placement,
            errorCode: code,
            latencyMs: now().difference(started).inMilliseconds,
            attempt: _failures,
          );
          final delay = retryPolicy.delayAfter(_failures, kind: kind);
          _exhausted = delay == null;
          _exhaustedAt =
              _exhausted && kind != AdFailureKind.invalidRequest ? now() : null;
          _retryAt = delay == null ? null : now().add(delay);
          if (_exhausted) {
            telemetry.record(
              AdAction.skipped,
              format,
              placement,
              reason: AdSkipReason.exhausted,
            );
          }
          _ensureLoaded();
          notifyListeners();
        },
      ),
    );
  }

  /// Consent changes invalidate in-flight results as well as already loaded ads.
  void invalidate() {
    if (_disposed) return;
    _generation++;
    _loading = false;
    _retryTimer?.cancel();
    _retryTimer = null;
    _retryAt = null;
    _failures = 0;
    _exhausted = false;
    _exhaustedAt = null;
    _releaseCached();
    notifyListeners();
  }

  void _releaseCached() {
    final ad = _ad;
    _ad = null;
    _loadedAt = null;
    _expiryTimer?.cancel();
    _expiryTimer = null;
    if (ad != null) release(ad);
  }

  @override
  void dispose() {
    _disposed = true;
    _generation++;
    _retryTimer?.cancel();
    _releaseCached();
    super.dispose();
  }
}
