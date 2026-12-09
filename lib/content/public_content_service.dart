import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_core/firebase_core.dart';

/// Read-only access to published content, isolated from the old sync cache.
class PublicContentService {
  PublicContentService._();

  // Keep this name stable: Firestore persistence is scoped to the Firebase app.
  // Opening the old default instance could replay pending personal-data writes.
  static const _appName = 'public-content-v1';
  static Future<FirebaseFirestore>? _initialization;

  static Future<FirebaseFirestore> _database() {
    return _initialization ??= _createDatabase().catchError((
      Object error,
      StackTrace stackTrace,
    ) {
      _initialization = null;
      Error.throwWithStackTrace(error, stackTrace);
    });
  }

  static Future<FirebaseFirestore> _createDatabase() async {
    final existing = Firebase.apps.where((app) => app.name == _appName);
    final app =
        existing.isNotEmpty
            ? existing.first
            : await Firebase.initializeApp(
              name: _appName,
              options: Firebase.app().options,
            );
    return FirebaseFirestore.instanceFor(app: app);
  }

  static Future<QuerySnapshot<Map<String, dynamic>>> fetchNews() async {
    final database = await _database();
    return database
        .collection('news')
        .orderBy('publishedAt', descending: true)
        .limit(200)
        .get();
  }

  static Future<QuerySnapshot<Map<String, dynamic>>>
  fetchAgentServices() async {
    final database = await _database();
    return database
        .collection('agent_services')
        .where('isActive', isEqualTo: true)
        .orderBy('sortOrder')
        .get();
  }
}
