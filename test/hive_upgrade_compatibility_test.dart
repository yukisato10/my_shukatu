import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:hive/hive.dart';
import 'package:my_shukatu/db/hive_service.dart';
import 'package:my_shukatu/models/company.dart';

void main() {
  late Directory storage;

  setUpAll(() {
    Hive.registerAdapter(SelectionTrackAdapter());
    Hive.registerAdapter(SelectionPhaseAdapter());
    Hive.registerAdapter(DesireLevelAdapter());
    Hive.registerAdapter(ScheduleTypeAdapter());
    Hive.registerAdapter(ScheduleItemAdapter());
    Hive.registerAdapter(EsQaAdapter());
    Hive.registerAdapter(CompanyAdapter());
  });

  setUp(() async {
    storage = await Directory.systemTemp.createTemp('my_shukatu_upgrade_');
    for (final name in ['companies.hive', 'profilebox.hive']) {
      await File('test/fixtures/v1_0_8/$name').copy('${storage.path}/$name');
    }
    Hive.init(storage.path);
    await Hive.openBox<Company>(HiveService.companyBoxName);
    await Hive.openBox(HiveService.profileBoxName);
  });

  tearDown(() async {
    await Hive.close();
    await storage.delete(recursive: true);
  });

  test(
    'opens v1.0.8 company, credentials, schedules and all ES categories',
    () {
      final box = HiveService.companyBox();
      expect(box.keys, [7, 42, for (var i = 0; i < 13; i++) 100 + i]);
      final company = box.get(7)!;
      expect(company.key, 7);
      expect(company.name, '互換性テスト株式会社');
      expect(company.mypageUrl, 'https://example.invalid/mypage');
      expect(company.mypageid, 'fixture-user');
      expect(company.mypagePassword, 'fixture-password-not-real');
      expect(company.industry, 'IT ・ 通信');
      expect(company.createdAt, DateTime.utc(2026, 1, 2, 3, 4, 5));
      expect(company.updatedAt, DateTime.utc(2026, 2, 3, 4, 5, 6));
      expect(company.track, SelectionTrack.early);
      expect(company.phase, SelectionPhase.interview2);
      expect(company.note, '架空の企業メモ');
      expect(company.desireLevel, DesireLevel.high);
      expect(company.schedules.map((s) => s.type), ScheduleType.values);
      for (final schedule in company.schedules) {
        expect(
          schedule.dateTime,
          DateTime.utc(2026, 12, 10 + schedule.type.index, 1, 30),
        );
        expect(
          schedule.note,
          schedule.type == ScheduleType.other
              ? null
              : '予定 ${schedule.type.name}',
        );
      }
      expect(company.esQasSummer.single.question, '夏の質問');
      expect(company.esQasSummer.single.answer, '架空の夏ES');
      expect(company.esQasWinter.single.question, '冬の質問');
      expect(company.esQasWinter.single.answer, '架空の冬ES');
      expect(company.esQasEarly.single.question, '早期の質問');
      expect(company.esQasEarly.single.answer, '架空の早期ES');
      expect(company.esQasMain.single.question, '本選考の質問');
      expect(company.esQasMain.single.answer, '架空の本選考ES');
      for (final phase in SelectionPhase.values) {
        final item = box.get(100 + phase.index)!;
        expect(item.phase, phase);
        expect(
          item.track,
          SelectionTrack.values[phase.index % SelectionTrack.values.length],
        );
        expect(
          item.desireLevel,
          DesireLevel.values[phase.index % DesireLevel.values.length],
        );
      }
      final optional = box.get(42)!;
      expect(optional.mypageUrl, isNull);
      expect(optional.mypageid, isNull);
      expect(optional.mypagePassword, isNull);
      expect(optional.industry, isNull);
      expect(optional.note, isNull);
      expect(optional.desireLevel, isNull);
      expect(optional.schedules, isEmpty);
      expect(optional.esQasSummer, isEmpty);
      expect(optional.esQasWinter, isEmpty);
      expect(optional.esQasEarly, isEmpty);
      expect(optional.esQasMain, isEmpty);
    },
  );

  test(
    'updates legacy records locally and preserves keys after reopening',
    () async {
      var box = HiveService.companyBox();
      final keys = box.keys.toList();
      final company = box.get(7)!;
      company.note = '端末内で更新したメモ';
      company.schedules.add(
        ScheduleItem(
          type: ScheduleType.other,
          dateTime: DateTime.utc(2027, 1, 1),
          note: '追加した予定',
        ),
      );
      company.esQasMain.single.answer = '端末内で更新したES';
      await company.save();
      await box.close();
      box = await Hive.openBox<Company>(HiveService.companyBoxName);
      expect(box.keys, keys);
      final reopened = box.get(7)!;
      expect(reopened.key, 7);
      expect(reopened.note, '端末内で更新したメモ');
      expect(reopened.mypagePassword, 'fixture-password-not-real');
      expect(reopened.schedules, hasLength(11));
      expect(reopened.schedules.last.note, '追加した予定');
      expect(reopened.esQasMain.single.answer, '端末内で更新したES');
      expect(reopened.esQasSummer.single.answer, '架空の夏ES');
      expect(box.get(42)!.name, '任意項目なし');
      final newKey = await box.add(
        Company(
          name: '追加した架空企業',
          createdAt: DateTime.utc(2027, 1, 1),
          updatedAt: DateTime.utc(2027, 1, 1),
        ),
      );
      expect(keys, isNot(contains(newKey)));
      expect(box.keys, containsAll(keys));
    },
  );

  test(
    'preserves profile text, custom items and unknown keys on local save',
    () async {
      var box = HiveService.profileBox();
      for (final entry
          in {
            'intro': '架空の自己紹介',
            'gakuchika': '架空のガクチカ',
            'research': '架空の研究内容',
            'strengthWeakness': '架空の強みと弱み',
            'intern': '架空のインターン',
            'circle': '架空のサークル',
            'cert': '架空の資格',
          }.entries) {
        expect(box.get(entry.key), entry.value);
      }
      final custom =
          jsonDecode(box.get('customProfileItemsV1') as String) as List;
      expect(custom.single, {
        'id': 'legacy-custom-1',
        'title': '追加項目',
        'content': '架空の追加情報',
      });
      await box.put('intro', '端末内で更新した自己紹介');
      await box.close();
      box = await Hive.openBox(HiveService.profileBoxName);
      expect(box.get('intro'), '端末内で更新した自己紹介');
      expect(box.get('research'), '架空の研究内容');
      expect(jsonDecode(box.get('customProfileItemsV1') as String), custom);
      expect(box.get('unknownFutureKey'), '保持する追加データ');
    },
  );
}
