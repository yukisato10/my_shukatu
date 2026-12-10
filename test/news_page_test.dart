import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:my_shukatu/pages/agent_page.dart';
import 'package:my_shukatu/widgets/native_ad_widget.dart';

JobNewsItem article(int i) => JobNewsItem(
  title: 'ニュース$i：企業や業界の動きがわかる長めの見出しを表示します',
  summary: i <= 3 ? '限定キーワードを含む要約です。' : 'その他の記事の要約です。',
  category: i == 1 ? '官公庁 ・ 自治体' : '就活',
  date: '2026/12/10',
  source: 'ニュース配信元',
  url: 'https://example.org/news/$i',
  imageUrl: '',
);

Widget page({
  required Future<List<JobNewsItem>> Function() load,
  double scale = 1,
}) => MaterialApp(
  builder:
      (context, child) => MediaQuery(
        data: MediaQuery.of(
          context,
        ).copyWith(textScaler: TextScaler.linear(scale)),
        child: child!,
      ),
  home: AgentPage(loadNews: load),
);

void main() {
  testWidgets('news-only screen keeps search and three-article ad spacing', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(390, 1600));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    var loads = 0;
    await tester.pumpWidget(
      page(
        load: () async {
          loads++;
          return List.generate(7, (i) => article(i + 1));
        },
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byType(TabBar), findsNothing);
    expect(find.byType(TabBarView), findsNothing);
    expect(find.text('就活サービス'), findsNothing);
    expect(find.text('就活ニュース'), findsOneWidget);
    expect(find.byType(NativeAdWidget), findsNWidgets(2));
    expect(find.byKey(const ValueKey('news-ad-3')), findsOneWidget);
    expect(find.byKey(const ValueKey('news-ad-6')), findsOneWidget);
    expect(
      tester.getTopLeft(find.byKey(const ValueKey('news-ad-3'))).dy,
      greaterThan(
        tester.getTopLeft(find.byKey(const ValueKey('news-row-2'))).dy,
      ),
    );
    expect(
      tester.getTopLeft(find.byKey(const ValueKey('news-ad-3'))).dy,
      lessThan(tester.getTopLeft(find.byKey(const ValueKey('news-row-3'))).dy),
    );

    // A summary search also works; no extra ad appears after the final article.
    await tester.enterText(find.byType(TextField), '限定キーワード');
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('news-row-2')), findsOneWidget);
    expect(find.byKey(const ValueKey('news-row-3')), findsNothing);
    expect(find.byType(NativeAdWidget), findsNothing);
    expect(loads, 1); // Local searching must not trigger a network fetch.

    await tester.tap(find.byIcon(Icons.close));
    await tester.pumpAndSettle();
    expect(find.byType(NativeAdWidget), findsNWidgets(2));
    expect(find.widgetWithText(FilterChip, '広告 ・ 出版'), findsOneWidget);
    expect(find.widgetWithText(FilterChip, 'コンサル'), findsOneWidget);
    expect(
      tester.getSize(find.byKey(const ValueKey('news-card')).first).height,
      lessThanOrEqualTo(100),
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets(
    'small screen and large text keep cards and article details usable',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(320, 568));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(page(load: () async => [article(1)], scale: 1.8));
      await tester.pumpAndSettle();
      expect(
        tester.getSize(find.byKey(const ValueKey('news-card'))).height,
        greaterThan(88),
      );
      expect(tester.takeException(), isNull);
      await tester.tap(find.byKey(const ValueKey('news-card')));
      await tester.pumpAndSettle();
      expect(find.byType(Dialog), findsOneWidget);
      expect(find.text('AI要約'), findsOneWidget);
      expect(tester.takeException(), isNull);
      await tester.ensureVisible(find.text('閉じる'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('閉じる'));
      await tester.pumpAndSettle();
      expect(find.byType(Dialog), findsNothing);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('failed news fetch can recover through pull-to-refresh', (
    tester,
  ) async {
    var loads = 0;
    await tester.pumpWidget(
      page(
        load: () async {
          if (++loads == 1) throw StateError('Synthetic news failure');
          return [article(1)];
        },
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('ニュース取得に失敗'), findsOneWidget);
    final refreshed =
        tester
            .state<RefreshIndicatorState>(find.byType(RefreshIndicator))
            .show();
    await tester.pumpAndSettle();
    await refreshed;
    expect(loads, 2);
    expect(find.textContaining('ニュース取得に失敗'), findsNothing);
    expect(find.byKey(const ValueKey('news-card')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
