"""Offline HTML/CSV evidence export. Files are restricted to outside the repository."""

import argparse
import html
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from .api import collect
from .history import HistoryStore, MAX_DAYS, scope_key
from .longitudinal import (
    compare_formats,
    native_visibility_scenarios,
    factor_attribution,
    format_mix_attribution,
    format_periods,
    period_table,
    recovery_scenarios,
    summarize,
    top_months,
)
from .metrics import ad_totals, export_csv, frame, select, strict_sum
from .model import Bundle, SafeError
from .security import data_dir, load_config, outside_repo
from .timeline import CODE_CHANGES, STORE_RELEASES, STORE_URL


def write_report(bundle, start, end, output):
    output = outside_repo(output)
    output.mkdir(parents=True, exist_ok=True)
    release = date.fromisoformat(bundle.config.get("public_release_date", str(start)))
    start = max(start, release)
    monthly = period_table(bundle, start, end)
    yearly = period_table(bundle, start, end, "year")
    income = top_months(monthly)
    current_start = end - timedelta(days=29)
    current = summarize(bundle, current_start, end, "latest30")
    periods = [
        (r["period"], date.fromisoformat(r["start"]), date.fromisoformat(r["end"]))
        for r in income.to_dict(orient="records")
    ]
    periods.append(("latest30", current_start, end))
    tables = {
        "monthly_all": monthly,
        "yearly_all": yearly,
        "top5_current": pd.DataFrame(income.to_dict(orient="records") + [current]),
        "top5_efficiency": top_months(monthly, "reference_arpdau"),
        "formats_monthly_all": format_periods(bundle, start, end),
        "historical_current_formats": compare_formats(bundle, periods),
        "recovery_scenarios": recovery_scenarios(current, income),
        "store_releases": pd.DataFrame(STORE_RELEASES),
        "code_changes": pd.DataFrame(CODE_CHANGES),
    }
    tables["native_visibility_scenarios"] = native_visibility_scenarios(
        bundle, current_start, end, tables["formats_monthly_all"]
    )
    if not income.empty:
        peak = income.iloc[0].to_dict()
        tables["factor_decomposition"] = factor_attribution(peak, current)
        a, b = date.fromisoformat(peak["start"]), date.fromisoformat(peak["end"])
        tables["format_mix_decomposition"] = (
            format_mix_attribution(
                ad_totals(select(frame(bundle.reports["admob"]), a, b), ["format"]),
                ad_totals(select(frame(bundle.reports["admob"]), current_start, end), ["format"]),
                peak["calendar_days"],
                30,
            )
            if peak["coverage_status"] == current["coverage_status"] == "complete_rows"
            else pd.DataFrame()
        )
    native = select(frame(bundle.reports["admob"]), start, end)
    if not native.empty:
        native = native.loc[native["format"] == "native"].copy()
        if not native.empty:
            native["week"] = pd.to_datetime(native["date"]).dt.to_period("W-SUN").astype(str)
            tables["native_weekly"] = ad_totals(native, ["week"])
    status = pd.DataFrame(
        [
            {
                "source": n,
                "status": r.status,
                "fetched_at_utc": r.fetched_at,
                "timezone": r.metadata.get("timezone", r.metadata.get("timeZone")),
                "warnings": " / ".join(r.warnings),
            }
            for n, r in bundle.reports.items()
        ]
    )
    tables["data_status"] = status
    format_months = tables["formats_monthly_all"]
    first_native = (
        format_months.loc[format_months["format"] == "native"].head(3) if not format_months.empty else pd.DataFrame()
    )
    native_summary = "、".join(f"{r.period}: {r.show_rate:.2%}" for r in first_native.itertuples())
    peak_label = str(income.iloc[0]["period"]) if not income.empty else "データ不足"
    parts = [
        "<!doctype html><html lang='ja'><meta charset='utf-8'><title>広告収益の長期分析</title>",
        "<style>body{font-family:system-ui,sans-serif;margin:32px;color:#20242b;line-height:1.7}section{overflow:auto;margin:28px 0}table{border-collapse:collapse;font-size:13px;white-space:nowrap}td,th{padding:7px;border:1px solid #ddd;text-align:right}th{background:#eef4f8}h1,h2{color:#184d61}.note{padding:16px;background:#fff4d6}a{color:#135d8c}</style>",
        f"<h1>広告収益の長期分析</h1><p>対象 {start}～{end} / {html.escape(bundle.config['currency'])} / iOSのみ</p>",
        "<p class='note'>推定収益・集計データによる参考分析です。開発トラフィック除外と連携確認は未完了のため、ARPDAU・ユーザー別指標は参考計算です。欠損は空欄で0埋めしていません。確定利益・因果効果・増収保証ではありません。</p>",
        "<h2>判断の要点</h2><ul><li>収益が多い月と効率が良い月を別表で確認します。データ行なし日がある月は、小計と欠測を表示し、月平均収益・ARPDAUを保留します。</li>",
        f"<li>取得済み収益の最多月: {html.escape(peak_label)}。現在との差はDAU・1人あたりのリクエスト・単価・表示率に分解します。金額の算術的な説明であり、原因の証明ではありません。</li>",
        f"<li>選択期間で最初のネイティブ月別表示率: {html.escape(native_summary)}。機能の公開前の初観測には開発実行が混じる可能性があるため、公開履歴とも照合してください。</li>",
        "<li>減収の規模はバナー・起動時広告の単価と表示数を優先して確認します。ネイティブはリクエスト削減で表示率だけが改善しても増収にはなりません。</li></ul>",
        "<h2>コード変更と公開日の照合</h2><p>5/13のIndexedStack・表示判定なしの取得、ニュース内ネイティブ導入は非表示取得の候補です。ただし、ネイティブ実装は5/13以降フェーズ2までほぼ同じで、単一のコミットが6月・7月の低下を発生させたとは特定できません。SDK解決版5.3.1、主要広告ユニットIDもこの間維持されています。</p>",
        "<p>公開1.0.8は7/9。7/15の同じ版番号の変更は公開後なので、ストア版に含まれると扱いません。公開前Gitでは3h間隔・2hキャッシュ、現在のフェーズ2は6h・4hです。配布バイナリとの対応が未確定で、実配布からの頻度維持を断定できません。</p>",
        "<h2>フェーズ2の対策と残る課題</h2><p>コード上は、同意管理、非表示・画面外リクエスト抑制、再試行、期限切れ破棄、遅延した起動時広告の見送り、重複防止、通知初期化の分離、ネイティブ必須要素・診断を整備済みです。未配布のため効果は未計測です。</p>",
        "<p>残る課題は、広告診断のカスタム定義・配布後計測、実機でのネイティブの視認・表示確認、ニュース閲覧/スクロール深度と表示機会の把握、同意・ATT・配信制限・広告市場による単価変動の切り分けです。広告頻度や配置の変更はまだ実施しません。</p>",
        "<h2>季節性の限界</h2><p>観測は2026年のみで同じ月の前年比較ができません。就活時期と広告市場の季節性をそれぞれ何円と識別するための対照データがありません。0円とは扱わず、識別不能とします。形式内eCPMには国・ユーザー構成・同意・市況等が混在します。</p>",
        "<h2>優先順位と期待値の扱い</h2><ol><li>診断定義と本番データ除外を確認し、フェーズ2を実機検証する。現段階では配布しない。</li><li>バナー/起動時広告の単価低下・表示機会と、ネイティブの表示不成立を診断する。</li><li>頻度を増やさず、見える機会での表示成功を検証。配布後はARPDAU・表示/人日・継続率で比較する。</li></ol>",
        "<p>過去回復表はDAU100人・月30日の機械的シナリオです。フェーズ2単体・配置最適化単体の増収額は未識別のため提示しません。特定の改善額を期待値として保証せず、現在水準を基準に段階検証します。</p>",
    ]
    for name, table in tables.items():
        export = table.copy()
        export["currency"] = bundle.config["currency"]
        export["production_data_verified"] = bundle.config.get("production_data_verified", False)
        (output / (name + ".csv")).write_bytes(export_csv(export))
        parts.append(f"<section><h2>{html.escape(name)}</h2><a href='{name}.csv'>CSV</a>")
        table = table.astype(object).where(pd.notna(table), "\u2014")
        if table.empty:
            parts.append("<p>Not calculated: see data_status and coverage_status; missing values are not zero.</p>")
        parts.append(table.to_html(index=False, escape=True, na_rep="—", float_format=lambda v: f"{v:,.4f}"))
        parts.append("</section>")
    total = strict_sum(monthly["revenue"]) if not monthly.empty else None
    parts.append(f"<p>公開後の取得済み収益累計（欠測を含む小計）: {total:,.2f}</p>" if total is not None else "")
    parts.append(
        f"<p>公式資料: <a href='{STORE_URL}'>Apple公開履歴</a> / <a href='https://support.google.com/admob/answer/16585829'>AdMob保持期間</a> / <a href='https://support.google.com/analytics/answer/7667196'>GA4保持期間</a></p></html>"
    )
    target = output / "long_term_analysis.html"
    target.write_text("\n".join(parts), encoding="utf-8")
    return target


