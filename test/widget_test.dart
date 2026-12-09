import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hive/hive.dart';
import 'package:my_shukatu/db/hive_service.dart';
import 'package:my_shukatu/models/company.dart';
import 'package:my_shukatu/pages/company_page.dart';
import 'package:my_shukatu/pages/memo_page.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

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
    // Use Hive's memory backend in the fake widget clock. Real-file reopen
    // coverage lives in hive_upgrade_compatibility_test.dart.
    await Hive.openBox<Company>(
      HiveService.companyBoxName,
      bytes: await File('test/fixtures/v1_0_8/companies.hive').readAsBytes(),
    );
    await Hive.openBox(
      HiveService.profileBoxName,
      bytes: await File('test/fixtures/v1_0_8/profilebox.hive').readAsBytes(),
    );
    // Prevent real ad SDK calls; returning no banner size hides the test ad.
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(
          const MethodChannel('plugins.flutter.io/google_mobile_ads'),
          (call) async {
            if (call.method == 'AdSize#getAnchoredAdaptiveBannerAdSize') {
              return null;
            }
            throw StateError(
              'Unexpected advertising platform call: ${call.method}',
            );
          },
        );
  });

  tearDown(() async {
    await Hive.close();
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(
          const MethodChannel('plugins.flutter.io/google_mobile_ads'),
          null,
        );
  });

  testWidgets('lists and deletes a local company without Firebase or sign-in', (
    tester,
  ) async {
    await tester.pumpWidget(const MaterialApp(home: CompanyPage()));
    await tester.pumpAndSettle();
    expect(find.text('任意項目なし'), findsOneWidget);
    await tester.longPress(find.text('任意項目なし'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, '削除'));
    await tester.pumpAndSettle();
    expect(HiveService.companyBox().containsKey(42), isFalse);
    expect(HiveService.companyBox().get(7)!.name, '互換性テスト株式会社');
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets(
    'edits and revisits an existing profile without Firebase or sign-in',
    (tester) async {
      await tester.pumpWidget(const MaterialApp(home: MemoPage()));
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('編集'));
      await tester.pumpAndSettle();
      final intro = find.byType(TextField).first;
      expect(tester.widget<TextField>(intro).controller!.text, '架空の自己紹介');
      await tester.enterText(intro, 'オフラインで更新した自己紹介');
      await tester.pump(const Duration(milliseconds: 400));
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpWidget(const MaterialApp(home: MemoPage()));
      await tester.pumpAndSettle();
      await tester.tap(find.text('自己紹介'));
      await tester.pumpAndSettle();
      expect(find.text('オフラインで更新した自己紹介'), findsOneWidget);
      expect(HiveService.profileBox().get('unknownFutureKey'), '保持する追加データ');
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );
}
