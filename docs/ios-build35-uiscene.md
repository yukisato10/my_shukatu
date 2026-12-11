# ビルド34の起動クラッシュとビルド35のUIScene対応

2026-12-11（JST）。基点`ac6dcce`、作業ブランチ`feat/news-only-compact`。
版は`1.0.9+35`。配布・App Store Connect操作・Codemagic設定変更は実施していない。

## 根本原因

利用者提供のクラッシュ情報と添付ログを照合した。
1.0.9（34）、iOS 27.2.1、起動後約0.59秒、メインスレッドでEXC_BREAKPOINT/SIGTRAP。
停止箇所は`___UIApplicationEvaluateRuntimeIssueForNoSceneLifecycleAdoption_block_invoke`。
UIKitがUISceneライフサイクル未採用のアプリを停止したもので、Flutter公式の
[同一停止箇所の報告](https://github.com/flutter/flutter/issues/187758)と一致する。
添付ログの端末識別子・cohort等はリポジトリや報告書へ転記していない。

コード上にも以下の不備があった。

1. RunnerのInfo.plistに`UIApplicationSceneManifest`が存在しない。
2. AppDelegateが`FlutterImplicitEngineDelegate`に対応していない。
3. プラグインとAdMobのfactoryを従来の`didFinishLaunchingWithOptions`で登録している。
4. 空の`SceneDelegate: FlutterSceneDelegate`ファイルは存在するが、
   Xcodeターゲットにもmanifestにも接続されていない。ファイルの存在だけではUIScene対応にならない。

Flutter公式は、Xcode 27/iOS 27 SDKでビルドするアプリのUIScene対応を必須としている。
独自AppDelegateがある場合、Flutter 3.41以降でも手動移行が必要。
この特定のクラッシュの原因は、広告単価・カードの高さ・Hiveの保存形式ではなく、
ネイティブ起動ライフサイクルの未移行である。

## ビルド33と34、環境の確認範囲

| 項目 | 確認結果 |
| --- | --- |
| ビルド33の参照 | `d85e4b6`、1.0.9+33 |
| ビルド34の参照 | `ac6dcce`、1.0.9+34 |
| 上記の最終コード差分 | pubspecの33→34だけ。Dart・iOS・SDK設定に差分なし |
| 途中の自動採番追加 | 利用者指定で取り消し済み。34の最終ツリーに自動採番スクリプトなし |
| ローカルFlutter | `flutter --version`で3.41.4 stableを確認 |
| ローカルDart | 3.11.1 |
| WindowsのXcode/iOS SDK | 未導入。iOSネイティブビルドは実行不可 |
| CodemagicのXcode | 共有されたアップロードログに`/Applications/Xcode-27.2.app/`の記載あり。各アーカイブのコンパイラ情報は未取得 |
| ビルド34のApp Store tools | 添付ログで`DTAppStoreToolsBuild: 27C47`を確認。これだけでFlutterやコンパイラの版は特定しない |
| 両CIビルドのFlutter/iOS SDKの厳密な差 | CodemagicのSDK導入・ビルドログ未取得のため未確認 |
| 実機OS | 利用者報告：iOS 27.2.1（24B156） |

33が実機で正常起動したという確認は得ていない。
コード差分から「34で起動コードが壊れた」「33と34でSDKが変わった」とは推測しない。
実際のビルド環境はCodemagicのFlutter version、`xcodebuild -version`、SDKログで照合する必要がある。
Podfile.lockもリポジトリにないため、両ビルドで実際に解決されたPod版の同一性は未確認。

## 最小限の修正

| ファイル | 変更 |
| --- | --- |
| `ios/Runner/Info.plist` | 公式の単一ウィンドウmanifestを追加。`UIWindowScene`・`FlutterSceneDelegate`・`Main`を指定 |
| `ios/Runner/AppDelegate.swift` | `FlutterImplicitEngineDelegate`に対応。エンジン初期化後にGeneratedPluginRegistrantとAdMobのfactoryを登録 |
| `ios/RunnerTests/RunnerTests.swift` | 実アプリのmanifestからSceneクラスが解決できることと、AppDelegateのプロトコル対応を検証する2テストを用意 |
| `pubspec.yaml` | 1.0.9+34→1.0.9+35 |

公式標準の`FlutterSceneDelegate`を直接指定し、独自SceneDelegateやXcodeのSources登録の追加を避けた。
空の既存SceneDelegateファイルは使わず、そのまま残す。自前ライフサイクル処理も追加しない。
AppDelegateの起動メソッドは`super`へ委譲し、エンジン未準備でのViewControllerアクセスをしない。
プラグイン登録は1回。AdMobも同じ`engineBridge.pluginRegistry`へ、プラグイン登録後に
従来のfactory ID `listTile`で登録し、factoryを強参照で保持する。

## 既存機能への影響の確認

- Firebase/Firestore/Analytics/Messagingのプラグイン一覧・Dart初期化・公開コンテンツ取得は変更なし。
  GeneratedPluginRegistrantの内容は書き換えず、公式指定のタイミングへ登録を移した。
- FlutterSceneDelegateを使い、Flutter/プラグインへのsceneイベント転送を維持する。
  起動時広告のDart側ライフサイクル監視、6時間間隔、キャッシュ、UMP/ATT設定、広告IDは変更なし。
- ネイティブ広告のfactoryの登録先/時機だけ変更。120ptレイアウト、AdChoices・広告バッジは変更なし。
- ローカル通知の初期化、通知権限、予定再設定、プッシュ通知の設定は変更なし。
  通知タップ・前景/背景・終了状態での通知受信は実機確認が残る。
- Hiveの保存先、box名、モデル、アダプター、既存データには変更なし。
  データの削除、再作成、同期復活は行っていない。
- Androidのコード・設定・依存は変更なし。共通pubspecの版番号だけ35へ進める。
- ニュースUI・広告の予約枠・配置・頻度には変更なし。依存パッケージの更新もなし。

ソースの変更範囲と登録順は検証済みだが、これら全機能のiOS実機動作を保証する検証はまだ行えていない。

## 実行した検証

- Python標準plist/XMLパーサーで単一scene設定とMain.storyboardのFlutterViewControllerを確認。
  既存Info.plistの全キー/値がmanifest以外変更されていないことも確認。
- プラグイン登録がエンジン初期化callback内の1回で、factoryがその後に同じregistryへ登録されることを確認。
  これは静的構成検査であり、Swiftコンパイルの代用ではない。
- `flutter test --no-pub --reporter expanded --timeout 60s`：既存41件すべて成功。
  Hiveアップグレード互換性・個人同期隔離・同意・広告の安全対策・ニュースUIを含む。
- `flutter analyze --no-pub`：エラー0、警告10・情報66。前回から新規診断なし。
  既存診断のため終了コード1。
- `git diff --check`と変更範囲検査を実施。

WindowsのためSwiftコンパイル、CocoaPods解決、iOSシミュレータ、追加したXCTest 2件、
IPA内の実manifest検査、実機のコールド起動・通知・実広告表示は未実施。

## ビルド35での確認手順

1. CodemagicはFlutter 3.41以降でビルドする。実際の版をログに残す。
2. 最新コードを選び、固定のビルド引数/環境変数がある場合も1.0.9/35へ合わせる。
   自動採番スクリプトは追加しない。
3. Mac/Codemagicで`flutter pub get`、`pod install`、iOSのコンパイルを実行する。
4. Macでは`xcodebuild -workspace ios/Runner.xcworkspace -scheme Runner -showdestinations`で
   実在するシミュレータを選び、同schemeの`RunnerTests`も実行する。
5. IPAのRunner Info.plistでscene manifest・版1.0.9/35を確認する。
6. TestFlightで既存インストールへの上書き更新を行い、データを消さずにコールド起動を確認する。
7. 企業・予定・ES・プロフィールの保持、前景復帰、ニュース、テスト広告、UMP/ATT、
   ローカル通知・プッシュ通知の受信とタップを確認する。本番広告はクリックして検証しない。

エージェントはビルド35の公開・申請を実施していない。
修正はUIScene不足によるこの起動停止への対応で、別の問題の有無はビルド/実機確認で判断する。

[Flutter公式移行手順](https://docs.flutter.dev/release/breaking-changes/uiscenedelegate)、
[同一スタックのFlutter issue #187758](https://github.com/flutter/flutter/issues/187758)
