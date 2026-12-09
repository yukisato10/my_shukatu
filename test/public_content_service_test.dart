import 'package:cloud_firestore_platform_interface/cloud_firestore_platform_interface.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_core_platform_interface/test.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:my_shukatu/content/public_content_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test(
    'public reads never open the legacy sync instance or clear its data',
    () async {
      final core = _RecordingCore();
      TestFirebaseCoreHostApi.setUp(core);
      await Firebase.initializeApp();
      final reads = <({String app, String collection})>[];
      FirebaseFirestorePlatform.instance = _ReadOnlyFirestore(reads: reads);

      // A transient initialization failure must allow refreshing the news later.
      await expectLater(
        PublicContentService.fetchNews(),
        throwsA(isA<PlatformException>()),
      );
      final results = await Future.wait([
        PublicContentService.fetchNews(),
        PublicContentService.fetchAgentServices(),
      ]);
      expect(results.every((snapshot) => snapshot.docs.isEmpty), isTrue);
      expect(
        reads,
        containsAll([
          (app: 'public-content-v1', collection: 'news'),
          (app: 'public-content-v1', collection: 'agent_services'),
        ]),
      );
      expect(reads.every((read) => read.app != '[DEFAULT]'), isTrue);
      // Exactly one failed and one successful initialization, even with concurrent reads.
      expect(core.publicInitializations, 2);
      await PublicContentService.fetchNews();
      expect(core.publicInitializations, 2);
      expect(Firebase.app().name, '[DEFAULT]');
      expect(Firebase.app('public-content-v1').options, Firebase.app().options);
    },
  );
}

class _RecordingCore extends MockFirebaseApp {
  int publicInitializations = 0;

  @override
  Future<CoreInitializeResponse> initializeApp(
    String appName,
    CoreFirebaseOptions initializeAppRequest,
  ) async {
    if (appName == 'public-content-v1') {
      publicInitializations++;
      if (publicInitializations == 1) {
        throw PlatformException(
          code: 'unavailable',
          message: 'Synthetic failure',
        );
      }
    }
    return super.initializeApp(appName, initializeAppRequest);
  }
}

// All unimplemented platform methods fail, including writes, clearing data,
// enabling the legacy network, and any access to non-public collections.
class _ReadOnlyFirestore extends FirebaseFirestorePlatform {
  _ReadOnlyFirestore({super.appInstance, required this.reads});

  final List<({String app, String collection})> reads;

  @override
  FirebaseFirestorePlatform delegateFor({
    required FirebaseApp app,
    required String databaseId,
  }) {
    if (app.name == '[DEFAULT]') {
      throw StateError('The legacy sync instance must stay unopened.');
    }
    return _ReadOnlyFirestore(appInstance: app, reads: reads);
  }

  @override
  CollectionReferencePlatform collection(String collectionPath) {
    if (!{'news', 'agent_services'}.contains(collectionPath)) {
      throw StateError('Unexpected collection: $collectionPath');
    }
    return _ReadOnlyCollection(this, collectionPath);
  }
}

class _ReadOnlyCollection extends CollectionReferencePlatform {
  _ReadOnlyCollection(super.firestore, super.path) {
    parameters.addAll({
      'where': <List<dynamic>>[],
      'orderBy': <List<dynamic>>[],
    });
  }

  @override
  QueryPlatform orderBy(Iterable<List<dynamic>> orders) {
    parameters['orderBy'] = orders.toList();
    return this;
  }

  @override
  QueryPlatform where(List<List<dynamic>> conditions) {
    parameters['where'] = conditions;
    return this;
  }

  @override
  QueryPlatform limit(int limit) {
    parameters['limit'] = limit;
    return this;
  }

  @override
  Future<QuerySnapshotPlatform> get([
    GetOptions options = const GetOptions(),
  ]) async {
    (firestore as _ReadOnlyFirestore).reads.add((
      app: firestore.app.name,
      collection: path,
    ));
    return QuerySnapshotPlatform(
      [],
      [],
      SnapshotMetadataPlatform(false, false),
    );
  }
}
