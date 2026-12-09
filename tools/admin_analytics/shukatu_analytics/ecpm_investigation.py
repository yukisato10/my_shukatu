"""Aggregate-only eCPM/CTR investigation. No changes to app or ad delivery."""

import argparse
import html
import os
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .api import AdMob, Cache, GA4, RAW, Transport, date_ranges
from .history import HistoryStore, scope_key
from .metrics import divide, export_csv, frame, select, strict_sum
from .model import SafeError
from .security import authorized_session, data_dir, load_config, outside_repo

START = date(2026, 5, 1)
EVENTS = [
    "view_home",
    "view_company_page",
    "app_start",
    "screen_view",
    "add_company",
    "save_es",
    "save_memo",
    "add_schedule",
]
SOURCES = {
    "ecpm": "https://support.google.com/admob/answer/15337570?hl=ja",
    "confirmed_click": "https://support.google.com/admob/answer/10094971?hl=ja",
    "change_history": "https://support.google.com/admob/answer/9459336?hl=ja",
    "floors": "https://support.google.com/admob/answer/3418058?hl=ja",
    "mediation": "https://developers.google.com/admob/flutter/mediation",
}


def aggregate(df, groups):
    keys = ["revenue", "impressions", "clicks", "requests", "matched"]
    if df.empty:
        return pd.DataFrame(columns=groups + keys + ["ecpm", "ctr", "match_rate", "show_rate", "observed_days"])
    result = df.groupby(groups, dropna=False)[keys].agg(strict_sum).reset_index()
    counts = df.groupby(groups)["date"].nunique().reset_index(name="observed_days")
    result = result.merge(counts, on=groups)
    for target, numerator, denominator, scale in (
        ("ecpm", "revenue", "impressions", 1000),
        ("ctr", "clicks", "impressions", 1),
        ("match_rate", "matched", "requests", 1),
        ("show_rate", "impressions", "matched", 1),
    ):
        result[target] = [divide(n, d, scale) for n, d in zip(result[numerator], result[denominator])]
    result["revenue_per_click_proxy_not_cpc"] = [divide(n, d) for n, d in zip(result.revenue, result.clicks)]
    return result


def best_split(daily, minimum_days=14):
    """Exploratory single split: weighted least squares of log daily eCPM.

    No p-value: date selected after inspecting the series; not causal identification.
    """
    data = daily.loc[(daily.ecpm > 0) & (daily.impressions > 0)].sort_values("date").copy()
    if len(data) < 2 * minimum_days:
        return None
    scores = []
    for index in range(minimum_days, len(data) - minimum_days + 1):
        error = 0
        for part in (data.iloc[:index], data.iloc[index:]):
            values = np.log(part.ecpm.to_numpy(dtype=float))
            weights = part.impressions.to_numpy(dtype=float)
            center = np.average(values, weights=weights)
            error += float(np.sum(weights * (values - center) ** 2))
        scores.append((error, index))
    _, index = min(scores)
    prior, next_part = data.iloc[:index], data.iloc[index:]
    before = divide(float(prior.revenue.sum()), float(prior.impressions.sum()), 1000)
    after = divide(float(next_part.revenue.sum()), float(next_part.impressions.sum()), 1000)
    return {
        "candidate_date": next_part.iloc[0]["date"],
        "previous_observed_date": prior.iloc[-1]["date"],
        "before_ecpm": before,
        "after_ecpm": after,
        "ratio": divide(after, before),
        "before_days": len(prior),
        "after_days": len(next_part),
        "method": "exploratory_weighted_log_split_no_causal_claim",
    }


