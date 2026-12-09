# フェーズ3：ローカル管理者分析

実施日：2026-12-09（日本時間）。フェーズ2の`83b4f64`から
`feat/local-analytics-phase3`ブランチを作成した。

## 実装

`tools/admin_analytics/`にPython 3.12 / Streamlitの独立ツールを追加した。
起動は`tools/admin_analytics/run.ps1`。`127.0.0.1`にのみバインドする。
認証不要のモックを初期表示し、実データはOAuth認証と外部設定後に明示的な取得操作で読む。
モックと実データを混ぜず、API失敗時にもモックへ自動切り替えしない。

対応内容：

- 本日・昨日・7/30/90日・任意期間、OS/国の共通フィルター。
- AdMobの収益、リクエスト、マッチ、表示、形式/ユニット/OS/国別比較と収益構成比。
- 日別収益、eCPM・マッチ率・表示率、月間取得済み累計、条件付きの月末予測。
- GA4のDAU、各日を終端とする7/30日の重複排除WAU/MAU、期間全体の重複排除ユーザー数。
- 新規ユーザー、エンゲージメント時間、D1/D7/D30の日別初回利用コホート、バージョン別利用。
- 同じ日付境界・本番対象を確認した場合のARPDAUと広告表示回数/人日。
- フェーズ2の`ad_diagnostic`の形式/配置別取得結果、時間、表示、appOpenの見送り理由。
- 直近暫定日を除いた過去同期間・同形式同OSとの改善候補比較。小標本・欠損時は保留。
- 広告露出とD7の集計比較。個人別の関連・因果関係を示す分析とは区別。
- 実測ARPDAUを基準とするDAU100/500/1000/5000/10000の月間・年間売上シナリオ。
- リクエスト・マッチ率・表示率・eCPM、または表示回数からの仮定シナリオ。
- CSV出力、最終取得時刻、APIごとの状態・メタデータ・警告・quota。

## 正確性とAPI制約

AdMob API v1のnetworkReportと、Google Analytics Data API v1betaのrunReport/metadataを使う。
報告用POSTは集計の読み取りであり、配信設定等の変更APIは使わない。
レポート対象は明示したAdMob本番APPとGA4本番streamIdに限定する。

AdMobのmicrosを1,000,000で割り、各率は期間合計から再計算する。
DAUの和をMAUにせず、GA4でそれぞれ7日/30日のactiveUsersを取得する。
平均エンゲージメント時間は秒数合計/アクティブユーザー数。
ARPDAUの期間基準は収益合計/DAU合計（user-days）であり、期間ユニークユーザー数ではない。
GA4収益と診断impressionをAdMobの収益・表示に加算しない。

AdMobの任意タイムゾーン上書きは現仕様ではAmerica/Los_Angelesだけのため、
アカウント既定を使い、GA4の応答タイムゾーンと比較する。
境界が異なればAdMob/GA4の日次結合は保留する。
連携・本番計測確認済みの場合だけGA4の収益/表示を同じGA4のDAUで割る代替系列を使い、算出元を明示する。
既存の本番タイムゾーンを変更する必要はない。

以下の制限を画面・READMEで明示する。

- AdMobのAPP_VERSION_NAMEと推定収益の組合せは使わず、バージョン別はGA4利用状況。
- 共通バナーユニットの画面別実収益は帰属不能。診断表示貢献を実収益と誤認させない。
- コホートは未成熟をimmature、行なしをmissingとして0%にしない。
  対象フィルター等がAPIで拒否される場合はunsupportedのまま保持し、対象を広げない。
- GA4カスタム定義がない診断はnot_configured。必須test_adを外して取得しない。
- latency_msは定義されたカスタム指標の合計/件数で加重平均。未登録なら計測対象外。
- loadFailedはサイズ準備・中断も含む。SDKの更新結果やサーバーのマッチ率と同一視しない。
- debug_modeなしで混入した過去の開発トラフィックは、集計APIだけでは完全に除去できない。
  管理者が本番専用対象・除外設定・評価期間を確認するまで結合・改善判定は保留。
- 直近48時間は暫定。収益は推定値で、同意・国判定・無効トラフィック調整等による両APIの差がある。
- 月末予測は閉じた月初以降の日が全て揃う場合だけの単純日割り。欠損日の0埋めはしない。
- 継続率と広告露出の図は異なる母集団の集計比較。頻度増加の因果的な根拠にはならない。

