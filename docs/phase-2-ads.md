# フェーズ2：広告実装の改善

実施日：2026-12-09（日本時間）。基点はフェーズ1の `1ca7a18`。
作業ブランチは `fix/ads-phase2`。
ストア申請、デプロイ、push、本番Firestore・AdMob設定の変更は行わない。

## SDKとプラットフォーム

`google_mobile_ads` を5.3.1から6.0.0へ更新した。
6.0系は調査日時点でGoogleのサポート対象。9.2.0も公開されているが、
既存のバナーサイズとGradle構成を維持するため、今回は6.0系を採用した。

| 項目 | 確認内容 |
| --- | --- |
| Flutter / Dart | プラグイン要件3.27以上 / 3.6以上に対し、環境は3.41.4 / 3.11.1 |
| Android | GMA 24.1.0、UMP 3.2.0。プラグインminSdk 23 / compileSdk 35に対し、アプリのFlutter既定minSdkは24 |
| Gradle | 既存のAGP 8.7.0 / Gradle 8.10.2を維持 |
| iOS | GMA `~> 12.2.0`、UMP 3.0系。Xcode 16以上での確認が必要 |
| iOS最低OS | Podfileの既存15.0にXcode内の設定も統一 |
| iOS Swift | SDK 12の `NativeAd` / `NativeAdView` / `MediaView` にfactoryを対応 |

iOSのAPI・設定要件は確認したが、WindowsではiOSビルドを実行できない。
MacでのCocoaPods解決、コンパイル、実機検証はリリース前の必須項目として残る。

## 広告処理の変更前後

| 対象 | 変更前 | 変更後 |
| --- | --- | --- |
| 同意 | 画面表示前にSDK初期化。UMPなし | 起動後にUMPを更新し必要なフォームを表示。`canRequestAds()` が許可する場合だけSDK初期化・取得 |
| 同意変更 | 入口なし | 必要な場合だけホーム設定に「広告のプライバシー設定」を表示。フォーム中は取得停止・キャッシュ無効化 |
| 開発用広告 | 本番IDが固定で選択される | debug/profileはOS別テストID。releaseのみ既存本番ID |
| アプリ復帰 | 広告取得を待ってから表示 | 準備済み広告だけ表示。未取得の機会は見送り、ロード完了後に突然表示しない |
| 全画面表示 | 非同期処理後に表示ロック | 履歴を事前取得し表示前に同期的にロック。編集ルート・キーボード・プロフィール・広告クリック帰り等は見送る |
| 表示間隔 | 6時間、SharedPreferencesに保存 | 同じ6時間と保存キーを維持。履歴を読めなければ見送る |
| 全画面キャッシュ | 再取得失敗後に期限切れ広告が残り得る | 4時間で破棄。表示直前も確認 |
| 事前取得 | 表示直後に取得し、6時間の間隔中に失効し得る | 次回表示可能時刻に有効となる時間帯から前景中に事前取得 |
| 再試行 | 計画的な処理なし | 初回＋最大3回。通常5/10/20秒、no-fillは30/60/120秒。invalid requestは再試行なし |
| 非表示枠 | IndexedStack内の複数画面が取得する | 選択タブ・現在ルート・前景状態を確認し、隠れた枠の新規取得・再試行を停止 |
| ニュース | 各枠が即ロード | 画面付近200pxまでで取得。最大1時間保持。保持済みの非表示枠は高さを保ちAdWidgetを外す |
| SDK自動更新 | 所有権が明示されていない | 同じバナーオブジェクトを維持。SDK自動更新の失敗にアプリの再試行を重ねない |
| 初期化 | 通知例外で広告初期化も中断し得る | エラー処理を分離。通知チャネル準備は独立し、権限ダイアログはUMP完了後 |

本番ユニットID、広告形式・配置、ニュース3件ごとの挿入を維持した。
インタースティシャルは無効、メディエーションは未導入。
UI変更は必要なプライバシー設定入口、バナー上部6pxの間隔、キーボード表示中の
広告非表示、ネイティブ広告の必須要素の整備に限定した。
Hiveの形式・保存先、個人データを端末内で保存する構成は変更していない。

