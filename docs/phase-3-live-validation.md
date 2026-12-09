# フェーズ3：初回の実API接続確認

実施日：2026-12-09（日本時間）。フェーズ3の`a812da6`からの追加検証。
実収益や利用者集計の詳細はGitへ保存せず、リポジトリ外のローカルsnapshot/CSVへ保存した。

## 設定・認証

- 管理者の指示により、DownloadsのデスクトップOAuth JSONを内容非表示で検証した。
  該当は1件。原本を削除せず`%LOCALAPPDATA%\MyShukatuAnalytics\client_secret.json`へ配置。
- 同じリポジトリ外フォルダーに`analytics.local.json`を作成。対象は指定されたiOSアプリ・ストリームのみ。
  Androidを対象に含めていない。実データ画面でも設定済みOSだけを選択可能にした。
- 管理者がブラウザーで読み取りスコープを許可し、DPAPI暗号化トークンの保存に成功。
  認証情報・トークン・OAuthコードをログへ出力していない。
- `production_data_verified`と`ga4_revenue_link_verified`はfalseを維持した。
  GA4に収益が記録されることだけでは、管理画面の連携・開発データ除外の完全な確認にはならない。

## 実APIで判明した相違と修正

AdMobのレポートはAsia/Tokyo・JPY。GA4の画面表示はGMT+09:00、
API応答はIANA名の`Etc/GMT-9`だった。
以前のタイムゾーン文字列の完全一致チェックでGA4の取得が停止したため、
対象期間の全日と末日の翌日の開始をUTCへ変換し、日付境界が一致するかを検証する処理にした。
名前が異なることだけで拒否せず、夏時間を含め日付境界が異なる場合は引き続き拒否する。
応答名・設定名はメタデータで保持する。本番のタイムゾーンは変更していない。

通貨指定なしの読み取り応答でもGA4の既定通貨USDを確認した。runReportの`currencyCode=JPY`を指定し、
応答通貨がJPYであることを確認した。AdMobもJPYで取得し、USDの数値をJPYとして扱うことはない。
通貨の要求は読み取りレポートの指定であり、プロパティ設定の変更ではない。

最新のGA4応答仕様にある`dataTruncationReasons`もpartial判定へ追加した。
サンプリング・しきい値等と同様に、不完全なデータを完全な実績として扱わない。

## 取得結果と制限

当日を除いた2026-12-08を終端に、7日・30日・90日を集計した。
AdMobとGA4の各期間の日別データは全日分取得できた。
収益・リクエスト・マッチ・表示・DAUに加え、WAU/MAU、利用バージョン、コホートも取得した。
AdMob/GA4の収益は合算せず、AdMobを収益の基準とした。

ARPDAUは確認済みフラグがfalseのため、ツールの確定評価・シミュレーションでは保留。
管理者への報告で数値を示す場合は、取得収益/延べDAUの「品質未確認の参考計算」と区別する。
GA4には広告収益・表示が記録されているが、両APIの推定収益や表示には差があり、完全一致を主張しない。

診断用カスタムディメンションは未登録で、`ga_diagnostics`はnot_configured。
テスト広告除外を外す代替取得は行わない。
phase2で実装した広告診断の本番イベントは、定義登録と対応バージョンの配布後に確認する必要がある。
今回ストア申請・配布は行っていない。

直前90日との比較にはAdMobの2日分の空行があるため、完全な同日数比較としては扱わない。
取得できた日だけの数字を全90日相当として補間・0埋めしない。
ネイティブ広告の表示は少なく、そのeCPMの安定性や増収率を断定しない。

## 検証・範囲

- Python静的解析・テストに、通貨リクエスト、GA4の切り捨て警告、タイムゾーン別名、
  夏時間をまたぐ境界不一致、未設定OSの拒否、iOSのみの画面選択肢を追加。
  `ruff check .`成功、`pytest -q`は39件成功。
- 認証済み実APIを使ったAppTestで、iOSだけの選択肢・指定7日間の実収益表示を確認。
  画面例外0。再起動したlocalhostサーバーのhealthもHTTP 200、127.0.0.1のみの待受。
- 認証済みの実APIを読み取りで利用した。外部JSON・暗号化トークンはGit管理外。
- Flutter本体、広告ユニットID・配置・頻度、Hive、Firestore、本番の各設定は変更していない。
- push、デプロイ、ストア申請は行っていない。

公式仕様：
[runReportの通貨指定](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/runReport)、
[応答タイムゾーン・通貨・切り捨て情報](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/ResponseMetaData)、
[AdMobの日付境界](https://developers.google.com/admob/api/reference/rest/v1/accounts.networkReport/generate)。
