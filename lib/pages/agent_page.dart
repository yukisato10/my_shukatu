import 'dart:math' as math;

import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../content/public_content_service.dart';
import '../widgets/native_ad_widget.dart';

class AgentPage extends StatefulWidget {
  const AgentPage({super.key, this.loadNews});

  final Future<List<JobNewsItem>> Function()? loadNews;

  @override
  State<AgentPage> createState() => _AgentPageState();
}

class _AgentPageState extends State<AgentPage>
    with AutomaticKeepAliveClientMixin {
  final TextEditingController _searchController = TextEditingController();
  late Future<List<JobNewsItem>> _newsFuture;
  String _selectedNewsCategory = 'すべて';
  String _searchText = '';

  @override
  bool get wantKeepAlive => true;

  static const List<String> _newsCategories = [
    'すべて',
    '就活',
    'IT ・ 通信',
    '人材 ・ 教育',
    'メーカー',
    '金融',
    '商社',
    '広告 ・ 出版',
    'コンサル',
    'インフラ ・ 交通',
    '不動産 ・ 建設',
    '旅行 ・ 観光',
    '医療 ・ 福祉',
    '官公庁 ・ 自治体',
    '小売 ・ 流通',
    'その他',
  ];

  @override
  void initState() {
    super.initState();
    _newsFuture = _fetchNews();
  }

  @override
  void didUpdateWidget(AgentPage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.loadNews != oldWidget.loadNews) _newsFuture = _fetchNews();
  }

  Future<List<JobNewsItem>> _fetchNews() async {
    final loader = widget.loadNews;
    if (loader != null) return loader();
    final snapshot = await PublicContentService.fetchNews();
    return snapshot.docs.map((doc) {
      final data = doc.data();
      return JobNewsItem(
        title: (data['title'] ?? '').toString(),
        summary:
            (data['summary'] ?? data['description'] ?? '概要はありません').toString(),
        category: (data['category'] ?? 'その他').toString(),
        date: _formatTimestamp(data['publishedAt'] ?? data['createdAt']),
        source: (data['source'] ?? '不明').toString(),
        url: (data['url'] ?? '').toString(),
        imageUrl: (data['imageUrl'] ?? '').toString(),
      );
    }).toList();
  }

  Future<void> _refreshNews() async {
    final future = _fetchNews();
    setState(() {
      _newsFuture = future;
    });
    try {
      await future;
    } catch (_) {
      // FutureBuilder presents the error and pull-to-refresh remains available.
    }
  }

  List<JobNewsItem> _filterNews(List<JobNewsItem> newsList) {
    final keyword = _searchText.trim().toLowerCase();
    return newsList.where((news) {
      final matchesCategory =
          _selectedNewsCategory == 'すべて' ||
          news.category == _selectedNewsCategory;
      return matchesCategory &&
          (keyword.isEmpty ||
              news.title.toLowerCase().contains(keyword) ||
              news.summary.toLowerCase().contains(keyword) ||
              news.category.toLowerCase().contains(keyword) ||
              news.source.toLowerCase().contains(keyword));
    }).toList();
  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  Widget _buildHeader() => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      const Row(
        children: [
          Icon(Icons.article_outlined, size: 22),
          SizedBox(width: 8),
          Expanded(
            child: Text(
              '就活ニュース',
              style: TextStyle(fontSize: 19, fontWeight: FontWeight.bold),
            ),
          ),
        ],
      ),
      const SizedBox(height: 10),
      _SearchBox(
        controller: _searchController,
        onChanged: (value) => setState(() => _searchText = value),
        onClear:
            () => setState(() {
              _searchController.clear();
              _searchText = '';
            }),
      ),
      const SizedBox(height: 8),
      _CategoryChips(
        categories: _newsCategories,
        selectedCategory: _selectedNewsCategory,
        onSelected:
            (category) => setState(() => _selectedNewsCategory = category),
      ),
      const SizedBox(height: 8),
    ],
  );

  @override
  Widget build(BuildContext context) {
    super.build(context);
    return Scaffold(
      backgroundColor: const Color(0xFFF8FAFC),
      body: SafeArea(
        child: FutureBuilder<List<JobNewsItem>>(
          future: _newsFuture,
          builder: (context, snapshot) {
            final waiting =
                snapshot.connectionState == ConnectionState.waiting &&
                !snapshot.hasData;
            final news = _filterNews(snapshot.data ?? const []);
            final Widget? message =
                waiting
                    ? const _LoadingBox()
                    : snapshot.hasError
                    ? const _ErrorBox(message: 'ニュース取得に失敗しました。下に引いて再読み込みできます。')
                    : news.isEmpty
                    ? const _EmptyNewsBox()
                    : null;
            final rows =
                message != null ? 1 : news.length + (news.length - 1) ~/ 3;
            return RefreshIndicator(
              onRefresh: _refreshNews,
              child: ListView.builder(
                key: const PageStorageKey('news-list'),
                physics: const AlwaysScrollableScrollPhysics(),
                padding: const EdgeInsets.fromLTRB(12, 12, 12, 24),
                itemCount: rows + 1,
                itemBuilder: (context, index) {
                  if (index == 0) return _buildHeader();
                  if (message != null) return message;
                  final slot = index - 1;
                  // Three articles then one ad; never an ad after the last article.
                  if (slot % 4 == 3) {
                    return Padding(
                      key: ValueKey('news-ad-${(slot ~/ 4 + 1) * 3}'),
                      padding: const EdgeInsets.only(bottom: 8),
                      child: const NativeAdWidget(),
                    );
                  }
                  final newsIndex = slot - slot ~/ 4;
                  return Padding(
                    key: ValueKey('news-row-$newsIndex'),
                    padding: const EdgeInsets.only(bottom: 8),
                    child: _NewsCard(news: news[newsIndex]),
                  );
                },
              ),
            );
          },
        ),
      ),
    );
  }
}