再試行上限後は自動的な繰り返しを停止する。長い通信断から回復できるよう、
15分以上経過した後の画面再表示・アプリ復帰時だけ新しい最大3回の再試行サイクルを
許可する。短いタブ切り替えでは上限をリセットせず、不正IDでは再開しない。
通知権限はUMPのフォーム完了後に確認するが、広告SDKの初期化完了は待たない。
通知の再設定は権限確認後に行い、初回許可された場合も予定を復元する。
iOSとAndroidでは同じエラー番号でも意味が違うため、再試行前に種類を正規化する。
例えばiOSの1はno-fill、Androidの1はinvalid requestとして扱う。

## ネイティブ広告とATT

iOSの既存120pt枠内に、固定「広告」バッジ（32×16pt）、見出し、提供された
アイコン・広告主・CTA、MediaViewを配置した。古いXIBを外しfactoryのAuto Layoutで構築。
MediaViewは120×120ptで、縦横比はSDKに任せる。
AdChoicesはSDKの右上配置を使い、その隅を空け、外側で切り抜かない。
独自の広告クリック処理や、制限付きのカスタムAdChoices配置は使わない。

ATTはIDFAを使うトラッキングを行う場合に必要。別プラグインで独自のATT画面は出さず、
AdMobのIDFAメッセージをUMPに設定した場合の流れに対応した。
`NSUserTrackingUsageDescription` を追加しただけではATT画面は表示されない。
未許可のIDFAアクセスを有効化する処理も追加していない。
ATT拒否をアプリ利用の制限に使わず、広告可否はUMP・SDKの判断に従う。
Google公式の最新文書から取得したSKAdNetwork識別子50件も設定した。
これはコンバージョン計測の設定であり、メディエーション追加ではない。

## 計測

カスタムイベント名は `ad_diagnostic`。次の固定項目だけを送信する。

| パラメーター | 内容 |
| --- | --- |
| `action` | `loadAttempt`, `request`, `loaded`, `loadFailed`, `impression`, `opportunity`, `skipped`, `expired`, `showFailed`, `refreshLoaded`, `refreshFailed` |
| `ad_format` | `banner`, `native`, `appOpen` |
| `placement` | `home`, `companies`, `companyForm`, `profile`, `news`, `appResume` |
| `reason` | 同意、非表示、未準備、クールダウン、表示中、安全でない画面、履歴取得失敗、再試行上限を表す列挙値 |
| その他 | 必要な場合だけ数値の `error_code`, `latency_ms`, `attempt`。常に `test_ad` を付ける |

企業名、ES・メモ・予定本文、マイページID・パスワード、URL、画面タイトル、
エラーメッセージ、ユーザーID、レスポンスIDは送信しない。
認証情報・収益APIトークンは追加していない。認証ファイル・ローカル設定のGit除外を強化した。

`loadAttempt` はサイズ取得等を含む準備開始、`request` はアプリからSDKのloadを
呼ぶ回数、`loaded/loadFailed` は初期取得結果、`latency_ms` は準備開始から結果まで。
SDK内部の自動更新リクエストはアプリから数えられないため、更新コールバックは
`refreshLoaded/refreshFailed` として別に扱う。サーバー側の正確なリクエスト数・
マッチ率・収益はフェーズ3のAdMob APIで確認する。

GA4では `action`, `ad_format`, `placement`, `reason` をイベントスコープの
カスタムディメンションに登録し、初期取得成功率、取得時間、見送り理由、配置別表示数を比較する。
`ad_impression` や収益は手動送信しない。Firebase/AdMobの自動計測を収益の基準とし、
診断用 `action=impression` を自動イベントの表示数に加算しない。
Firebase Analytics自体の同意・収集設定は広告同意と別で、配信地域に応じた確認が必要。

通常のdebug/profileでは診断を送信しない。DebugView確認時だけ
`--dart-define=AD_DIAGNOSTICS_DEBUG=true` を指定できる。
この場合もテスト広告を使い、`test_ad=1` を収益評価から除外する。

## 収益への期待と限界

再試行と事前取得で空枠・期限切れによる損失を減らし、非表示枠の取得抑制で通信と
メモリ消費を削減する。割り込みや誤タップを減らして継続率を守ることを優先する。
同意未取得・未準備の全画面広告は見送るため、短期の表示数・収益が減る可能性もある。
未表示リクエストを減らしただけの表示率改善を増収と解釈せず、増収率を実測前に断定しない。

## 実機・管理画面の確認事項

1. AdMobのAndroid/iOSそれぞれで欧州・規制対象米国地域向けのメッセージを設定し、
   必要ならIDFAメッセージも設定する。今回は管理画面を変更していない。