def fetch_extra(config, store, end):
    transport = Transport(authorized_session(), Cache(data_dir() / "reports.sqlite3"))
    ga = GA4(transport, config, "iOS")
    event_filter = {
        "andGroup": {
            "expressions": ga.filter["andGroup"]["expressions"]
            + [{"filter": {"fieldName": "eventName", "inListFilter": {"values": EVENTS}}}]
        }
    }
    jobs = [
        ("admob_clicks_v1", "AdMob", AdMob(transport, config, "iOS", metrics=RAW + ("CLICKS",)).report),
        (
            "ga_usage_v1",
            "GA4",
            lambda a, b: ga.report(
                ["date"],
                ["activeUsers", "sessions", "engagedSessions", "userEngagementDuration", "screenPageViews", "newUsers"],
                date_ranges(a, b),
            ),
        ),
        (
            "ga_versions_usage_v1",
            "GA4",
            lambda a, b: ga.report(
                ["date", "appVersion"],
                ["activeUsers", "sessions", "userEngagementDuration", "screenPageViews"],
                date_ranges(a, b),
            ),
        ),
        (
            "ga_versions_money_v1",
            "GA4",
            lambda a, b: ga.report(
                ["date", "appVersion"],
                ["totalAdRevenue", "publisherAdImpressions", "publisherAdClicks"],
                date_ranges(a, b),
            ),
        ),
        (
            "ga_screen_events_v1",
            "GA4",
            lambda a, b: ga.report(
                ["date", "eventName"], ["eventCount"], date_ranges(a, b), {"dimensionFilter": event_filter}
            ),
        ),
        (
            "ga_versions_format_money_v1",
            "GA4",
            lambda a, b: ga.report(
                ["date", "appVersion", "adFormat"],
                ["totalAdRevenue", "publisherAdImpressions", "publisherAdClicks"],
                date_ranges(a, b),
            ),
        ),
    ]
    key = scope_key(config, "iOS")
    for name, source, call in jobs:
        report = store.sync(key, name, START, end, call, source)
        print(name, report.status, len(report.rows), flush=True)


