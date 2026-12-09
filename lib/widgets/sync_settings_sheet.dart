import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter/material.dart';

import '../auth/auth_service.dart';
import '../sync/firestore_service.dart';
import '../sync/migration_service.dart';

Future<void> showSyncSettingsSheet(BuildContext context) async {
  await showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    backgroundColor: Colors.white,
    builder: (_) => const SyncSettingsSheet(),
  );
}

class SyncSettingsSheet extends StatefulWidget {
  const SyncSettingsSheet({super.key});

  @override
  State<SyncSettingsSheet> createState() => _SyncSettingsSheetState();
}

class _SyncSettingsSheetState extends State<SyncSettingsSheet> {
  bool _loading = false;

  User? get _user => FirebaseAuth.instance.currentUser;

  bool get _isGoogleLinked {
    final user = _user;
    if (user == null) return false;
    return user.providerData.any((p) => p.providerId == 'google.com');
  }

  String get _statusText {
    if (_user == null) return '未連携';
    if (_isGoogleLinked) return 'Googleアカウントで連携中';
    return '連携中';
  }

  void _message(String text) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).hideCurrentSnackBar();
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(text)),
    );
  }

  Future<bool> _confirmOverwriteCloud() async {
    final result = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('クラウドに保存しますか？'),
        content: const Text(
          'この端末のデータをクラウドに保存します。\n'
              '※データを復元したい場合は、データ復元からログインしてください。',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('キャンセル'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('保存する'),
          ),
        ],
      ),
    );

    return result == true;
  }

  Future<bool> _confirmOverwriteDevice() async {
    final result = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('この端末に復元しますか？'),
        content: const Text(
          'クラウドに保存されているデータをこの端末に読み込みます。\n'
              'この端末内のデータは、クラウドのデータで上書きされます。',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('キャンセル'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('復元する'),
          ),
        ],
      ),
    );

    return result == true;
  }

  Future<void> _runWithLoading(Future<void> Function() action) async {
    if (_loading) return;
    setState(() => _loading = true);

    try {
      await action();
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _googleSync() async {
    final ok = await _confirmOverwriteCloud();
    if (!ok) return;

    await _runWithLoading(() async {
      final result = await AuthService.signInWithGoogle();

      if (!result.success) {
        _message(result.errorMessage ?? 'Google連携に失敗しました');
        return;
      }

      await MigrationService.forceSyncHiveToFirestore();

      _message('Googleアカウントにデータを保存しました');

      if (mounted) setState(() {});
    });
  }

  Future<void> _uploadToCloud() async {
    final ok = await _confirmOverwriteCloud();
    if (!ok) return;

    await _runWithLoading(() async {
      if (_user == null) {
        final result = await AuthService.signInWithGoogle();

        if (!result.success) {
          _message(result.errorMessage ?? 'Googleログインに失敗しました');
          return;
        }
      }

      await MigrationService.forceSyncHiveToFirestore();

      _message('端末データをクラウドに保存しました');

      if (mounted) setState(() {});
    });
  }

  Future<void> _restoreFromCloud() async {
    final ok = await _confirmOverwriteDevice();
    if (!ok) return;

    await _runWithLoading(() async {
      final result = await AuthService.signInWithGoogle();

      if (!result.success) {
        _message(result.errorMessage ?? 'Googleログインに失敗しました');
        return;
      }

      await FirestoreService.restoreFirestoreToHive();

      _message('クラウドデータをこの端末に復元しました');

      if (mounted) setState(() {});
    });
  }

  Future<void> _logout() async {
    await _runWithLoading(() async {
      await AuthService.signOut();

      _message('連携を解除しました。端末内データは削除されません');

      if (mounted) setState(() {});
    });
  }

  @override
  Widget build(BuildContext context) {
    final linked = _user != null;

    return SafeArea(
      child: Padding(
        padding: EdgeInsets.only(
          left: 20,
          right: 20,
          top: 12,
          bottom: 20 + MediaQuery.of(context).viewInsets.bottom,
        ),
        child: SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Center(
                child: Text(
                  'アカウント連携',
                  style: Theme.of(context).textTheme.titleLarge?.copyWith(
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),

              const SizedBox(height: 28),

              _sectionTitle('現在の状態'),

              const SizedBox(height: 10),

              _StatusCard(
                text: _statusText,
                linked: linked,
              ),

              const SizedBox(height: 28),

              _sectionTitle('Google連携'),

              const SizedBox(height: 8),

              _ActionRow(
                title: _isGoogleLinked ? 'Googleアカウントで連携済み' : 'Googleアカウントで連携',
                subtitle: _isGoogleLinked
                    ? 'このアカウントにデータを保存できます'
                    : 'Googleアカウントを使ってデータを保存します',
                icon: Icons.account_circle_outlined,
                onTap: _loading ? null : _googleSync,
              ),

              const SizedBox(height: 26),

              _sectionTitle('データ同期'),

              const SizedBox(height: 8),

              _ActionRow(
                title: '端末データをクラウドへ保存',
                subtitle: 'この端末のデータをクラウドに上書き保存します',
                icon: Icons.cloud_upload_outlined,
                onTap: _loading ? null : _uploadToCloud,
              ),

              const Divider(height: 1),

              _ActionRow(
                title: 'データ復元',
                subtitle: 'クラウド上のデータを読み込みます',
                icon: Icons.cloud_download_outlined,
                onTap: _loading ? null : _restoreFromCloud,
              ),

              if (linked) ...[
                const SizedBox(height: 26),
                _sectionTitle('その他'),
                const SizedBox(height: 8),
                _ActionRow(
                  title: '連携を解除',
                  subtitle: '端末内のデータは削除されません',
                  icon: Icons.logout,
                  danger: true,
                  onTap: _loading ? null : _logout,
                ),
              ],

              if (_loading) ...[
                const SizedBox(height: 20),
                const LinearProgressIndicator(),
              ],

              const SizedBox(height: 24),

              const Center(

              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _sectionTitle(String text) {
    return Text(
      text,
      style: const TextStyle(
        fontSize: 14,
        fontWeight: FontWeight.w700,
        color: Colors.black54,
      ),
    );
  }
}

class _StatusCard extends StatelessWidget {
  final String text;
  final bool linked;

  const _StatusCard({
    required this.text,
    required this.linked,
  });

  @override
  Widget build(BuildContext context) {
    final color = linked ? const Color(0xFF007C89) : Colors.black54;

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 18),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: Colors.black12),
      ),
      child: Row(
        children: [
          Icon(
            linked ? Icons.cloud_done_outlined : Icons.cloud_off_outlined,
            color: color,
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Text(
              text,
              style: TextStyle(
                fontSize: 18,
                fontWeight: FontWeight.w800,
                color: linked ? color : Colors.black87,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _ActionRow extends StatelessWidget {
  final String title;
  final String subtitle;
  final IconData icon;
  final bool danger;
  final VoidCallback? onTap;

  const _ActionRow({
    required this.title,
    required this.subtitle,
    required this.icon,
    this.danger = false,
    required this.onTap,
  });

  @override
  Widget build(BuildContext context) {
    final color = danger ? Colors.redAccent : const Color(0xFF007C89);

    return ListTile(
      contentPadding: const EdgeInsets.symmetric(horizontal: 2, vertical: 6),
      leading: Icon(icon, color: color),
      title: Text(
        title,
        style: TextStyle(
          fontSize: 15,
          fontWeight: FontWeight.w700,
          color: danger ? Colors.redAccent : Colors.black87,
        ),
      ),
      subtitle: Text(
        subtitle,
        style: const TextStyle(fontSize: 12),
      ),
      trailing: const Icon(Icons.chevron_right, color: Colors.black38),
      onTap: onTap,
    );
  }
}