2. テスト端末でEEA初回・許可・拒否・設定変更・通信失敗・再起動を確認する。
   地域テストは非releaseでのみ
   `--dart-define=UMP_TEST_DEVICE_ID=テスト端末のSDKハッシュ --dart-define=UMP_DEBUG_EEA=true`。
   ハッシュはソースへ記載せず、実ユーザーデータを消してテストしない。
3. iOS実機でATT未決定・許可・拒否、UMP・通知権限との表示順を確認する。
   ATT許可をアプリ利用・広告表示の必須条件にしない。
4. バッジ・AdChoicesの視認性と操作、画像・動画・CTA、小さいiPhoneや文字サイズ拡大を
   Ad Inspectorと実機で確認する。バナーと保存ボタン・ナビゲーションの距離も確認する。
5. 編集中、広告クリック帰り、復帰連打、圏外、期限切れ、6時間の境界での割り込みを確認する。
6. バナー自動更新間隔、管理画面の頻度上限、app-ads.txt、配信制限、ポリシーセンターを確認する。
7. AdMobとFirebaseの連携、自動 `ad_impression` と診断イベントをDebugViewで確認する。
   自動収益が出ない場合は連携設定を調べ、手動の重複イベントで補わない。
8. MacのXcode 16以上で `flutter pub get`、`ios`で`pod install`、
   `flutter build ios --debug --no-codesign` を実行する。Windowsでは実施できない。
9. 既存インストールへの上書き更新、Hiveデータ・通知の維持、プライバシー表示・ストア申告を確認する。
   配布前にはビルド番号を更新する。今回は公開しない。

## 検証結果

- `flutter pub get`：成功。SDK 6.0.0へ更新。他の本番パッケージのバージョン変更なし。
- `flutter analyze --no-pub`：エラー0、警告10、情報68、計78件。
  フェーズ1と同数で、新規の広告実装・テストに診断なし。既存の警告があるため終了コード1。
- `flutter test --no-pub --reporter expanded --timeout 60s`：34件すべて成功。
  フェーズ1の6件、キャッシュ・再試行・計測11件、同意管理8件、
  全画面制御6件、SDK境界のウィジェット3件。
- 同意未取得、SDK・プラットフォーム例外、通信失敗、在庫なし、OS別エラーコード、
  指数バックオフ・上限、非表示枠、長い通信断からの復帰、期限切れ、
  重複表示、遅延結果、SDK自動更新、通知権限とSDKの待機分離を検証した。
- `flutter build apk --debug --no-pub`：成功。
  出力は `build/app/outputs/flutter-apk/app-debug.apk`。実機にはインストールしていない。
  デバッグ版の署名はストア版と異なるため、ストア版の削除・データ消去で検証しない。
- `git diff --check`：成功。両プラットフォームのXMLを解析できることも確認した。
- 本番ユニットID7件、Hiveのモデル・アダプター・保存先、個人データ同期撤廃、
  公開コンテンツ接続、Firestore関連の設定・Functionsに変更なし。
- 追加・変更ファイルを含む作業ツリーを秘密鍵・OAuthトークン等の代表的なパターンで
  検査し、該当なし。認証ファイル・署名鍵・環境設定のGit除外も確認した。
- Windows / Flutter 3.41.4 / Dart 3.11.1で実施。
  iOSビルド・実機・AdMob管理画面の配信設定・実収益は未検証。

## 確認した公式資料

- [SDKのサポート状況](https://developers.google.com/admob/flutter/deprecation)
- [公式プラグインの変更履歴](https://pub.dev/packages/google_mobile_ads/changelog)
- [UMP](https://developers.google.com/admob/flutter/privacy)
- [アプリ起動時広告](https://developers.google.com/admob/flutter/app-open)
- [アプリ起動時広告の配置](https://support.google.com/admob/answer/9341964)
- [バナー広告](https://developers.google.com/admob/flutter/banner)
- [ネイティブ広告の要件](https://support.google.com/admob/answer/6329638?hl=ja)
- [AdChoices](https://developers.google.com/admob/ios/native/options)
- [iOSのATT・SKAdNetwork](https://developers.google.com/admob/ios/privacy/strategies)
- [広告収益の自動計測](https://firebase.google.com/docs/analytics/measure-ad-revenue)
- [iOSの広告エラーコード](https://developers.google.com/admob/ios/api/reference/Enums/GADErrorCode)
