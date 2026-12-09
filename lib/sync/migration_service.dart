import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_auth/firebase_auth.dart';

import '../db/hive_service.dart';
import 'firestore_service.dart';

class MigrationService {
  MigrationService._();

  static final FirebaseFirestore _db = FirebaseFirestore.instance;

  static Future<void> migrateHiveToFirestoreIfNeeded() async {
    final user = FirebaseAuth.instance.currentUser;
    if (user == null) return;

    await user.reload();
    final refreshedUser = FirebaseAuth.instance.currentUser;
    if (refreshedUser == null) return;

    final isEmailUser = refreshedUser.providerData.any(
          (p) => p.providerId == 'password',
    );

    if (isEmailUser && !refreshedUser.emailVerified) {
      return;
    }

    final userRef = _db.collection('users').doc(refreshedUser.uid);
    final userDoc = await userRef.get();
    final data = userDoc.data();

    final migrationCompleted = data?['migrationCompleted'] == true;
    if (migrationCompleted) return;

    await FirestoreService.createOrUpdateUserProfile();

    final companyBox = HiveService.companyBox();
    for (final company in companyBox.values) {
      await FirestoreService.saveCompany(company);
    }

    await FirestoreService.cleanupOrphanSchedulesAndEs();

    await userRef.set({
      'migrationCompleted': true,
      'migrationCompletedAt': FieldValue.serverTimestamp(),
      'updatedAt': FieldValue.serverTimestamp(),
    }, SetOptions(merge: true));
  }

  static Future<void> forceSyncHiveToFirestore() async {
    final user = FirebaseAuth.instance.currentUser;
    if (user == null) return;

    await FirestoreService.createOrUpdateUserProfile();

    final companyBox = HiveService.companyBox();
    for (final company in companyBox.values) {
      await FirestoreService.saveCompany(company);
    }

    await FirestoreService.cleanupOrphanSchedulesAndEs();

    await _db.collection('users').doc(user.uid).set({
      'migrationCompleted': true,
      'migrationCompletedAt': FieldValue.serverTimestamp(),
      'updatedAt': FieldValue.serverTimestamp(),
    }, SetOptions(merge: true));
  }

  static Future<void> resetMigrationFlag() async {
    final user = FirebaseAuth.instance.currentUser;
    if (user == null) return;

    await _db.collection('users').doc(user.uid).set({
      'migrationCompleted': false,
      'updatedAt': FieldValue.serverTimestamp(),
    }, SetOptions(merge: true));
  }
}
