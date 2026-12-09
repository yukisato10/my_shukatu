import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_auth/firebase_auth.dart';
import '../db/hive_service.dart';
import '../models/company.dart';

class FirestoreService {
  FirestoreService._();

  static FirebaseFirestore get _db => FirebaseFirestore.instance;
  static String? get _uid => FirebaseAuth.instance.currentUser?.uid;

  static DocumentReference<Map<String, dynamic>>? get _userRef {
    final uid = _uid;
    if (uid == null) return null;
    return _db.collection('users').doc(uid);
  }

  static CollectionReference<Map<String, dynamic>>? _userCollection(
      String collectionName,
      ) {
    final ref = _userRef;
    if (ref == null) return null;
    return ref.collection(collectionName);
  }

  static String? _companyIdOf(Company company) {
    final key = company.key;
    if (key == null) return null;
    return key.toString();
  }

  static Future<void> createOrUpdateUserProfile() async {
    final user = FirebaseAuth.instance.currentUser;
    if (user == null) return;

    final ref = _db.collection('users').doc(user.uid);
    final doc = await ref.get();

    final data = <String, dynamic>{
      'uid': user.uid,
      'email': user.email ?? '',
      'displayName': user.displayName ?? '',
      'photoURL': user.photoURL ?? '',
      'emailVerified': user.emailVerified,
      'updatedAt': FieldValue.serverTimestamp(),
    };

    if (!doc.exists) {
      data['createdAt'] = FieldValue.serverTimestamp();
    }

    await ref.set(data, SetOptions(merge: true));
  }

  static Map<String, dynamic> _companyMap(Company company, String companyId) {
    return {
      'id': companyId,
      'uid': _uid,
      'name': company.name,
      'mypageUrl': company.mypageUrl ?? '',
      'mypageId': company.mypageid ?? '',
      'mypagePassword': company.mypagePassword ?? '',
      'industry': company.industry ?? '',
      'desireLevel': company.desireLevel?.name ?? '',
      'selectionTrack': company.track.name,
      'selectionPhase': company.phase.name,
      'memo': company.note ?? '',
      'createdAt': Timestamp.fromDate(company.createdAt),
      'updatedAt': Timestamp.fromDate(company.updatedAt),
    };
  }

  static Map<String, dynamic> _scheduleMap({
    required String scheduleId,
    required String companyId,
    required String companyName,
    required ScheduleItem schedule,
    required DateTime now,
  }) {
    return {
      'id': scheduleId,
      'companyId': companyId,
      'companyName': companyName,
      'type': schedule.type.name,
      'dateTime': Timestamp.fromDate(schedule.dateTime),
      'note': schedule.note ?? '',
      'createdAt': Timestamp.fromDate(now),
      'updatedAt': Timestamp.fromDate(now),
    };
  }

  static Map<String, dynamic> _esMap({
    required String esId,
    required String companyId,
    required String companyName,
    required String category,
    required int index,
    required EsQa es,
    required DateTime now,
  }) {
    return {
      'id': esId,
      'companyId': companyId,
      'companyName': companyName,
      'category': category,
      'index': index,
      'question': es.question,
      'answer': es.answer,
      'createdAt': Timestamp.fromDate(now),
      'updatedAt': Timestamp.fromDate(now),
    };
  }

  static Future<void> _deleteQueryDocs(Query<Map<String, dynamic>> query) async {
    final snapshot = await query.get();
    if (snapshot.docs.isEmpty) return;

    var batch = _db.batch();
    var count = 0;

    for (final doc in snapshot.docs) {
      batch.delete(doc.reference);
      count++;

      if (count >= 450) {
        await batch.commit();
        batch = _db.batch();
        count = 0;
      }
    }

    if (count > 0) {
      await batch.commit();
    }
  }

  static Future<void> _deleteDocsByCompanyId({
    required String collectionName,
    required String companyId,
  }) async {
    final collection = _userCollection(collectionName);
    if (collection == null) return;

    await _deleteQueryDocs(
      collection.where('companyId', isEqualTo: companyId),
    );
  }

  static Future<void> _deleteCompanyRelatedDocs(String companyId) async {
    await _deleteDocsByCompanyId(
      collectionName: 'schedules',
      companyId: companyId,
    );
    await _deleteDocsByCompanyId(
      collectionName: 'es',
      companyId: companyId,
    );
  }

