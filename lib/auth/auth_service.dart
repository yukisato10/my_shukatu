import 'package:firebase_auth/firebase_auth.dart';
import 'package:google_sign_in/google_sign_in.dart';

class AuthResult {
  final UserCredential? credential;
  final String? errorMessage;

  const AuthResult({
    this.credential,
    this.errorMessage,
  });

  bool get success => credential != null && errorMessage == null;
}

class AuthService {
  AuthService._();

  static final FirebaseAuth _auth = FirebaseAuth.instance;

  static User? get currentUser => _auth.currentUser;
  static bool get isSignedIn => _auth.currentUser != null;

  static bool get isEmailUser {
    final user = _auth.currentUser;
    if (user == null) return false;
    return user.providerData.any((p) => p.providerId == 'password');
  }

  static Stream<User?> get authStateChanges => _auth.authStateChanges();

  static String _authErrorMessage(FirebaseAuthException e) {
    switch (e.code) {
      case 'invalid-email':
        return 'メールアドレスの形式が正しくありません';
      case 'email-already-in-use':
        return 'このメールアドレスはすでに登録されています。ログインしてください';
      case 'invalid-credential':
        return 'メールアドレスまたはパスワードが正しくありません';
      case 'wrong-password':
        return 'パスワードが正しくありません';
      case 'user-not-found':
        return 'このメールアドレスのアカウントは存在しません';
      case 'weak-password':
        return 'パスワードは6文字以上で入力してください';
      case 'network-request-failed':
        return '通信に失敗しました。ネットワーク環境を確認してください';
      case 'too-many-requests':
        return '試行回数が多すぎます。時間をおいて再度お試しください';
      default:
        return '認証に失敗しました。時間をおいて再度お試しください';
    }
  }

  static Future<AuthResult> signInWithGoogle() async {
    try {
      final googleUser = await GoogleSignIn().signIn();
      if (googleUser == null) {
        return const AuthResult(errorMessage: 'Googleログインがキャンセルされました');
      }

      final googleAuth = await googleUser.authentication;
      final credential = GoogleAuthProvider.credential(
        accessToken: googleAuth.accessToken,
        idToken: googleAuth.idToken,
      );

      final result = await _auth.signInWithCredential(credential);
      return AuthResult(credential: result);
    } on FirebaseAuthException catch (e) {
      return AuthResult(errorMessage: _authErrorMessage(e));
    } catch (e) {
      return const AuthResult(errorMessage: 'Googleログインに失敗しました');
    }
  }

  static Future<AuthResult> registerWithEmail({
    required String email,
    required String password,
  }) async {
    try {
      final normalizedEmail = email.trim();

      final credential = await _auth.createUserWithEmailAndPassword(
        email: normalizedEmail,
        password: password,
      );

      await credential.user?.sendEmailVerification();
      await _auth.signOut();

      return AuthResult(credential: credential);
    } on FirebaseAuthException catch (e) {
      return AuthResult(errorMessage: _authErrorMessage(e));
    } catch (e) {
      return const AuthResult(errorMessage: 'アカウント作成に失敗しました');
    }
  }

  static Future<AuthResult> signInWithEmail({
    required String email,
    required String password,
  }) async {
    try {
      final normalizedEmail = email.trim();

      final credential = await _auth.signInWithEmailAndPassword(
        email: normalizedEmail,
        password: password,
      );

      final user = credential.user;
      if (user == null) {
        return const AuthResult(errorMessage: 'ユーザー情報を取得できませんでした');
      }

      await user.reload();
      final refreshedUser = _auth.currentUser;
      if (refreshedUser == null) {
        return const AuthResult(errorMessage: 'ユーザー情報を更新できませんでした');
      }

      if (!refreshedUser.emailVerified) {
        await refreshedUser.sendEmailVerification();
        await _auth.signOut();
        return const AuthResult(
          errorMessage: 'メール認証が完了していません。確認メールを再送しました',
        );
      }

      return AuthResult(credential: credential);
    } on FirebaseAuthException catch (e) {
      return AuthResult(errorMessage: _authErrorMessage(e));
    } catch (e) {
      return const AuthResult(errorMessage: 'ログインに失敗しました');
    }
  }

  static Future<String?> resendEmailVerification() async {
    try {
      final user = _auth.currentUser;
      if (user == null) return 'ログイン状態を確認できませんでした';

      await user.reload();
      final refreshedUser = _auth.currentUser;

      if (refreshedUser == null) return 'ユーザー情報を取得できませんでした';
      if (refreshedUser.emailVerified) return 'すでにメール認証は完了しています';

      await refreshedUser.sendEmailVerification();
      return null;
    } on FirebaseAuthException catch (e) {
      return _authErrorMessage(e);
    } catch (e) {
      return '確認メールの再送に失敗しました';
    }
  }

  static Future<String?> resetPassword(String email) async {
    try {
      final normalizedEmail = email.trim();

      if (normalizedEmail.isEmpty) {
        return 'メールアドレスを入力してください';
      }

      await _auth.sendPasswordResetEmail(email: normalizedEmail);
      return null;
    } on FirebaseAuthException catch (e) {
      return _authErrorMessage(e);
    } catch (e) {
      return 'パスワード再設定メールの送信に失敗しました';
    }
  }

  static Future<void> signOut() async {
    try {
      await GoogleSignIn().signOut();
    } catch (_) {}
    await _auth.signOut();
  }
}
