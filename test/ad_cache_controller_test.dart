import 'dart:async';

import 'package:fake_async/fake_async.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:my_shukatu/ads/ad_cache_controller.dart';
import 'package:my_shukatu/ads/ad_telemetry.dart';

void main() {
  test(
    'iOS no-fill and invalid-request codes are normalized independently',
    () {
      const policy = AdRetryPolicy();
      expect(
        policy.delayAfter(1, kind: const AdLoadFailure(1, isIos: true).kind),
        const Duration(seconds: 30),
      );
      expect(
        policy.delayAfter(1, kind: const AdLoadFailure(0, isIos: true).kind),
        isNull,
      );
      expect(policy.delayAfter(1, kind: const AdLoadFailure(1).kind), isNull);
      expect(
        policy.delayAfter(1, kind: const AdLoadFailure(3).kind),
        const Duration(seconds: 30),
      );
    },
  );
  test('consent blocks requests and repeated activation shares one flight', () {
    fakeAsync((time) {
      var allowed = false;
      var requests = 0;
      final result = Completer<int>();
      final released = <int>[];
      final cache = _cache(
        time,
        () {
          requests++;
          return result.future;
        },
        allowed: () => allowed,
        released: released,
      );
      cache.setActive(true);
      expect(requests, 0);
      allowed = true;
      cache.setActive(true);
      cache.setActive(true);
      expect(requests, 1);
      result.complete(7);
      time.flushMicrotasks();
      cache.setActive(false);
      cache.setActive(true);
      expect(cache.ad, 7);
      expect(requests, 1);
      cache.dispose();
      expect(released, [7]);
    });
  });

  test(
    'network failures back off 5/10/20 seconds and stop after three retries',
    () {
      fakeAsync((time) {
        var requests = 0;
        final cache = _cache(time, () {
          requests++;
          throw const AdLoadFailure(2);
        });
        cache.setActive(true);
        time.flushMicrotasks();
        expect(requests, 1);
        expect(cache.isExhausted, isFalse);
        for (final seconds in [5, 10, 20]) {
          time.elapse(Duration(seconds: seconds - 1));
          final before = requests;
          time.elapse(const Duration(seconds: 1));
          expect(requests, before + 1);
        }
        expect(requests, 4);
        expect(cache.isExhausted, isTrue);
        cache.setActive(false);
        cache.setActive(true);
        time.flushMicrotasks();
        expect(requests, 4);
        time.elapse(const Duration(hours: 1));
        expect(requests, 4);
        cache.dispose();
      });
    },
  );

  test('no-fill waits longer and invalid IDs are never retried', () {
    fakeAsync((time) {
      var noFill = 0;
      var invalid = 0;
      final cache = _cache(time, () {
        noFill++;
        throw const AdLoadFailure(3);
      });
      final invalidCache = _cache(time, () {
        invalid++;
        throw const AdLoadFailure(1);
      });
      cache.setActive(true);
      invalidCache.setActive(true);
      time.flushMicrotasks();
      time.elapse(const Duration(seconds: 29));
      expect(noFill, 1);
      time.elapse(const Duration(seconds: 1));
      expect(noFill, 2);
      time.elapse(const Duration(minutes: 10));
      expect(invalid, 1);
      cache.dispose();
      invalidCache.dispose();
    });
  });

  test(
    'a genuine return after a long outage starts only one new bounded cycle',
    () {
      fakeAsync((time) {
        var requests = 0;
        final cache = _cache(time, () {
          requests++;
          throw const AdLoadFailure(2);
        });
        cache.setActive(true);
        time.flushMicrotasks();
        time.elapse(const Duration(seconds: 35));
        expect(requests, 4);
        cache.setActive(false);
        time.elapse(const Duration(minutes: 15));
        expect(requests, 4);
        cache.setActive(true);
        time.flushMicrotasks();
        expect(requests, 5);
        time.elapse(const Duration(seconds: 35));
        expect(requests, 8);
        time.elapse(const Duration(hours: 1));
        expect(requests, 8);
        cache.dispose();
      });
    },
  );

  test(
    'hidden slots cancel retry timers and resume without resetting the budget',
    () {
      fakeAsync((time) {
        var requests = 0;
        final cache = _cache(time, () {
          requests++;
          throw const AdLoadFailure(2);
        });
        cache.setActive(true);
        time.flushMicrotasks();
        time.elapse(const Duration(seconds: 2));
        cache.setActive(false);
        time.elapse(const Duration(seconds: 2));
        expect(requests, 1);
        cache.setActive(true);
        time.elapse(const Duration(seconds: 1));
        expect(requests, 2);
        cache.setActive(false);
        time.elapse(const Duration(minutes: 5));
        expect(requests, 2);
        cache.dispose();
      });
    },
  );

  test('expired hidden ads are disposed without background requests', () {
    fakeAsync((time) {
      var requests = 0;
      final released = <int>[];
      final cache = _cache(time, () async => ++requests, released: released);
      cache.setActive(true);
      time.flushMicrotasks();
      cache.setActive(false);
      time.elapse(const Duration(hours: 4));
      expect(cache.ad, isNull);
      expect(cache.take(), isNull);
      expect(released, [1]);
      expect(requests, 1);
      cache.dispose();
    });
  });

  test('late results after disposal release the ad and do not notify', () {
    fakeAsync((time) {
      final result = Completer<int>();
      final released = <int>[];
      final cache = _cache(time, () => result.future, released: released);
      cache.setActive(true);
      cache.dispose();
      result.complete(99);
      time.flushMicrotasks();
      expect(released, [99]);
    });
  });

  test('revoked consent invalidates cached and in-flight generations', () {
    fakeAsync((time) {
      final old = Completer<int>();
      final fresh = Completer<int>();
      var allowed = true;
      var calls = 0;
      final released = <int>[];
      final cache = _cache(
        time,
        () => ++calls == 1 ? old.future : fresh.future,
        allowed: () => allowed,
        released: released,
      );
      cache.setActive(true);
      allowed = false;
      cache.invalidate();
      cache.setActive(false);
      allowed = true;
      cache.setActive(true);
      old.complete(1);
      fresh.complete(2);
      time.flushMicrotasks();
      expect(released, [1]);
      expect(cache.ad, 2);
      cache.invalidate();
      expect(released, [1, 2]);
      cache.dispose();
    });
  });

  test('latency and failures are recorded with typed fields only', () {
    fakeAsync((time) {
      final events = <Map<String, Object>>[];
      final result = Completer<int>();
      final cache = _cache(
        time,
        () => result.future,
        telemetry: AdTelemetry(
          sink: (event) async {
            events.add(event);
          },
        ),
      );
      cache.setActive(true);
      time.elapse(const Duration(milliseconds: 250));
      result.complete(1);
      time.flushMicrotasks();
      expect(events.map((e) => e['action']), ['loadAttempt', 'loaded']);
      expect(events.last['latency_ms'], 250);
      expect(
        events.last.keys,
        unorderedEquals([
          'action',
          'ad_format',
          'placement',
          'test_ad',
          'latency_ms',
        ]),
      );
      expect(events.last['test_ad'], 1);
      cache.dispose();
    });
  });

  test('telemetry failures cannot escape into application code', () async {
    final telemetry = AdTelemetry(
      sink: (_) async {
        throw StateError('unavailable');
      },
    );
    telemetry.record(
      AdAction.impression,
      AdFormatKind.banner,
      AdPlacement.home,
    );
    await Future<void>.delayed(Duration.zero);
  });
}

AdCacheController<int> _cache(
  FakeAsync time,
  Future<int> Function() load, {
  bool Function()? allowed,
  List<int>? released,
  AdTelemetry? telemetry,
}) {
  return AdCacheController<int>(
    load: load,
    release: (ad) => released?.add(ad),
    allowed: allowed ?? () => true,
    format: AdFormatKind.appOpen,
    placement: AdPlacement.appResume,
    ttl: const Duration(hours: 4),
    now: () => DateTime.utc(2026, 12, 9).add(time.elapsed),
    telemetry: telemetry,
  );
}