  static Future<void> saveCompany(Company company) async {
    final uid = _uid;
    final companyId = _companyIdOf(company);
    if (uid == null || companyId == null) return;

    await createOrUpdateUserProfile();

    final now = DateTime.now();
    final userRef = _db.collection('users').doc(uid);
    final companyRef = userRef.collection('companies').doc(companyId);

    await _deleteCompanyRelatedDocs(companyId);

    var batch = _db.batch();
    var count = 0;

    Future<void> commitIfNeeded() async {
      if (count >= 450) {
        await batch.commit();
        batch = _db.batch();
        count = 0;
      }
    }

    void setDoc(
        DocumentReference<Map<String, dynamic>> ref,
        Map<String, dynamic> data,
        ) {
      batch.set(ref, data, SetOptions(merge: true));
      count++;
    }

    setDoc(companyRef, _companyMap(company, companyId));
    await commitIfNeeded();

    for (var i = 0; i < company.schedules.length; i++) {
      final schedule = company.schedules[i];
      final scheduleId = '${companyId}_schedule_$i';
      final scheduleRef = userRef.collection('schedules').doc(scheduleId);

      setDoc(
        scheduleRef,
        _scheduleMap(
          scheduleId: scheduleId,
          companyId: companyId,
          companyName: company.name,
          schedule: schedule,
          now: now,
        ),
      );
      await commitIfNeeded();
    }

    Future<void> addEsCategory(String category, List<EsQa> items) async {
      for (var i = 0; i < items.length; i++) {
        final es = items[i];
        final esId = '${companyId}_${category}_es_$i';
        final esRef = userRef.collection('es').doc(esId);

        setDoc(
          esRef,
          _esMap(
            esId: esId,
            companyId: companyId,
            companyName: company.name,
            category: category,
            index: i,
            es: es,
            now: now,
          ),
        );
        await commitIfNeeded();
      }
    }

    await addEsCategory('summer', company.esQasSummer);
    await addEsCategory('winter', company.esQasWinter);
    await addEsCategory('early', company.esQasEarly);
    await addEsCategory('main', company.esQasMain);

    if (count > 0) {
      await batch.commit();
    }
  }

  static Future<void> deleteCompany(Company company) async {
    await deleteCompanyCascade(company);
  }

  static Future<void> deleteCompanyCascade(Company company) async {
    final uid = _uid;
    final companyId = _companyIdOf(company);
    if (uid == null || companyId == null) return;

    final userRef = _db.collection('users').doc(uid);
    await _deleteCompanyRelatedDocs(companyId);
    await userRef.collection('companies').doc(companyId).delete();
  }

  static Future<void> deleteSchedulesByCompanyId(String companyId) async {
    await _deleteDocsByCompanyId(
      collectionName: 'schedules',
      companyId: companyId,
    );
  }

  static Future<void> deleteEsByCompanyId(String companyId) async {
    await _deleteDocsByCompanyId(
      collectionName: 'es',
      companyId: companyId,
    );
  }

  static Future<void> cleanupOrphanSchedulesAndEs() async {
    final userRef = _userRef;
    if (userRef == null) return;

    final companiesSnapshot = await userRef.collection('companies').get();
    final activeCompanyIds = companiesSnapshot.docs.map((e) => e.id).toSet();

    final schedules = await userRef.collection('schedules').get();
    final es = await userRef.collection('es').get();

    var batch = _db.batch();
    var count = 0;

    Future<void> deleteIfOrphan(
        QueryDocumentSnapshot<Map<String, dynamic>> doc,
        ) async {
      final companyId = doc.data()['companyId']?.toString();
      if (companyId == null || !activeCompanyIds.contains(companyId)) {
        batch.delete(doc.reference);
        count++;
        if (count >= 450) {
          await batch.commit();
          batch = _db.batch();
          count = 0;
        }
      }
    }

    for (final doc in schedules.docs) {
      await deleteIfOrphan(doc);
    }
    for (final doc in es.docs) {
      await deleteIfOrphan(doc);
    }

    if (count > 0) {
      await batch.commit();
    }
  }

  static DateTime _dateFrom(dynamic value) {
    if (value is Timestamp) return value.toDate();
    if (value is DateTime) return value;
    return DateTime.now();
  }