class JobNewsItem {
  final String title;
  final String summary;
  final String category;
  final String date;
  final String source;
  final String url;
  final String imageUrl;

  const JobNewsItem({
    required this.title,
    required this.summary,
    required this.category,
    required this.date,
    required this.source,
    required this.url,
    required this.imageUrl,
  });
}

class _CategoryChips extends StatelessWidget {
  final List<String> categories;
  final String selectedCategory;
  final ValueChanged<String> onSelected;

  const _CategoryChips({
    required this.categories,
    required this.selectedCategory,
    required this.onSelected,
  });

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Row(
        children:
            categories.map((category) {
              final selected = selectedCategory == category;

              return Padding(
                padding: const EdgeInsets.only(right: 8),
                child: FilterChip(
                  label: Text(category),
                  selected: selected,
                  onSelected: (_) => onSelected(category),
                  showCheckmark: false,
                  selectedColor: const Color(0xFFDDF6F6),
                  backgroundColor: Colors.grey.shade100,
                  side: BorderSide(
                    color:
                        selected
                            ? const Color(0xFF2CA6A4)
                            : Colors.grey.shade300,
                  ),
                  labelStyle: TextStyle(
                    fontSize: 12,
                    fontWeight: selected ? FontWeight.bold : FontWeight.normal,
                    color:
                        selected
                            ? const Color(0xFF167A7A)
                            : Colors.grey.shade700,
                  ),
                ),
              );
            }).toList(),
      ),
    );
  }
}

class _SearchBox extends StatelessWidget {
  final TextEditingController controller;
  final ValueChanged<String> onChanged;
  final VoidCallback onClear;

  const _SearchBox({
    required this.controller,
    required this.onChanged,
    required this.onClear,
  });

  @override
  Widget build(BuildContext context) {
    return TextField(
      controller: controller,
      onChanged: onChanged,
      textInputAction: TextInputAction.search,
      decoration: InputDecoration(
        hintText: 'キーワードで検索',
        prefixIcon: const Icon(Icons.search),
        suffixIcon:
            controller.text.isEmpty
                ? null
                : IconButton(onPressed: onClear, icon: const Icon(Icons.close)),
        filled: true,
        fillColor: Colors.grey.shade100,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: 14,
          vertical: 12,
        ),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: BorderSide(color: Colors.grey.shade200),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: BorderSide(color: Colors.grey.shade200),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: const BorderSide(color: Color(0xFF2CA6A4), width: 1.4),
        ),
      ),
    );
  }
}

class _NewsCard extends StatelessWidget {
  final JobNewsItem news;

  const _NewsCard({required this.news});

