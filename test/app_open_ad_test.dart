import 'dart:async';

import 'package:fake_async/fake_async.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:my_shukatu/ads/ad_cache_controller.dart';
import 'package:my_shukatu/ads/ad_telemetry.dart';
import 'package:my_shukatu/ads/app_open_ad_manager.dart';

void main() {
  test('a missed opportunity never shows later when loading completes', () {
    fakeAsync((time) {
      final result = Completer<int>();
      final harness = _Harness(time, load: () => result.future);
      harness.controller.initialize();
      time.flushMicrotasks();
      expect(harness.controller.tryShow(safeScreen: true), isFalse);
      result.complete(1);
      time.flushMicrotasks();
      expect(harness.shows, 0);
      expect(harness.controller.tryShow(safeScreen: true), isTrue);
      expect(harness.shows, 1);
      harness.controller.dispose();
    });
  });

  test(
    'showing locks immediately and duplicate callbacks dispose only once',
    () {
      fakeAsync((time) {
        final harness = _Harness(time);
        harness.controller.initialize();
        time.flushMicrotasks();
        expect(harness.controller.tryShow(safeScreen: true), isTrue);
        expect(harness.controller.tryShow(safeScreen: true), isFalse);
        harness.dismiss!();
        harness.dismiss!();
        expect(harness.released, [1]);
        expect(harness.shows, 1);
        expect(harness.showing, isFalse);
        harness.controller.dispose();
      });
    },
  );

  test('four-hour expiration disposes an ad instead of showing it', () {
    fakeAsync((time) {
      var loads = 0;
      final next = Completer<int>();
      final harness = _Harness(
        time,
        load: () => ++loads == 1 ? Future.value(1) : next.future,
      );
      harness.controller.initialize();
      time.flushMicrotasks();
      time.elapse(const Duration(hours: 4));
      expect(harness.released, [1]);
      expect(harness.controller.tryShow(safeScreen: true), isFalse);
      expect(harness.shows, 0);
      harness.controller.dispose();
      next.complete(2);
      time.flushMicrotasks();
      expect(harness.released, [1, 2]);
    });
  });

  test(
    'persistent six-hour cooldown survives startup and is not shortened',
    () {
      fakeAsync((time) {
        final harness = _Harness(
          time,
          previous: DateTime.utc(2026, 12, 9).millisecondsSinceEpoch,
        );
        harness.controller.initialize();
        time.flushMicrotasks();
        time.elapse(const Duration(hours: 5, minutes: 59));
        expect(harness.controller.tryShow(safeScreen: true), isFalse);
        time.elapse(const Duration(minutes: 1));
        expect(harness.controller.tryShow(safeScreen: true), isTrue);
        time.flushMicrotasks();
        expect(
          harness.written,
          DateTime.utc(2026, 12, 9, 6).millisecondsSinceEpoch,
        );
        harness.dismiss!();
        expect(harness.controller.tryShow(safeScreen: true), isFalse);
        harness.controller.dispose();
      });
    },
  );

  test(
    'unsafe routes, missing consent and failed history block presentation',
    () {
      fakeAsync((time) {
        final harness = _Harness(time);
        harness.controller.initialize();
        time.flushMicrotasks();
        expect(harness.controller.tryShow(safeScreen: false), isFalse);
        harness.allowed = false;
        expect(harness.controller.tryShow(safeScreen: true), isFalse);
        expect(harness.shows, 0);
        harness.controller.dispose();
        final failed = _Harness(time, historyFails: true);
        failed.controller.initialize();
        time.flushMicrotasks();
        expect(failed.controller.tryShow(safeScreen: true), isFalse);
        expect(failed.shows, 0);
        failed.controller.dispose();
      });
    },
  );

  test('platform presentation failure releases the ad and unlocks the app', () {
    fakeAsync((time) {
      final harness = _Harness(time, showFails: true);
      harness.controller.initialize();
      time.flushMicrotasks();
      harness.controller.tryShow(safeScreen: true);
      time.flushMicrotasks();
      expect(harness.showing, isFalse);
      expect(harness.released, [1]);
      expect(harness.written, isNull);
      harness.controller.dispose();
    });
  });
}

class _Harness {
  _Harness(
    FakeAsync time, {
    Future<int> Function()? load,
    int? previous,
    bool historyFails = false,
    bool showFails = false,
  }) {
    DateTime now() => DateTime.utc(2026, 12, 9).add(time.elapsed);
    final cache = AdCacheController<int>(
      load: load ?? () async => ++loads,
      release: released.add,
      allowed: () => allowed,
      format: AdFormatKind.appOpen,
      placement: AdPlacement.appResume,
      ttl: AppOpenController.maxCacheAge,
      now: now,
    );
    controller = AppOpenController<int>(
      cache: cache,
      now: now,
      allowed: () => allowed,
      release: released.add,
      onShowingChanged: (value) => showing = value,
      readLastShown: () async {
        if (historyFails) throw StateError('storage unavailable');
        return previous;
      },
      writeLastShown: (value) async {
        written = value;
      },
      present: (ad, shown, impression, dismissed, failed) async {
        shows++;
        dismiss = dismissed;
        if (showFails) throw StateError('platform unavailable');
        shown();
        impression();
      },
    );
  }
  late AppOpenController<int> controller;
  bool allowed = true;
  bool showing = false;
  int loads = 0;
  int shows = 0;
  int? written;
  void Function()? dismiss;
  final released = <int>[];
}
