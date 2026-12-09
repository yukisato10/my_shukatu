"""Public App Store dates and local Git evidence, checked 2026-12-09.

Store version dates do not identify the exact Git commit or build binary.
"""

STORE_URL = "https://apps.apple.com/jp/app/id6760533552"
STORE_RELEASES = [
    {"version": "1.0.0", "store_release_jst": "2026-03-22 16:00", "notes": "初回公開（Apple Lookup）"},
    {"version": "1.0.1", "store_release_jst": "2026-04-03 01:59", "notes": "Apple公開履歴"},
    {"version": "1.0.2", "store_release_jst": "2026-04-07 07:37", "notes": "Apple公開履歴"},
    {"version": "1.0.3", "store_release_jst": "2026-04-18 01:55", "notes": "Apple公開履歴"},
    {"version": "1.0.4", "store_release_jst": "2026-04-25 02:20", "notes": "GA4初観測は4/24。公開前の実行も含まれ得る"},
    {"version": "1.0.5", "store_release_jst": "2026-05-10 15:29", "notes": "起動時広告初観測5/10"},
    {
        "version": "1.0.6",
        "store_release_jst": "2026-05-15 07:44",
        "notes": "ニュース・サービス等。ネイティブ初観測5/13は公開前",
    },
    {
        "version": "1.0.7",
        "store_release_jst": "2026-06-13 06:06",
        "notes": "広告取得間隔のGit変更候補あり。配布バイナリとの対応は未確定",
    },
    {
        "version": "1.0.8",
        "store_release_jst": "2026-07-09 00:42",
        "notes": "現行ストア版。7/15の同版番号Git変更を含むとは断定不可",
    },
]
CODE_CHANGES = [
    {
        "commit": "a099289",
        "git_date_jst": "2026-03-13",
        "change": "初期コード。起動時広告24h間隔。SDK解決版5.3.1",
        "store_mapping": "ビルド対応未確認",
    },
    {
        "commit": "62d73be",
        "git_date_jst": "2026-04-24",
        "change": "Firebase Analytics導入、version 1.0.4+22",
        "store_mapping": "1.0.4公開4/25。GA4初観測4/24",
    },
    {
        "commit": "33bf255",
        "git_date_jst": "2026-05-10",
        "change": "広告有効化候補・起動時広告12h、iOS最低OS15",
        "store_mapping": "1.0.5公開5/10。正確なビルド対応未確認",
    },
    {
        "commit": "0992efb",
        "git_date_jst": "2026-05-13",
        "change": "IndexedStack化、起動時広告6h、起動後のSDK/通知初期化",
        "store_mapping": "1.0.6公開5/15前",
    },
    {
        "commit": "eaf23c2",
        "git_date_jst": "2026-05-13",
        "change": "ニュース3件ごとにNativeAdWidget、initStateで取得、120pt枠・XIB factory追加",
        "store_mapping": "ネイティブ初観測5/13。1.0.6公開5/15",
    },
    {
        "commit": "bc69924 / 6d5ec8c",
        "git_date_jst": "2026-05-15",
        "change": "ニュースカード・ダイアログ変更、挿入間隔3→4→3件",
        "store_mapping": "同日1.0.6公開。各中間コミット配布は不明",
    },
    {
        "commit": "b042de4",
        "git_date_jst": "2026-06-12",
        "change": "起動時広告6→3h。SDK解決版5.3.1を維持",
        "store_mapping": "1.0.7公開6/13。ビルド対応未確定",
    },
    {
        "commit": "2f8341c / 16eeb1d",
        "git_date_jst": "2026-07-07 / 07-08",
        "change": "起動時キャッシュ4→2h。間隔3h",
        "store_mapping": "1.0.8公開7/9前。バイナリ対応未確定",
    },
    {
        "commit": "c766eda / 1959a5c",
        "git_date_jst": "2026-07-15",
        "change": "間隔3→5→6h、キャッシュ2→4h",
        "store_mapping": "公開済み1.0.8の公開日より後。既存ユーザーへの適用は確認できない",
    },
    {
        "commit": "83b4f64",
        "git_date_jst": "2026-12-09",
        "change": "フェーズ2：SDK6.0.0、UMP、表示可否・期限・再試行・診断、6h間隔",
        "store_mapping": "未配布。収益増減の因果効果は未計測",
    },
]