  @override
  Widget build(BuildContext context) {
    final scale = MediaQuery.textScalerOf(context).scale(13.5) / 13.5;
    final height = 72.0 * math.max(1.0, scale);
    const thumbnailWidth = 88.0;
    final hasImage = news.imageUrl.trim().isNotEmpty;
    return InkWell(
      key: const ValueKey('news-card'),
      onTap:
          news.url.trim().isEmpty
              ? null
              : () => _showNewsOpenDialog(context, news),
      borderRadius: BorderRadius.circular(14),
      child: Container(
        padding: const EdgeInsets.all(8),
        decoration: _compactCardDecoration(),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            ClipRRect(
              borderRadius: BorderRadius.circular(10),
              child: SizedBox(
                width: thumbnailWidth,
                height: height,
                child:
                    hasImage
                        ? Image.network(
                          news.imageUrl,
                          fit: BoxFit.cover,
                          cacheWidth:
                              (thumbnailWidth *
                                      MediaQuery.devicePixelRatioOf(context))
                                  .ceil(),
                          errorBuilder:
                              (context, error, stackTrace) =>
                                  _NewsImageFallback(category: news.category),
                        )
                        : _NewsImageFallback(category: news.category),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: SizedBox(
                height: height,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Flexible(child: _CategoryBadge(text: news.category)),
                        if (news.date.isNotEmpty) ...[
                          const SizedBox(width: 6),
                          Flexible(
                            child: Text(
                              news.date,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                fontSize: 10,
                                height: 1.2,
                                color: Colors.grey.shade500,
                              ),
                            ),
                          ),
                        ],
                      ],
                    ),
                    const SizedBox(height: 4),
                    Expanded(
                      child: Text(
                        news.title,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 13.5,
                          fontWeight: FontWeight.bold,
                          height: 1.3,
                          color: Color(0xFF111827),
                        ),
                      ),
                    ),
                    const SizedBox(height: 4),
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            news.source,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              fontSize: 10,
                              height: 1.2,
                              color: Colors.grey.shade500,
                            ),
                          ),
                        ),
                        const SizedBox(width: 4),
                        Icon(
                          Icons.open_in_new_rounded,
                          size: 14,
                          color: Colors.grey.shade400,
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

Future<void> _showNewsOpenDialog(BuildContext context, JobNewsItem news) async {
  if (news.url.trim().isEmpty) return;

  final shouldOpen = await showDialog<bool>(
    context: context,
    barrierDismissible: true,
    builder: (dialogContext) {
      final hasImage = news.imageUrl.trim().isNotEmpty;

      return Dialog(
        insetPadding: const EdgeInsets.symmetric(horizontal: 22, vertical: 24),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(22)),
        child: ClipRRect(
          borderRadius: BorderRadius.circular(22),
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (hasImage)
                  AspectRatio(
                    aspectRatio: 16 / 9,
                    child: Image.network(
                      news.imageUrl,
                      width: double.infinity,
                      fit: BoxFit.cover,
                      errorBuilder: (context, error, stackTrace) {
                        return _NewsDialogImageFallback(
                          category: news.category,
                        );
                      },
                    ),
                  )
                else
                  _NewsDialogImageFallback(category: news.category),

                Padding(
                  padding: const EdgeInsets.fromLTRB(18, 16, 18, 16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Wrap(
                        spacing: 8,
                        runSpacing: 6,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          _CategoryBadge(text: news.category),
                          if (news.date.isNotEmpty)
                            Text(
                              news.date,
                              style: TextStyle(
                                fontSize: 11,
                                color: Colors.grey.shade500,
                              ),
                            ),
                        ],
                      ),

                      const SizedBox(height: 10),

                      Text(
                        news.title,
                        maxLines: 4,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.bold,
                          height: 1.45,
                          color: Color(0xFF111827),
                        ),
                      ),

                      const SizedBox(height: 12),

                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(12),
                        decoration: BoxDecoration(
                          color: const Color(0xFFF8FAFC),
                          borderRadius: BorderRadius.circular(14),
                          border: Border.all(color: Colors.grey.shade200),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            const Row(
                              children: [
                                Icon(
                                  Icons.auto_awesome,
                                  size: 16,
                                  color: Color(0xFF167A7A),
                                ),
                                SizedBox(width: 6),
                                Text(
                                  'AI要約',
                                  style: TextStyle(
                                    fontSize: 12,
                                    fontWeight: FontWeight.bold,
                                    color: Color(0xFF167A7A),
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 7),
                            Text(
                              news.summary.trim().isEmpty
                                  ? '要約はありません。'
                                  : news.summary,
                              maxLines: 5,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                fontSize: 13,
                                height: 1.5,
                                color: Colors.grey.shade800,
                              ),
                            ),
                          ],
                        ),
                      ),

                      if (news.source.trim().isNotEmpty) ...[
                        const SizedBox(height: 10),
                        Text(
                          news.source,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 11,
                            color: Colors.grey.shade500,
                          ),
                        ),
                      ],

                      const SizedBox(height: 18),

                      Row(
                        children: [
                          Expanded(
                            child: OutlinedButton(
                              onPressed: () {
                                Navigator.of(dialogContext).pop(false);
                              },
                              style: OutlinedButton.styleFrom(
                                padding: const EdgeInsets.symmetric(
                                  vertical: 12,
                                ),
                                side: BorderSide(color: Colors.grey.shade300),
                                shape: RoundedRectangleBorder(
                                  borderRadius: BorderRadius.circular(999),
                                ),
                              ),
                              child: Text(
                                '閉じる',
                                style: TextStyle(
                                  fontSize: 13,
                                  fontWeight: FontWeight.bold,
                                  color: Colors.grey.shade700,
                                ),
                              ),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: ElevatedButton(
                              onPressed: () {
                                Navigator.of(dialogContext).pop(true);
                              },
                              style: ElevatedButton.styleFrom(
                                backgroundColor: const Color(0xFF167A7A),
                                foregroundColor: Colors.white,
                                elevation: 0,
                                padding: const EdgeInsets.symmetric(
                                  vertical: 12,
                                ),
                                shape: RoundedRectangleBorder(
                                  borderRadius: BorderRadius.circular(999),
                                ),
                              ),
                              child: const Text(
                                'サイトへ',
                                style: TextStyle(
                                  fontSize: 13,
                                  fontWeight: FontWeight.bold,
                                ),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      );
    },
  );

  if (shouldOpen == true) {
    if (!context.mounted) return;
    await _openUrl(context, news.url);
  }
}

class _NewsImageFallback extends StatelessWidget {
  final String category;

  const _NewsImageFallback({required this.category});

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: const Color(0xFFEFF6FF),
        borderRadius: BorderRadius.circular(10),
      ),
      child: const Center(
        child: Icon(Icons.article_outlined, size: 28, color: Color(0xFF2563EB)),
      ),
    );
  }
}

class _NewsDialogImageFallback extends StatelessWidget {
  final String category;

  const _NewsDialogImageFallback({required this.category});

  @override
  Widget build(BuildContext context) {
    return Container(
      height: 150,
      width: double.infinity,
      color: const Color(0xFFEFF6FF),
      child: const Center(
        child: Icon(Icons.article_outlined, size: 42, color: Color(0xFF2563EB)),
      ),
    );
  }
}

BoxDecoration _compactCardDecoration() {
  return BoxDecoration(
    color: Colors.white,
    borderRadius: BorderRadius.circular(14),
    border: Border.all(color: Colors.grey.shade200),
    boxShadow: [
      BoxShadow(
        color: Colors.black.withOpacity(0.03),
        blurRadius: 8,
        offset: const Offset(0, 3),
      ),
    ],
  );
}

class _CategoryBadge extends StatelessWidget {
  final String text;

  const _CategoryBadge({required this.text});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
      decoration: BoxDecoration(
        color: const Color(0xFFEFF6FF),
        borderRadius: BorderRadius.circular(99),
      ),
      child: Text(
        text,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: const TextStyle(
          fontSize: 10,
          height: 1.2,
          fontWeight: FontWeight.bold,
          color: Color(0xFF2563EB),
        ),
      ),
    );
  }
}

class _LoadingBox extends StatelessWidget {
  const _LoadingBox();

  @override
  Widget build(BuildContext context) {
    return const Padding(
      padding: EdgeInsets.symmetric(vertical: 40),
      child: Center(child: CircularProgressIndicator()),
    );
  }
}

class _ErrorBox extends StatelessWidget {
  final String message;

  const _ErrorBox({required this.message});

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: Colors.red.shade50,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: Colors.red.shade100),
      ),
      child: Text(
        message,
        textAlign: TextAlign.center,
        style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600),
      ),
    );
  }
}