GA4はページング、AdMobは30日ごとの取得と上限時の再分割を行う。
単日上限やAPI警告、しきい値、サンプリング、集約・権限制限はpartialとして表示する。
HTTPの429/一時的5xx/通信失敗は最大3回のバックオフ再試行。
ローカル15分キャッシュを使い、強制更新に対応する。キャッシュの元の取得時刻を保持する。

## 認証・安全性

OAuthのスコープは`admob.report`と`analytics.readonly`のみ。
デスクトップOAuthのloopback、PKCE、ライブラリのstate検証を使う。
クライアントJSON・設定・集計キャッシュはリポジトリ外の
`%LOCALAPPDATA%\MyShukatuAnalytics`に保存する。
トークンはWindowsユーザーに紐づくDPAPIで暗号化して原子的に保存する。
読み取り以外のスコープ、リポジトリ内の認証パス、Google以外へのAPI呼び出しは拒否する。

Google認証・APIへの必要な通信以外に収集結果を送信しない。
Streamlit利用統計を無効化し、CORS/XSRF保護を維持する。
OAuthライブラリのコールバックURL等のログも抑制し、例外本文・HTTPエラー本文を表示しない。
CSVの文字列には表計算ソフトの数式インジェクション対策を行う。
認証情報・仮想環境・ローカル出力のGit除外を確認した。

Flutterのコード・依存関係、Hive保存形式・保存先、本番広告ID・配置・頻度には変更なし。
クラウド同期・メディエーションを追加していない。Firestore・AdMob・GA4等の管理画面は未操作。
クラウド実行環境・有料DB・BigQueryは作らない。デプロイ・ストア申請・pushはしていない。

## 検証

- Windows専用Python 3.12.13、Streamlit 1.68.0、pandas 2.3.3。依存関係をrequirements.txtに固定。
- `ruff check .`：成功。構文チェック・フォーマットも実施。
- `pytest -q`：34件成功。
  DPAPI実暗号化、外部パス・スコープ制限、認証エラーの秘匿、API再試行・上限、
  AdMobのmicros/分割/警告、GA4ページング/重複排除期間/コホート、テスト診断除外、
  加重集計、日付境界不一致、未計測・欠損・未成熟、予測保留、CSV、安全なエラー表示を検証。
  本日・昨日・7/30/90日の画面はネットワーク禁止のAppTestで動作確認した。
- Streamlitを起動し`http://127.0.0.1:8501/_stcore/health`がHTTP 200 / `ok`と応答。
  netstatでも`127.0.0.1:8501`のみの待受を確認。
- `flutter test --no-pub --reporter compact`：フェーズ2までの34件が全件成功。
- `flutter analyze --no-pub`：既存78件（警告10・情報68）、新規エラーなし。既存診断のため終了コード1。
- `git diff --check`と追加ファイルの認証情報検査を実施。

実OAuthの許可や本番APIの数値取得は、管理者の認証情報がないため未実施。
本番値を取得した・実収益を改善したという主張はしない。
管理画面の現在の連携状態、過去の開発データ混入、診断定義の有無も実アカウントでの確認が必要。
手順は[分析ツールREADME](../tools/admin_analytics/README.md)のA～Eに記載した。

## 確認した公式資料

- [AdMobレポートと組合せ制限](https://developers.google.com/admob/api/reference/rest/v1/accounts.networkReport/generate)
- [AdMobアカウントのメタデータ](https://developers.google.com/admob/api/reference/rest/v1/accounts)
- [AdMob認証](https://developers.google.com/admob/api/v1/how-tos/authorizing)
- [GA4の指標とカスタム定義](https://developers.google.com/analytics/devguides/reporting/data/v1/api-schema)
- [GA4 runReport](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/runReport)
- [コホート](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/CohortSpec)
- [応答メタデータ](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/ResponseMetaData)
- [割り当て](https://developers.google.com/analytics/devguides/reporting/data/v1/quotas)
- [デスクトップOAuth](https://developers.google.com/identity/protocols/oauth2/native-app)
- [トークン期限](https://developers.google.com/identity/protocols/oauth2#expiration)
- [AdMob/GA4連携](https://support.google.com/analytics/answer/16223891?hl=ja)
- [開発トラフィック除外](https://support.google.com/analytics/answer/13296662?hl=ja)
