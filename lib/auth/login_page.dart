import 'package:flutter/material.dart';

import 'auth_service.dart';

class LoginPage extends StatefulWidget {
  const LoginPage({super.key});

  @override
  State<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends State<LoginPage> {
  final emailController = TextEditingController();
  final passwordController = TextEditingController();

  bool _loading = false;
  bool _isRegisterMode = false;

  @override
  void dispose() {
    emailController.dispose();
    passwordController.dispose();
    super.dispose();
  }

  Future<void> _googleLogin() async {
    setState(() => _loading = true);

    final result = await AuthService.signInWithGoogle();

    if (!mounted) return;

    setState(() => _loading = false);

    if (result == null) {
      _showMessage('Googleログインに失敗しました');
    }
  }

  Future<void> _emailLogin() async {
    final email = emailController.text.trim();
    final password = passwordController.text.trim();

    if (email.isEmpty || password.isEmpty) {
      _showMessage('メールアドレスとパスワードを入力してください');
      return;
    }

    if (!email.contains('@') || !email.contains('.')) {
      _showMessage('正しいメールアドレスを入力してください');
      return;
    }

    if (_isRegisterMode && password.length < 6) {
      _showMessage('パスワードは6文字以上で入力してください');
      return;
    }

    setState(() => _loading = true);

    final result = _isRegisterMode
        ? await AuthService.registerWithEmail(
      email: email,
      password: password,
    )
        : await AuthService.signInWithEmail(
      email: email,
      password: password,
    );

    if (!mounted) return;

    setState(() => _loading = false);

    if (result == null) {
      _showMessage(
        _isRegisterMode
            ? '確認メールを送信しました。メール認証後にログインしてください'
            : 'メール認証が完了していないか、ログインに失敗しました',
      );
    }
  }

  Future<void> _resetPassword() async {
    final email = emailController.text.trim();

    if (email.isEmpty) {
      _showMessage('メールアドレスを入力してください');
      return;
    }

    if (!email.contains('@') || !email.contains('.')) {
      _showMessage('正しいメールアドレスを入力してください');
      return;
    }

    await AuthService.resetPassword(email);

    if (!mounted) return;

    _showMessage('パスワード再設定メールを送信しました');
  }

  void _showMessage(String message) {
    if (!mounted) return;

    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(message),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Colors.white,
      body: SafeArea(
        child: _loading
            ? const Center(child: CircularProgressIndicator())
            : SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: Column(
            children: [
              const SizedBox(height: 72),

              const Text(
                'My就活',
                style: TextStyle(
                  fontSize: 34,
                  fontWeight: FontWeight.bold,
                ),
              ),

              const SizedBox(height: 8),

              const Text(
                '就活情報を安全に同期します',
                style: TextStyle(
                  fontSize: 14,
                  color: Colors.black54,
                ),
              ),

              const SizedBox(height: 40),

              TextField(
                controller: emailController,
                keyboardType: TextInputType.emailAddress,
                autocorrect: false,
                enableSuggestions: false,
                decoration: const InputDecoration(
                  labelText: 'メールアドレス',
                  border: OutlineInputBorder(),
                ),
              ),

              const SizedBox(height: 14),

              TextField(
                controller: passwordController,
                obscureText: true,
                autocorrect: false,
                enableSuggestions: false,
                decoration: const InputDecoration(
                  labelText: 'パスワード',
                  border: OutlineInputBorder(),
                  helperText: '新規登録時は6文字以上',
                ),
              ),

              const SizedBox(height: 16),

              SizedBox(
                width: double.infinity,
                height: 52,
                child: ElevatedButton(
                  onPressed: _emailLogin,
                  child: Text(
                    _isRegisterMode ? 'メールで新規登録' : 'メールでログイン',
                  ),
                ),
              ),

              const SizedBox(height: 8),

              TextButton(
                onPressed: () {
                  setState(() {
                    _isRegisterMode = !_isRegisterMode;
                  });
                },
                child: Text(
                  _isRegisterMode
                      ? 'すでにアカウントをお持ちの方はこちら'
                      : '新規登録はこちら',
                ),
              ),

              TextButton(
                onPressed: _resetPassword,
                child: const Text('パスワードを忘れた方'),
              ),

              const SizedBox(height: 24),

              const Divider(),

              const SizedBox(height: 24),

              SizedBox(
                width: double.infinity,
                height: 52,
                child: OutlinedButton(
                  onPressed: _googleLogin,
                  child: const Text('Googleでログイン'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