def write_investigation(config, store, end, output):
    output = outside_repo(output)
    output.mkdir(parents=True, exist_ok=True)
    key = scope_key(config, "iOS")
    reports = {
        name: store.read(key, name, START, end, "AdMob" if name.startswith("admob") else "GA4")
        for name in (
            "admob_clicks_v1",
            "ga_usage_v1",
            "ga_versions_usage_v1",
            "ga_versions_money_v1",
            "ga_screen_events_v1",
            "ga_versions_format_money_v1",
        )
    }
    ads = frame(reports["admob_clicks_v1"])
    if ads.empty or "clicks" not in ads:
        raise SafeError("missing", "追加クリック集計がありません。--fetchで読み取り取得してください")
    ads["month"] = ads.date.str[:7]
    ads["week"] = pd.to_datetime(ads.date).dt.to_period("W-SUN").astype(str)
    daily = aggregate(ads, ["date", "format"])
    daily_jp = aggregate(ads.loc[ads.country == "JP"], ["date", "format"])
    weekly = aggregate(ads, ["week", "format"])
    weekly_jp = aggregate(ads.loc[ads.country == "JP"], ["week", "format"])
    monthly = aggregate(ads, ["month", "format"])
    countries = aggregate(ads, ["month", "format", "country"])
    form_totals = countries.groupby(["month", "format"])[["revenue", "impressions"]].agg(strict_sum)
    countries["impression_share"] = [
        divide(r.impressions, form_totals.loc[(r.month, r.format), "impressions"]) for r in countries.itertuples()
    ]
    countries["revenue_share"] = [
        divide(r.revenue, form_totals.loc[(r.month, r.format), "revenue"]) for r in countries.itertuples()
    ]
    candidates = []
    for region, df in (("ALL", daily), ("JP", daily_jp)):
        for form in ("banner", "app_open"):
            part = df.loc[(df.format == form) & df.date.between("2026-06-01", "2026-08-31")]
            split = best_split(part)
            if split:
                candidates.append({"region": region, "format": form, **split})
    periods = [("June", date(2026, 6, 1), date(2026, 6, 30)), ("latest30", end - timedelta(days=29), end)]
    period_rows = []
    for label, a, b in periods:
        for region, part in (("ALL", ads), ("JP", ads.loc[ads.country == "JP"])):
            result = aggregate(select(part, a, b), ["format"])
            result["period"] = label
            result["region"] = region
            period_rows.extend(result.to_dict(orient="records"))
    tables = {
        "daily_ecpm_ctr": daily,
        "daily_japan_ecpm_ctr": daily_jp,
        "weekly_ecpm_ctr": weekly,
        "weekly_japan_ecpm_ctr": weekly_jp,
        "monthly_ecpm_ctr": monthly,
        "country_mix_ctr": countries,
        "exploratory_break_dates": pd.DataFrame(candidates),
        "june_current_country_comparison": pd.DataFrame(period_rows),
    }
    window_rows = []
    windows = [
        ("2026-06-15", "2026-06-23"),
        ("2026-06-24", "2026-07-03"),
        ("2026-07-06", "2026-07-13"),
        ("2026-07-14", "2026-07-31"),
    ]
    for first, last in windows:
        window = aggregate(select(ads, date.fromisoformat(first), date.fromisoformat(last)), ["format"])
        window["start"] = first
        window["end"] = last
        window_rows.extend(window.to_dict(orient="records"))
    tables["event_window_comparisons"] = pd.DataFrame(window_rows)
    usage = frame(reports["ga_usage_v1"])
    if not usage.empty:
        usage["month"] = usage.date.str[:7]
        grouped = (
            usage.groupby("month")
            .agg(
                user_days=("dau", strict_sum),
                sessions=("sessions", strict_sum),
                engaged_sessions=("engagedSessions", strict_sum),
                engagement_seconds=("engagement_seconds", strict_sum),
                screen_views=("screenPageViews", strict_sum),
                new_users=("new_users", strict_sum),
                observed_days=("date", "nunique"),
            )
            .reset_index()
        )
        grouped["average_dau"] = grouped.user_days / grouped.observed_days
        grouped["engagement_seconds_per_user_day"] = grouped.engagement_seconds / grouped.user_days
        grouped["sessions_per_user_day"] = grouped.sessions / grouped.user_days
        usage["engagement_per_user_day"] = usage.engagement_seconds / usage.dau.replace(0, np.nan)
        grouped = grouped.merge(
            usage.groupby("month")
            .engagement_per_user_day.median()
            .reset_index(name="median_daily_engagement_per_user_day"),
            on="month",
        )
        tables["usage_monthly"] = grouped
        tables["usage_daily"] = usage
    versions = frame(reports["ga_versions_usage_v1"])
    if not versions.empty:
        versions["month"] = versions.date.str[:7]
        summary = (
            versions.groupby(["month", "app_version"])[["dau", "sessions", "engagement_seconds", "screenPageViews"]]
            .agg(strict_sum)
            .reset_index()
        )
        summary = summary.rename(columns={"dau": "version_user_days_overlap_possible"})
        tables["version_usage_monthly"] = summary
        tables["version_usage_daily"] = versions
    money = frame(reports["ga_versions_money_v1"])
    if not money.empty:
        money["month"] = money.date.str[:7]
        grouped = (
            money.groupby(["month", "app_version"])[["ga_revenue", "ga_impressions", "publisherAdClicks"]]
            .agg(strict_sum)
            .reset_index()
        )
        grouped["ga_ecpm"] = grouped.ga_revenue / grouped.ga_impressions.replace(0, np.nan) * 1000
        tables["ga_version_money_monthly"] = grouped
        tables["ga_version_money_daily"] = money
    screens = frame(reports["ga_screen_events_v1"])
    by_format = frame(reports["ga_versions_format_money_v1"])
    if not by_format.empty:
        by_format["month"] = by_format.date.str[:7]
        grouped = (
            by_format.groupby(["month", "app_version", "adFormat"])[
                ["ga_revenue", "ga_impressions", "publisherAdClicks"]
            ]
            .agg(strict_sum)
            .reset_index()
        )
        grouped["ga_ecpm"] = grouped.ga_revenue / grouped.ga_impressions.replace(0, np.nan) * 1000
        tables["ga_version_format_money_monthly"] = grouped
        tables["ga_version_format_money_daily"] = by_format
    if not screens.empty:
        screens["month"] = screens.date.str[:7]
        tables["fixed_event_counts_monthly"] = (
            screens.groupby(["month", "eventName"]).eventCount.agg(strict_sum).reset_index()
        )
        tables["fixed_event_counts_daily"] = screens
    status = pd.DataFrame(
        [
            {
                "dataset": name,
                "status": r.status,
                "rows": len(r.rows),
                "fetched_at_utc": r.fetched_at,
                "warnings": " / ".join(r.warnings),
            }
            for name, r in reports.items()
        ]
    )
    tables["source_status"] = status
    # Agg backend creates static local PNG; no remote JS/CDN/fonts or user telemetry.
    os.environ.setdefault("MPLCONFIGDIR", str(output / "matplotlib-cache"))
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.ticker as ticker

    fig, axes = plt.subplots(3, 2, figsize=(14, 11), layout="constrained")
    for col, form in enumerate(("banner", "app_open")):
        for df, label, alpha in ((daily, "All countries", 0.6), (daily_jp, "Japan", 0.9)):
            part = df.loc[(df.format == form) & df.date.between("2026-05-01", "2026-09-30")]
            calendar = pd.DataFrame({"date": pd.date_range("2026-05-01", "2026-09-30").strftime("%Y-%m-%d")})
            part = calendar.merge(part, on="date", how="left")
            axes[0, col].plot(pd.to_datetime(part.date), part.ecpm, label=label, alpha=alpha)
        part = weekly.loc[(weekly.format == form) & weekly.week.str[:10].between("2026-05-01", "2026-09-30")]
        x = pd.to_datetime(part.week.str[:10])
        axes[1, col].plot(x, part.ecpm, marker="o", label="Weighted weekly")
        axes[2, col].plot(x, part.ctr, marker="o", color="darkorange")
        axes[2, col].yaxis.set_major_formatter(ticker.PercentFormatter(1))
        axes[0, col].set_title(form + " daily eCPM")
        axes[0, col].set_ylabel("JPY / 1000 impressions")
        axes[1, col].set_title(form + " weekly eCPM")
        axes[2, col].set_title(form + " weekly CTR")
        for row in range(3):
            axes[row, col].grid(alpha=0.2)
            axes[row, col].tick_params(axis="x", rotation=25)
            axes[row, col].axvline(pd.Timestamp("2026-06-24"), color="grey", linestyle=":", alpha=0.7)
            axes[row, col].axvline(pd.Timestamp("2026-07-06"), color="grey", linestyle=":", alpha=0.7)
            axes[row, col].axvline(pd.Timestamp("2026-07-14"), color="grey", linestyle=":", alpha=0.7)
        axes[0, col].legend()
        axes[1, col].legend()
    fig.savefig(output / "ecpm_ctr_trends.png", dpi=140)
    plt.close(fig)
    parts = [
        "<!doctype html><html lang='ja'><meta charset='utf-8'><title>単価急落の調査</title>",
        "<style>body{font-family:system-ui;margin:30px;line-height:1.7;color:#202c38}section{overflow:auto}td,th{padding:6px;border:1px solid #ddd;white-space:nowrap}table{border-collapse:collapse;font-size:13px}img{max-width:100%}.note{background:#fff4d6;padding:15px}</style>",
        f"<h1>単価急落の調査</h1><p>iOS / JPY / 観測 {START}～{end}。日別・週別の中心は2026年5～9月。</p>",
        "<p class='note'>推定集計値。開発データ除外・連携確認フラグは未確認のまま。変化点は探索候補で因果を特定しません。Googleの制限・確認クリック・入札下限等の適用履歴はAPI集計では確認できません。</p>",
        "<h2>主要な観測と解釈</h2><p>起動時広告は6/24前後から、バナーは7/6以降に段階的な低下が見られます。2形式が同じ日に一斉に急落したとは扱いません。日本限定でも低下するため、海外比率だけでは説明できません。</p>",
        "<p>起動時広告のCTRは6/8～14の15.07%から6/22～28の1.63%へ低下。クリック減少とeCPM減少が同時に見られますが、無効クリックや確認クリック適用を証明するものではありません。管理画面で確認してください。</p>",
        "<p>収益/クリックはCPCではなく、CPM等を含む合計収益をクリック数で割った参考比率です。CTRが高かった状態を再現することを目標にせず、意図した操作・有効な表示を優先します。</p>",
        "<p>1.0.8公開前から起動時単価低下が始まり、同じ旧バージョン内でも単価が低下しています。バージョン構成の変化やSDK更新だけで原因を説明できません。5～9月のSDK解決版は5.3.1です。直接のATT要求・IDFA読取コードの変更は見つかりません。UMPと追跡許可の説明文追加は未配布のフェーズ2で、当時の端末別ATT状態は不明です。</p>",
        "<h2>利用状況と計測の限界</h2><p>期間ユーザーや版別ユーザーは重複し得ます。版別の延べユーザーをDAUやMAUとして足しません。利用画面はコードに固定されたイベント名の件数のみ。画面タイトル・企業名・個人データは取得していません。ニュース滞在・スクロール深度・全画面別の滞在は未計測です。</p>",
        "<h2>無効トラフィックにつながり得る実装の候補</h2><ul><li>旧版の取得待ち後の起動時広告表示は、操作開始後の割り込みを起こし得る。</li><li>旧版ではバナー付近の操作部・キーボードとの距離や、非表示タブでの取得を十分管理していなかった。</li><li>旧版debugでも本番IDを使え、公開前の本番ID実績が存在する。自己クリックがあったかは不明。</li></ul><p>コード上のリスクであり、Googleの無効トラフィック判定や実際の違反の証拠ではありません。広告をクリックして検証しないでください。フェーズ2はコード上で対策済みですがiOS実機・配布後の効果は未確認です。</p>",
        "<h2>収益最適化とメディエーション</h2><p>最優先は確認クリック・配信制限・価格下限/ブロック変更の照合です。下限の引上げでeCPMだけ上がっても、マッチ率・表示・ARPDAU低下なら改善ではありません。既存設定を記録した後、Google最適化等を一度に1条件で比較する案を検討します。今回は変更しません。</p><p>問題のない有効トラフィックを確認できた後、iOSバナー対応の入札ソース1社から小さくA/B比較する案が候補です。起動時広告の対応はネットワークごとに異なり、バナー対応をそのまま流用できません。SDKサイズ、起動時間、UMP/ATT、クラッシュ、継続率を併せて検証します。増収率を事前に保証せず、実装・アカウント設定は行いません。</p>",
        "<img src='ecpm_ctr_trends.png' alt='eCPM and CTR trends'>",
    ]
    for name, table in tables.items():
        export = table.copy()
        export["currency"] = "JPY"
        export["production_data_verified"] = config.get("production_data_verified", False)
        (output / (name + ".csv")).write_bytes(export_csv(export))
        display = table.astype(object).where(pd.notna(table), "—")
        parts.append(
            f"<section><h2>{html.escape(name)}</h2><a href='{name}.csv'>CSV</a>"
            + display.to_html(index=False, escape=True)
            + "</section>"
        )
    parts.append(
        "<h2>公式資料</h2><ul>"
        + "".join(f"<li><a href='{url}'>{name}</a></li>" for name, url in SOURCES.items())
        + "</ul></html>"
    )
    target = output / "index.html"
    target.write_text("\n".join(parts), encoding="utf-8")
    return target, tables


def main():
    parser = argparse.ArgumentParser(description="Read-only aggregate eCPM investigation")
    parser.add_argument("--end", type=date.fromisoformat, default=date(2026, 12, 8))
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    try:
        config = load_config()
        store = HistoryStore(data_dir() / "history.sqlite3")
        if args.fetch:
            fetch_extra(config, store, args.end)
        target, tables = write_investigation(config, store, args.end, data_dir() / "snapshots" / "ecpm_investigation")
        print("Local report:", target)
        print("Exploratory dates:", tables["exploratory_break_dates"].to_json(orient="records"))
    except SafeError as exc:
        print(exc.code)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
