# ローカル管理者分析ツール

WindowsでAdMobとGA4の集計データを読み取るStreamlitアプリです。Flutterアプリとは独立しています。
認証なしのモックで全画面を確認できます。実データ取得には下記の管理者による設定が必要です。
自動的にGoogleの設定を変えたり、広告配信・同期・デプロイを実行する機能はありません。

## 1. 起動する（認証不要）

リポジトリのルートでPowerShellを開きます。Python 3.12を推奨します。
この作業環境では専用Python 3.12と`.venv`を作成済みなので、まず`run.ps1`を実行できます。

```powershell
# 新しいPCでの初回のみ。Python 3.12（py -3.12）またはuvが必要。
.\tools\admin_analytics\setup.ps1

# ダッシュボード
.\tools\admin_analytics\run.ps1
```

ブラウザーで <http://127.0.0.1:8501> を開きます。終了は起動したターミナルでCtrl+C。
ポートが使用中なら`run.ps1 -Port 8502`。外部アクセス用の`0.0.0.0`やポート開放は使わないでください。
実行ポリシーで停止する場合は、内容を確認した上でそのプロセスだけを指定します。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\admin_analytics\run.ps1
```

`setup.ps1`はPythonの既存環境・システムPATHを変更せず、専用仮想環境を作ります。
uvがある場合、Python本体はGit除外した`.local-tools/python`に置きます。
uvがない場合は[Python公式](https://www.python.org/downloads/windows/)で3.12をインストールしてください。
依存関係は`requirements.txt`に固定しています。更新時は`requirements.in`を変更して再解決・テストします。

モックでは本日・昨日・7/30/90日・任意期間、CSV、シミュレーションを試せます。
12日前を意図的に欠損させているため、30/90日の実測基準シミュレーションは保留になります。
欠損のない7日を選ぶと基準ARPDAUの規模別シナリオを確認できます。モック金額は実績ではありません。

## 2. 管理画面で行う操作（この順番）

以下は管理者本人が行う操作です。認証ファイルやトークンをチャット・Git・Flutterへ貼り付けないでください。
現在の本番設定は本作業では変更していません。既存の連携が正しければ、作り直す必要はありません。

### A. 対象を確認する

1. [AdMob](https://admob.google.com/)の「設定 → アカウント」でパブリッシャーID、レポートのタイムゾーン、通貨を控えます。
2. 「アプリ → 各アプリ → アプリの設定」でAndroid/iOSのアプリIDを確認します。
   サンプルに既存コードの公開アプリIDを記載していますが、実際の所有アプリと照合してください。
3. [Firebase](https://console.firebase.google.com/)の対象プロジェクトで「プロジェクトの設定 → 統合 → Google Analytics」を確認します。
   GA4のリンク先が正しいことを確かめます。FirestoreやAuthの有効化・変更は不要です。
4. [GA4](https://analytics.google.com/)の「管理 → プロパティの詳細」で数字の**プロパティID**、レポートのタイムゾーン、通貨を控えます。
   `G-...`、FirebaseアプリID、プロジェクト番号ではありません。
5. 「管理 → データの収集と修正 → データストリーム」で本番Android/iOSの**数字のストリームID**を控えます。
   Android `com.yukisato.my_shukatu`、iOS `com.yukisato.myShukatu`を照合します。
   Webストリームは含めません。複数プロパティに分かれている場合は別設定・別起動で分析します。
6. 使用するGoogleアカウントにAdMobのレポート閲覧権限、GA4の対象プロパティの閲覧者以上の権限があることを確認します。
   Cloudのプロジェクト所有権だけでは各データを読めません。

### B. APIとOAuthクライアントを作る

1. [Google Cloud Console](https://console.cloud.google.com/)で分析用プロジェクトを選択、または専用プロジェクトを作成します。
   既存Firebaseプロジェクトである必要はありません。請求・Cloud Run・BigQuery・サービスアカウント鍵は不要です。
2. 「APIとサービス → ライブラリ」で **AdMob API** (`admob.googleapis.com`) と
   **Google Analytics Data API** (`analyticsdata.googleapis.com`) を有効にします。
   Google Analytics Admin APIやGoogle Ads APIは不要です。
3. 「Google Auth Platform → ブランディング」で任意の管理ツール名と自分の連絡先を設定します。
4. 「対象」で個人Googleアカウントなら外部を選び、テストユーザーに自分を追加します。
   自分のWorkspace内だけで使う場合は組織の方針に従い内部を選びます。
5. 「データアクセス」で次の2つだけを追加します。編集・広告配信・Firestoreのスコープは要求しません。

   ```text
   https://www.googleapis.com/auth/admob.report
   https://www.googleapis.com/auth/analytics.readonly
   ```

6. 「クライアント → クライアントを作成」で種類を**デスクトップアプリ**にします。
   Web・Android・iOSクライアントは使いません。コールバックは一時的な`127.0.0.1`の空きポートです。
7. JSONをダウンロードし、リポジトリ外、例として
   `%LOCALAPPDATA%\MyShukatuAnalytics\client_secret.json` に移します。
   同期ドライブ・共有フォルダーは避けてください。
8. 外部アプリを「テスト」で使う場合、通常リフレッシュトークンは7日で失効します。
   失効時は再認証します。継続利用の公開ステータスや検証の必要性はConsoleの表示に従って判断してください。
   この個人ツールのためにストア申請・アプリ配布を行う必要はありません。

参照：[デスクトップOAuth](https://developers.google.com/identity/protocols/oauth2/native-app)、
[トークンの失効条件](https://developers.google.com/identity/protocols/oauth2#expiration)、
[AdMobの認証](https://developers.google.com/admob/api/v1/how-tos/authorizing)。

### C. データ品質と計測の設定を確認する

1. AdMobの「各アプリ → アプリの設定 → Google Analytics / Firebaseのリンク」で、Aで確認した本番ストリームと対応しているか確認します。
   未連携なら[公式の連携手順](https://support.google.com/analytics/answer/16223891?hl=ja)に従い、変更内容を確認してから管理者本人が設定します。
   Analyticsの「パブリッシャー広告」等で自動`ad_impression`と広告収益が入ることを確認します。
   連携直後の空欄・0は「無収益」と断定しません。収益の手動イベントを追加しないでください。
2. GA4「管理 → データの収集と修正 → データフィルタ」で開発者トラフィックを確認します。
   テスト状態で確認後、管理者の判断で有効化します。有効化後に除外される受信データは復元できません。
   [公式説明](https://support.google.com/analytics/answer/13296662?hl=ja)を確認してください。
   `debug_mode`が付かない開発ビルドはこのフィルターだけでは除外できません。
   本番専用ストリームを使うか、開発実行時にDebugViewのdebug設定を必ず有効にしてください。
   フェーズ2の通常debug/profileは診断送信を停止しますが、GA4全体の自動イベントまで停止してはいません。
3. 過去に混入した非debug開発トラフィックを、これらの集計APIだけで正確に取り除くことはできません。
   検証できたクリーンな期間を選び、その期間だけ収益評価に使用してください。実データの削除はしません。
4. GA4「管理 → データの表示 → カスタム定義」で次の**イベントスコープ**のディメンションを登録します。

   | イベントパラメーター（API名は自動生成） | 用途 |
   | --- | --- |
   | `action` | request / loaded / loadFailed / skipped等 |
   | `ad_format` | banner / native / appOpen |
   | `placement` | home / companies / companyForm / profile / news / appResume |
   | `test_ad` | **必須**。0のみを分析し、1は除外 |
   | `reason` | 同意・未準備・クールダウン等の見送り理由 |
   | `error_code` | 準備失敗(-1)やSDKエラーの区別 |

5. カスタム指標にイベントパラメーター`latency_ms`を登録します。
   このツールでは生の数値をミリ秒として扱うため、測定単位は**標準**（数値の換算なし）にしてください。
   APIの合計`customEvent:latency_ms`と件数`countCustomEvent:latency_ms`から加重平均を計算します。
6. 定義は遡及されません。反映まで24～48時間程度を見込み、その後の本番イベントを確認します。
   フェーズ2未配布なら本番の診断イベントはまだ取得できません。今回ストアへ配布はしません。
   診断の必須定義が不足する場合、テスト除外を外して取得する代替処理は行いません。

### D. 外部設定を作る

リポジトリのルートで実行します。設定は必ずリポジトリ外に置きます。

```powershell
$analyticsRoot = Join-Path $env:LOCALAPPDATA 'MyShukatuAnalytics'
New-Item -ItemType Directory -Path $analyticsRoot -Force | Out-Null
Copy-Item -LiteralPath .\tools\admin_analytics\config.example.json -Destination (Join-Path $analyticsRoot 'analytics.local.json')
notepad (Join-Path $analyticsRoot 'analytics.local.json')
```

`property_id`、各`stream_id`、`expected_admob_timezone`、`expected_ga4_timezone`、通貨を実際の値へ置き換えます。
配布するOSだけを`targets`に残してください。現在の運用はiOSのみです。
実データ画面のOS選択肢も外部設定の対象だけになり、未設定OSの取得は認証前に拒否します。
サンプルのタイムゾーンは確認待ちの例です。**本番のタイムゾーンを変更する必要はありません**。
通貨は3文字のISOコード（例JPY）。API側で指定通貨へ換算される場合は日々のレートが適用されます。
GA4の既定通貨がUSDでも取得時の`currencyCode=JPY`でJPYのレポートを要求できます。
プロパティの通貨設定を書き換える処理はありません。応答の通貨も照合します。
GA4が日本時間を`Etc/GMT-9`と返す場合があります。`Etc/GMT`の符号は通常のGMT表示と逆です。
名前だけでは判定せず、対象期間の全日の開始・終了時刻をUTCで比較します。
`Asia/Tokyo`とその期間の日付境界が一致する場合だけ同じ日付境界として扱い、実際の応答名は保持します。

`production_data_verified`は、Aの対象対応・Cの開発データ除外・使用期間を確認してから`true`にします。
未確認なら収益グラフの参考閲覧はできますが、ARPDAU・実測シミュレーション・改善判定は保留です。
`ga4_revenue_link_verified`は、自動広告収益の連携・計測が正しく入ることを確認してから`true`にします。
0が返ることだけを確認済みの根拠にしないでください。

### E. 認証して実データを取得する

```powershell
.\tools\admin_analytics\auth.ps1 -ClientSecret "$env:LOCALAPPDATA\MyShukatuAnalytics\client_secret.json"
.\tools\admin_analytics\run.ps1
```

ブラウザーでAの閲覧権限があるアカウントを選び、2つの読み取りスコープを確認して許可します。
PKCEとライブラリのstate検証を使い、アクセストークン・リフレッシュトークンをDPAPIで暗号化して
`%LOCALAPPDATA%\MyShukatuAnalytics\oauth.dpapi`へ保存します。Windowsユーザーが変われば復号できません。
Googleへの認証・APIアクセスに必要な通信だけを行い、認証のURL・トークン・応答本文をログへ出しません。

画面左の「実データ」を選び、まず昨日または7日を選択して「データを取得・更新」を押します。
取得状態タブでAPIごとのタイムゾーン・通貨・警告・最終取得時刻を確認してください。
OS・国を変更したら再度取得します。API失敗時にモックや古い成功値へ自動差し替えはしません。

## 3. 見方と集計上の制約

| 指標 | 取得・計算方法 / 注意 |
| --- | --- |
| 収益・リクエスト・マッチ・表示 | AdMob networkReport。指定の本番APPのみ。収益micros÷1,000,000。GA4や診断値を足さない |
| eCPM・マッチ率・表示率 | 期間全体の生の合計から再計算。分母0・欠損なら空欄 |
| 形式・ユニット・OS・国別 | AdMob DATE/APP/AD_UNIT/FORMAT/PLATFORM/COUNTRYの同一集計から比較 |
| DAU・WAU・MAU | GA4 activeUsers。DAUは日別、WAU/MAUは各日末までの7/30日全体を別リクエストして重複排除 |
| 期間ユーザー・新規・エンゲージメント | 期間全体も別取得。平均時間=エンゲージメント秒÷アクティブユーザー。平均セッション時間ではない |
| ARPDAU・表示/人日 | タイムゾーン・対象が一致するAdMob/GA4のみ結合。期間基準は収益合計÷DAU合計（user-days） |
| 日付境界が異なる場合 | AdMobの任意TZ上書きは現在America/Los_Angelesのみ対応。日別集計を時差でずらしても一致しないため、誤った結合はしない |
| GA4による代替ARPDAU | 連携確認済みGA4のtotalAdRevenueとpublisherAdImpressionsを同じGA4 DAUで割る。画面とCSVのarpdau_sourceに明記。AdMob収益と一致を保証しない |
| D1/D7/D30 | firstSessionDateの日別コホート。cohortActiveUsers÷cohortTotalUsers。追跡日未到達はimmature、行なしはmissing。APIがフィルター組合せを拒否した場合はunsupportedのまま、別アプリを混ぜない |
| アプリバージョン | GA4のバージョン別利用状況。AdMob APP_VERSION_NAMEと推定収益は組合せ非対応のためバージョン別AdMob収益は出さない |
| 診断 | ad_diagnosticかつtest_ad=0。既知のaction/format/placement/reason以外は破棄。文字列エラー本文や個人データを取得する項目は使わない |
| 配置別収益 | 同じバナーIDを複数画面で共有しており正確な帰属不可。診断表示数の貢献を表示し、推定の収益を捏造しない |
| 取得失敗率 | 初期loaded/loadFailedとSDK更新を区別。loadFailedには準備失敗・中断を含む。requestとの時点も異なるため、厳密なリクエスト失敗率とは呼ばない |
| 表示回数と継続率 | 全ユーザーの広告露出と初回利用コホートの集計比較。個人別の相関・因果は評価できない。頻度変更の根拠には対照実験が必要 |

AdMob/GA4は推定・加工済み集計で、無効トラフィック、同意、計測拒否、ID統合、国判定、遅延などで一致しない場合があります。
本日・直近48時間は暫定として扱います。90日のD30は後半30日が未成熟です。
コホートの観測可能な履歴・保持・しきい値にも制限があり、欠損を0%にしません。

月間累計は**現在のAdMob月の取得済み分**です。欠損がある場合は小計です。
月末予測は当日を除く月初以降の全日が揃うときだけ、日平均×暦月日数で表示します。
季節性・成長率・手数料・費用は含まず、将来の売上を保証しません。
実測ARPDAUの規模別シナリオは月30日・年365日。ファネルの仮定は
`リクエスト/人日 × マッチ率 × 表示率 × eCPM / 1000`。
表示回数を直接入力する場合は`表示/人日 × eCPM / 1000`で、マッチ率を重複して掛けません。

改善候補は直近暫定日を外し、直前の同日数の期間・同形式同OSの枠と比較します。
期間に欠損がある、7日・500リクエスト・1000表示に満たない場合は保留します。
率の比較は標本数も考慮しますが、eCPMの20%低下などは探索の手掛かりで統計的証明ではありません。
OS差は国構成・利用時間の違いも確認してください。メディエーション・頻度の変更は実行しません。

## 4. ローカル保存・セキュリティ・費用

保存先はリポジトリ外の`%LOCALAPPDATA%\MyShukatuAnalytics`です。

| ファイル | 内容 |
| --- | --- |
| `analytics.local.json` | 公開識別子・対象・データ品質の確認フラグ |
| `client_secret.json` | 管理者がダウンロードしたデスクトップクライアント。OSのアクセス権で保護 |
| `oauth.dpapi` | 暗号化したOAuth情報。同じWindowsユーザーだけが復号可能 |
| `reports.sqlite3` | ローカルの集計レスポンスキャッシュ。トークン・HTTPヘッダーは保存しない |

このフォルダーを共有・クラウド同期しないでください。PC自体のアカウント保護・暗号化はOS側で管理します。
認証情報を失効させる場合はGoogleアカウントの「サードパーティとの接続」からアクセス権を削除して再認証します。
HTTPレスポンスキャッシュは15分。別途、履歴DBを永続保存します（次節）。モックと実データは混合しません。
HTTPはGoogleの固定レポート・メタデータAPIだけを許可し、リダイレクトを追従しません。
429/一時的5xx/通信失敗は最大3回再試行します。400/401/403では無制限に繰り返しません。

GA4はページング、AdMobは30日単位の分割と行数上限時の再分割を実施します。
単日でも上限を超えた場合やAPIの警告・サンプリング・しきい値・集約損失がある場合はpartialです。
GA4のプロパティquotaと応答metadataを取得状態タブに表示します。
APIの制限や対象権限によって取得できない場合は取得済みの他の表を維持し、原因を別表示します。
90日はWAU/MAUだけで45リクエスト、D1/7/30は約9リクエストが追加されます。
連続更新を避け、まず短期間で認証を確認してください。

アプリの個人情報・Hive・Firestore・生イベント・ユーザー識別子にはアクセスしません。
GoogleへのOAuth認証と集計取得以外の外部送信はなく、Streamlitの利用統計送信も無効です。
CSVは利用者のブラウザーへダウンロードされます。集計結果にも収益情報が含まれるので共有先を管理してください。
CSVは数式インジェクション対策済み、欠損は空欄、明示的な0は0として出力します。

クラウド実行環境・有料DB・BigQueryは作成しません。
[AdMob APIは現在無料](https://developers.google.com/admob/api/pricing)、
GA4標準とData APIは割り当て内で利用する設計です。[APIの割り当て](https://developers.google.com/analytics/devguides/reporting/data/v1/quotas)を確認してください。
追加のクラウド課金リソースを有効化する手順は含みません。

## 5. 検証とトラブルシューティング

```powershell
Set-Location .\tools\admin_analytics
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest -q
```

- authentication / 401：外部JSONの場所、デスクトップクライアント、テストユーザー、トークン期限を確認し`auth.ps1`で再認証。
- permission / 403：2つのAPI有効化、同じアカウントのAdMob/GA4権限、組織ポリシーを確認。
- configuration：プロパティID・ストリームID・各タイムゾーンを照合。本番の日付境界を変更して合わせない。
- unsupported / 400：集計の組合せがそのプロパティで利用可能か確認。フィルターを外して別アプリを混ぜない。
- not_configured：カスタム定義を登録し、反映後の本番イベントを待つ。
- quota / 429：強制更新を止め、表示されたquotaの回復を待つ。複数タブから連打しない。
- missing：対象・日付・リンク・データ到着を確認。取得できないことは0とは異なる。
- partial：metadata、警告、行数、しきい値等を確認し、改善判定の根拠に使わない。

実OAuthの許可・本番値との照合は管理者の操作が必要です。モックのテスト成功は本番データ取得の実証ではありません。
導入記録は[フェーズ3作業記録](../../docs/phase-3-analytics.md)にまとめます。

## 6. 長期履歴・差分取得・好調期比較

期間選択に180日・365日・全期間（最大2,555日）を追加しました。
「実データ」で「全期間」を選び、「データを取得・更新」を押すと履歴を取得します。
現在のローカル設定にはApple公開情報の初回公開日2026-03-22を記録済みです。
通常は公開前を表示対象から除外します。調査用に「公開前も含める」を選ぶこともできます。
公開前・旧開発ビルドの本番ID利用が混じる可能性があるため、品質確認フラグは自動的にtrueにしません。

`%LOCALAPPDATA%\MyShukatuAnalytics\history.sqlite3`に、正規化した日別集計と
日ごとの取得状態を永続保存します。従来の`reports.sqlite3`の15分キャッシュとは別です。

- 対象APP/ストリーム・通貨・OS・国・日付境界の組合せごとに保存領域を分けます。
- 初回は30日以内の区間に分割。途中終了しても成功した区間は残り、次回は未取得部分から再開します。
- 次回は未取得・取得失敗の区間と、1時間以上経過した直近約7日だけを再確認します。
  データなしの応答も取得済みとして記録し、過去の空期間を毎回取得しません。
- コホートはD30の成熟に追従するため、直近35日分も再確認します。
- 正常応答は同じ日をトランザクションで置き換え、二重加算しません。
  部分取得・エラーで過去の成功値を消さず、古い値の保持と再取得失敗を明示します。
- 「保存履歴も再取得」は比較用の過去期間・今月分も含めて再確認します。
  古いデータの改訂を反映したい場合だけ使ってください。
- 古い保存値に期限を設けたり、API保持期限に合わせてDBを自動削除したりしません。
  GA4の期間ユニークユーザーやバージョン別ユニークユーザーは日別値の合計にできないので、
  期間レポートを別途要求します。

「長期・好調期比較」で次の表・グラフを確認できます。

- 月別・年別収益、取得済み収益累計、形式別の収益/eCPM/マッチ率/表示率/表示数/構成比。
- 閉じた暦月の収益上位5か月、完全な日別データがある月の参考ARPDAU上位5か月。
- 上位5か月と直近30日（当日を除く）の比較。欠測月の収益は小計とし、日平均やARPDAUは保留。
- DAU・リクエスト/人日・マッチ率・表示率・eCPMのShapley分解。
- 表示数・形式構成比・形式内単価の別の分解。**両分解の金額を足さない**でください。
- DAU100人で過去の表示率/eCPM/参考ARPDAUへ戻る仮定、ネイティブの実表示が増える仮定。
- Appleの公開日とGit変更日を分けた調査済みタイムライン。

長期のDAU・収益は全選択期間を対象にします。
WAU/MAUの毎日の重複除外とコホートは、大量リクエストを避けるため直近90日に限定し、画面に明示します。
月別の平均DAUをMAUと呼ばず、日別ユーザーを足した値を月間ユニークユーザーと呼びません。

AdMobは[公式の保持期間](https://support.google.com/admob/answer/16585829?hl=ja)が最大2,555日です。
GA4の標準集計は[イベント保持設定](https://support.google.com/analytics/answer/7667196?hl=ja)と同じ制限とは限りません。
プロパティ開設前・計測導入前のDAUを復元することはできません。
APIの切り捨て・しきい値・ページング・権限制限は既存の警告処理を適用します。
取得成功でデータ行がない日と、API取得失敗を区別し、0へ置換しません。

詳細なHTMLレポート・CSVをローカルへ出力する場合：

```powershell
Set-Location .\tools\admin_analytics
# APIも差分更新して作成（通常は昨日まで）
.\.venv\Scripts\python.exe -m shukatu_analytics.reporting --days 2555
# 既存DBだけを使い、ネットワーク・OAuthなしで再分析
.\.venv\Scripts\python.exe -m shukatu_analytics.reporting --offline --days 2555 --end 2026-12-08
```

出力先は`%LOCALAPPDATA%\MyShukatuAnalytics\snapshots\long_term_analysis.html`と同フォルダーのCSVです。
HTMLに外部スクリプト・画像は含めず、収益データを外部サーバーへ送信しません。
`--offline --end`では保存済みの古い期間も指定できます。DBを手動削除すると再取得できない履歴を失う場合があります。
今回の実測結果・公開日照合・制約は[長期分析の作業記録](../../docs/analytics-long-term.md)を参照してください。

## 7. 単価・CTR急落の調査

2026年5～9月と直近30日を比較する、読み取り専用の調査コマンドです。
AdMobのクリック数、GA4のセッション・エンゲージメント、版別・広告形式別集計、
コードで確認した固定画面イベントだけを追加取得します。
画面タイトル・企業名・ユーザーID・IDFA・ES等の内容は取得しません。

```powershell
Set-Location .\tools\admin_analytics
# 専用環境へ追加したMatplotlib等の依存を初回に同期する
# 既存環境でuvを使う場合
uv pip sync --python .venv/Scripts/python.exe requirements.txt
# 認証済みAPIから不足分を取得して調査レポートを作成
.\.venv\Scripts\python.exe -m shukatu_analytics.ecpm_investigation --fetch --end 2026-12-08
# 取得済みDBだけで再出力する場合（認証・ネットワーク不要）
.\.venv\Scripts\python.exe -m shukatu_analytics.ecpm_investigation --end 2026-12-08
```

出力は`%LOCALAPPDATA%\MyShukatuAnalytics\snapshots\ecpm_investigation\index.html`、
静的PNG、日次/週次/国別/版別/利用状況のCSVです。外部CDN・JavaScriptは使いません。
期間のeCPM・CTRは合計値から算出し、日別率の平均にはしません。
売上/クリックはCPCではありません。表示課金等を含む売上をクリック数で割る参考比率です。
変化点は表示数で重み付けした日次log(eCPM)の探索で、施策日・因果・有意性を証明しません。

管理画面での確認は[具体的な操作手順](../../docs/admob-ecpm-checks.md)を参照してください。
原因の切り分け、コード履歴、空表の修正は[今回の調査記録](../../docs/ecpm-investigation.md)にまとめています。
今回は下限・自動更新・ブロック・配信設定やメディエーションを変更していません。

長期HTMLの空表に関する修正：オフライン出力の開始日がDBより1日前だったため、
公開前の未取得日が全期間をpartialにしていました。公開日以降に範囲を合わせ、
品質も日ごとに判定します。正常な月の参考計算を復元し、本当に欠損・再取得失敗がある
期間や日付境界が異なる期間は引き続き保留します。確認済みフラグはfalseのままです。

## 公式API仕様（2026-12-09確認）

- [AdMob networkReport](https://developers.google.com/admob/api/reference/rest/v1/accounts.networkReport/generate)
- [AdMobアカウントのタイムゾーン・通貨](https://developers.google.com/admob/api/reference/rest/v1/accounts)
- [GA4 Data APIの指標・ディメンション・カスタム指標](https://developers.google.com/analytics/devguides/reporting/data/v1/api-schema)
- [GA4 runReportとページング](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/runReport)
- [コホート仕様](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/CohortSpec)
- [GA4のしきい値等の応答メタデータ](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/ResponseMetaData)
- [Firebaseの広告収益自動計測](https://firebase.google.com/docs/analytics/measure-ad-revenue)