def main():
    parser = argparse.ArgumentParser(description="Local long-term aggregate report")
    parser.add_argument("--days", type=int, default=MAX_DAYS)
    parser.add_argument(
        "--end", type=date.fromisoformat, default=datetime.now(ZoneInfo("Asia/Tokyo")).date() - timedelta(days=1)
    )
    parser.add_argument("--offline", action="store_true", help="Read durable history only; no OAuth or API access")
    args = parser.parse_args()
    if not 1 <= args.days <= MAX_DAYS:
        parser.error("days must be 1..2555")
    try:
        config = load_config()
        platform = "iOS"
        start = args.end - timedelta(days=args.days - 1)
        if config.get("public_release_date"):
            start = max(start, date.fromisoformat(config["public_release_date"]))
        floor = datetime.now(ZoneInfo("Asia/Tokyo")).date() - timedelta(days=MAX_DAYS - 1)
        if not args.offline:
            start = max(start, floor)
        if args.offline:
            store = HistoryStore(data_dir() / "history.sqlite3")
            scope = scope_key(config, platform)
            bundle = Bundle(
                {
                    name: store.read(scope, name, start, args.end, source)
                    for name, source in (("admob", "AdMob"), ("ga_daily", "GA4"))
                },
                config,
            )
        else:
            bundle = collect(config, start, args.end, platform=platform)
        target = write_report(bundle, start, args.end, data_dir() / "snapshots")
        print("Local aggregate HTML/CSV report written:", target)
    except SafeError as exc:
        print(exc.code)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
