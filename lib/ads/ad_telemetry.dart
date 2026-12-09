import 'dart:async';

import 'package:firebase_analytics/firebase_analytics.dart';
import 'package:flutter/foundation.dart';

import '../config/ad_config.dart';

enum AdFormatKind { banner, native, appOpen }

enum AdPlacement {
  home,
  companies,
  companyForm,
  profile,
  news,
  appResume,
  unspecified,
}

enum AdAction {
  loadAttempt,
  refreshLoaded,
  refreshFailed,
  request,
  loaded,
  loadFailed,
  impression,
  opportunity,
  skipped,
  expired,
  showFailed,
}

enum AdSkipReason {
  consent,
  hidden,
  notReady,
  cooldown,
  busy,
  unsafeScreen,
  historyUnavailable,
  exhausted,
}

typedef AdEventSink = Future<void> Function(Map<String, Object> parameters);

/// Diagnostic events only. Never manually emits ad_impression or revenue.
class AdTelemetry {
  AdTelemetry({AdEventSink? sink}) : _sink = sink ?? _analytics;
  static final instance = AdTelemetry();
  final AdEventSink _sink;

  static Future<void> _analytics(Map<String, Object> parameters) async {
    if (!kReleaseMode && !const bool.fromEnvironment('AD_DIAGNOSTICS_DEBUG')) {
      return;
    }
    await FirebaseAnalytics.instance.logEvent(
      name: 'ad_diagnostic',
      parameters: parameters,
    );
  }

  void record(
    AdAction action,
    AdFormatKind format,
    AdPlacement placement, {
    AdSkipReason? reason,
    int? errorCode,
    int? latencyMs,
    int? attempt,
  }) {
    // An allowlist of typed values prevents UI text, URLs and credentials leaking.
    final parameters = <String, Object>{
      'action': action.name,
      'ad_format': format.name,
      'placement': placement.name,
      'test_ad': AdConfig.useTestAds ? 1 : 0,
      if (reason != null) 'reason': reason.name,
      if (errorCode != null) 'error_code': errorCode,
      if (latencyMs != null) 'latency_ms': latencyMs,
      if (attempt != null) 'attempt': attempt,
    };
    unawaited(
      Future<void>.sync(() => _sink(parameters)).catchError((Object _) {}),
    );
  }
}