  static T _enumFromName<T extends Enum>(
      List<T> values,
      String? name,
      T fallback,
      ) {
    if (name == null || name.isEmpty) return fallback;

    for (final value in values) {
      if (value.name == name) return value;
    }

    return fallback;
  }

  static Future<void> restoreFirestoreToHive() async {
    final userRef = _userRef;
    if (userRef == null) return;

    final companiesSnapshot = await userRef.collection('companies').get();
    final schedulesSnapshot = await userRef.collection('schedules').get();
    final esSnapshot = await userRef.collection('es').get();

    final schedulesByCompanyId = <String, List<ScheduleItem>>{};
    final esByCompanyId = <String, Map<String, List<EsQa>>>{};

    for (final doc in schedulesSnapshot.docs) {
      final data = doc.data();
      final companyId = data['companyId']?.toString();
      if (companyId == null || companyId.isEmpty) continue;

      final item = ScheduleItem(
        type: _enumFromName(
          ScheduleType.values,
          data['type']?.toString(),
          ScheduleType.other,
        ),
        dateTime: _dateFrom(data['dateTime']),
        note: data['note']?.toString(),
      );

      schedulesByCompanyId.putIfAbsent(companyId, () => []);
      schedulesByCompanyId[companyId]!.add(item);
    }

    for (final doc in esSnapshot.docs) {
      final data = doc.data();
      final companyId = data['companyId']?.toString();
      final category = data['category']?.toString();

      if (companyId == null ||
          companyId.isEmpty ||
          category == null ||
          category.isEmpty) {
        continue;
      }

      final item = EsQa(
        question: data['question']?.toString() ?? '',
        answer: data['answer']?.toString() ?? '',
      );

      esByCompanyId.putIfAbsent(companyId, () => {});
      esByCompanyId[companyId]!.putIfAbsent(category, () => []);
      esByCompanyId[companyId]![category]!.add(item);
    }

    final box = HiveService.companyBox();
    await box.clear();

    for (final doc in companiesSnapshot.docs) {
      final data = doc.data();
      final companyId = doc.id;

      final desireLevelName = data['desireLevel']?.toString();
      final desireLevel = desireLevelName == null || desireLevelName.isEmpty
          ? null
          : _enumFromName(
        DesireLevel.values,
        desireLevelName,
        DesireLevel.mid,
      );

      final company = Company(
        name: data['name']?.toString() ?? '',
        mypageUrl: data['mypageUrl']?.toString(),
        mypageid: data['mypageId']?.toString(),
        mypagePassword: data['mypagePassword']?.toString(),
        industry: data['industry']?.toString(),
        createdAt: _dateFrom(data['createdAt']),
        updatedAt: _dateFrom(data['updatedAt']),
        track: _enumFromName(
          SelectionTrack.values,
          data['selectionTrack']?.toString(),
          SelectionTrack.main,
        ),
        phase: _enumFromName(
          SelectionPhase.values,
          data['selectionPhase']?.toString(),
          SelectionPhase.notApplied,
        ),
        note: data['memo']?.toString(),
        desireLevel: desireLevel,
        schedules: schedulesByCompanyId[companyId] ?? <ScheduleItem>[],
        esQasSummer: esByCompanyId[companyId]?['summer'] ?? <EsQa>[],
        esQasWinter: esByCompanyId[companyId]?['winter'] ?? <EsQa>[],
        esQasEarly: esByCompanyId[companyId]?['early'] ?? <EsQa>[],
        esQasMain: esByCompanyId[companyId]?['main'] ?? <EsQa>[],
      );

      await box.add(company);
    }
  }

  static Future<void> deleteCurrentUserFirestoreData() async {
    final userRef = _userRef;
    if (userRef == null) return;

    for (final name in ['companies', 'schedules', 'es']) {
      final snapshot = await userRef.collection(name).get();
      var batch = _db.batch();
      var count = 0;

      for (final doc in snapshot.docs) {
        batch.delete(doc.reference);
        count++;
        if (count >= 450) {
          await batch.commit();
          batch = _db.batch();
          count = 0;
        }
      }

      if (count > 0) {
        await batch.commit();
      }
    }

    await userRef.delete();
  }
}