class _EmptyNewsBox extends StatelessWidget {
  const _EmptyNewsBox();

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: Colors.grey.shade100,
        borderRadius: BorderRadius.circular(16),
      ),
      child: const Center(
        child: Text(
          '該当するニュースがありません',
          style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600),
        ),
      ),
    );
  }
}

String _formatTimestamp(dynamic timestamp) {
  if (timestamp == null) return '';

  try {
    if (timestamp is Timestamp) {
      final date = timestamp.toDate();
      return '${date.year}/${date.month.toString().padLeft(2, '0')}/${date.day.toString().padLeft(2, '0')}';
    }

    if (timestamp is String) {
      final date = DateTime.tryParse(timestamp);
      if (date == null) return '';
      return '${date.year}/${date.month.toString().padLeft(2, '0')}/${date.day.toString().padLeft(2, '0')}';
    }

    return '';
  } catch (_) {
    return '';
  }
}

Future<void> _openUrl(BuildContext context, String url) async {
  if (url.trim().isEmpty) return;

  final uri = Uri.tryParse(url);

  if (uri == null || !uri.hasScheme) {
    if (!context.mounted) return;
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(const SnackBar(content: Text('URLが正しくありません')));
    return;
  }

  if (!await canLaunchUrl(uri)) {
    if (!context.mounted) return;
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(const SnackBar(content: Text('ページを開けませんでした')));
    return;
  }

  await launchUrl(uri, mode: LaunchMode.externalApplication);
}
