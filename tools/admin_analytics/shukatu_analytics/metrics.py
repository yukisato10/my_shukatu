import calendar
import csv
import io
import math
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from .model import days
from .timezones import same_day_boundaries


def divide(numerator, denominator, scale=1):
    if numerator is None or denominator is None or pd.isna(numerator) or pd.isna(denominator) or denominator <= 0:
        return None
    return numerator / denominator * scale


def frame(report):
    return pd.DataFrame(report.rows)


def select(df, start, end):
    if df.empty or "date" not in df:
        return df.copy()
    return df.loc[df["date"].between(str(start), str(end))].copy()


def strict_sum(series):
    return None if len(series) == 0 or series.isna().any() else float(series.sum())


def ad_totals(df, groups=None):
    keys = ["revenue", "requests", "matched", "impressions"]
    if df.empty:
        return pd.DataFrame(columns=(groups or []) + keys + ["ecpm", "match_rate", "show_rate", "days"])
    if groups:
        result = df.groupby(groups, dropna=False)[keys].agg(strict_sum).reset_index()
        counts = df.groupby(groups, dropna=False)["date"].nunique().reset_index(name="days")
        result = result.merge(counts, on=groups)
    else:
        result = pd.DataFrame([{**{key: strict_sum(df[key]) for key in keys}, "days": df["date"].nunique()}])
    result["ecpm"] = [divide(r, i, 1000) for r, i in zip(result["revenue"], result["impressions"])]
    result["match_rate"] = [divide(m, r) for m, r in zip(result["matched"], result["requests"])]
    result["show_rate"] = [divide(i, m) for i, m in zip(result["impressions"], result["matched"])]
    return result


def calendar_rows(df, start, end, value_columns):
    calendar_df = pd.DataFrame({"date": pd.Series([str(d) for d in days(start, end)], dtype="object")})
    if df.empty:
        for col in value_columns:
            calendar_df[col] = None
        calendar_df["status"] = "missing"
        return calendar_df
    merged = calendar_df.merge(df, on="date", how="left", indicator=True)
    merged["status"] = merged["_merge"].map({"both": "ok", "left_only": "missing", "right_only": "missing"}).astype(str)
    return merged.drop(columns="_merge")


def daily_kpis(bundle, start, end):
    ad_report = bundle.reports["admob"]
    ga_report = bundle.reports["ga_daily"]
    ad = ad_totals(select(frame(ad_report), start, end), ["date"])
    ad = calendar_rows(
        ad, start, end, ["revenue", "requests", "matched", "impressions", "ecpm", "match_rate", "show_rate"]
    )
    ga = select(frame(ga_report), start, end)
    if ga.empty:
        ga = pd.DataFrame(columns=["date", "dau", "new_users", "engagement_seconds"])
    combined = ad.merge(ga, on="date", how="left")
    combined["arpdau"] = None
    combined["impressions_per_dau"] = None
    combined["arpdau_source"] = "not_comparable"
    verified = bundle.config.get("production_data_verified", False)
    zones_equal = same_day_boundaries(
        ad_report.metadata.get("timezone"), ga_report.metadata.get("timeZone"), start, end
    )
    currency_equal = ad_report.metadata.get("currency") == bundle.config["currency"]
    if verified and zones_equal and currency_equal and ad_report.status == ga_report.status == "ok":
        combined["arpdau"] = [divide(r, u) for r, u in zip(combined["revenue"], combined["dau"])]
        combined["impressions_per_dau"] = [divide(i, u) for i, u in zip(combined["impressions"], combined["dau"])]
        combined["arpdau_source"] = "AdMob / GA4 (same timezone)"
    else:
        monetization = bundle.reports["ga_monetization"]
        linked = bundle.config.get("ga4_revenue_link_verified", False)
        money = select(frame(monetization), start, end)
        metadata_valid = (
            same_day_boundaries(ga_report.metadata.get("timeZone"), bundle.config["expected_ga4_timezone"], start, end)
            and same_day_boundaries(
                monetization.metadata.get("timeZone"), ga_report.metadata.get("timeZone"), start, end
            )
            and monetization.metadata.get("currencyCode") == bundle.config["currency"]
        )
        if (
            verified
            and linked
            and metadata_valid
            and monetization.status == ga_report.status == "ok"
            and not money.empty
        ):
            combined = combined.merge(money, on="date", how="left")
            combined["arpdau"] = [divide(r, u) for r, u in zip(combined["ga_revenue"], combined["dau"])]
            combined["impressions_per_dau"] = [
                divide(i, u) for i, u in zip(combined["ga_impressions"], combined["dau"])
            ]
            combined["arpdau_source"] = "GA4 linked revenue / GA4 (AdMob daily boundary differs or unavailable)"
    combined["average_engagement_seconds"] = [
        divide(s, u) for s, u in zip(combined["engagement_seconds"], combined["dau"])
    ]
    combined["admob_report_status"] = ad_report.status
    combined["ga4_report_status"] = ga_report.status
    combined["ga4_day_status"] = combined["dau"].map(lambda value: "missing" if pd.isna(value) else "ok")
    combined["admob_fetched_at_utc"] = ad_report.fetched_at
    combined["ga4_fetched_at_utc"] = ga_report.fetched_at
    combined["ga4_monetization_status"] = bundle.reports["ga_monetization"].status
    combined["ga4_monetization_fetched_at_utc"] = bundle.reports["ga_monetization"].fetched_at
    combined["arpdau_status"] = [
        "ok"
        if value is not None and not pd.isna(value)
        else "unverified"
        if not verified
        else ga_report.status
        if ga_report.status != "ok"
        else "not_comparable"
        if source == "not_comparable"
        else "undefined_denominator"
        if dau == 0
        else "missing"
        for value, source, dau in zip(combined["arpdau"], combined["arpdau_source"], combined["dau"])
    ]
    return combined


def measured_arpdau(bundle, start, end):
    zone = bundle.config["expected_ga4_timezone"]
    closed_end = min(end, datetime.now(ZoneInfo(zone)).date() - timedelta(days=1))
    if closed_end < start:
        return None, "確定した過去日がありません。本日だけでは実測基準を算出しません"
    df = daily_kpis(bundle, start, closed_end)
    if df.empty or df["arpdau"].isna().any() or df["dau"].isna().any() or df["status"].ne("ok").any():
        return None, "欠損・取得制限・対象/日付境界/本番データ未確認のため基準を算出できません"
    # Sum revenue / sum DAU = weighted ARPDAU per user-day, never period unique users.
    value = divide(float((df["arpdau"] * df["dau"]).sum()), strict_sum(df["dau"]))
    return value, str(df["arpdau_source"].iloc[0]) + f" / {start}～{closed_end} / {int(df['dau'].sum())} user-days"


def month_projection(bundle):
    report = bundle.reports["admob"]
    today = datetime.now(ZoneInfo(report.metadata.get("timezone", bundle.config["expected_admob_timezone"]))).date()
    start, closed = today.replace(day=1), today - timedelta(days=1)
    daily = ad_totals(select(frame(report), start, today), ["date"])
    recorded = strict_sum(daily["revenue"]) if not daily.empty else None
    closed_rows = calendar_rows(select(daily, start, closed), start, closed, ["revenue"])
    complete = not closed_rows.empty and closed_rows["status"].eq("ok").all() and closed_rows["revenue"].notna().all()
    forecast = None
    if complete and report.status == "ok":
        forecast = (
            float(closed_rows["revenue"].sum()) / len(closed_rows) * calendar.monthrange(today.year, today.month)[1]
        )
    return recorded, forecast, complete


def simulation(arpdau, monthly_days=30):
    if arpdau is None or arpdau < 0:
        return pd.DataFrame()
    return pd.DataFrame(
        [
            {"DAU_scenario": n, "monthly_scenario": n * arpdau * monthly_days, "annual_scenario": n * arpdau * 365}
            for n in (100, 500, 1000, 5000, 10000)
        ]
    )


def funnel_arpdau(requests_per_dau, match_rate, show_rate, ecpm):
    return requests_per_dau * match_rate * show_rate * ecpm / 1000


def sanitize_diagnostics(rows):
    actions = {
        "loadAttempt",
        "request",
        "loaded",
        "loadFailed",
        "impression",
        "opportunity",
        "skipped",
        "expired",
        "showFailed",
        "refreshLoaded",
        "refreshFailed",
    }
    formats = {"banner", "native", "appOpen"}
    placements = {"home", "companies", "companyForm", "profile", "news", "appResume", "unspecified"}
    reasons = {
        "consent",
        "hidden",
        "notReady",
        "cooldown",
        "busy",
        "unsafeScreen",
        "historyUnavailable",
        "exhausted",
        "(not set)",
        "",
    }
    clean = []
    for raw in rows:
        row = {k.removeprefix("customEvent:"): v for k, v in raw.items()}
        if (
            row.get("action") not in actions
            or row.get("ad_format") not in formats
            or row.get("placement") not in placements
        ):
            continue
        if row.get("reason", "") not in reasons:
            continue
        # Retain only known, nonidentifying aggregate columns. Never arbitrary parameters.
        output = {k: row[k] for k in ("date", "action", "ad_format", "placement", "reason", "eventCount") if k in row}
        output["platform"] = row.get("platform") if row.get("platform") in ("Android", "iOS") else "unknown"
        country = str(row.get("country", ""))
        output["country"] = country if len(country) == 2 and country.isalpha() else "unknown"
        code = str(row.get("error_code", ""))
        output["error_code"] = int(code) if code.lstrip("-").isdigit() and len(code) <= 5 else None
        for source, dest in (("latency_ms", "latency_sum_ms"), ("countCustomEvent:latency_ms", "latency_count")):
            output[dest] = row.get(source)
        clean.append(output)
    return clean, len(rows) - len(clean)


def diagnostic_summary(df):
    if df.empty:
        return pd.DataFrame()
    rows = []
    for (form, placement), group in df.groupby(["ad_format", "placement"]):
        counts = group.groupby("action")["eventCount"].sum()
        failed = counts.get("loadFailed")
        requests = counts.get("request")
        loaded = counts.get("loaded")
        resolved = (failed + loaded) if failed is not None and loaded is not None else None
        elapsed = group.loc[group["action"].isin(["loaded", "loadFailed"])]
        latency = divide(strict_sum(elapsed["latency_sum_ms"]), strict_sum(elapsed["latency_count"]))
        rows.append(
            {
                "ad_format": form,
                "placement": placement,
                "explicit_requests": requests,
                "loaded": loaded,
                "load_failed_including_preparation": failed,
                "failure_fraction_of_resolved": divide(failed, resolved),
                "diagnostic_impressions": counts.get("impression"),
                "refresh_failed": counts.get("refreshFailed"),
                "average_load_ms": latency,
            }
        )
    return pd.DataFrame(rows)


def candidate_insights(current, previous, verified=True):
    if not verified:
        return pd.DataFrame(
            [{"判定": "保留", "根拠": "本番対象の未確認・期間の欠損・API集計制限・暫定日のいずれかがあります"}]
        )
    now = ad_totals(current, ["ad_unit", "format", "platform"])
    old = ad_totals(previous, ["ad_unit", "format", "platform"])
    output = []
    for _, row in now.iterrows():
        label = f"{row['ad_unit']} / {row['format']} / {row['platform']}"
        if (
            row["days"] < 7
            or row["days"] != current["date"].nunique()
            or pd.isna(row["requests"])
            or row["requests"] < 500
            or pd.isna(row["impressions"])
            or row["impressions"] < 1000
        ):
            output.append(
                {
                    "対象": label,
                    "判定": "保留",
                    "根拠": "7日・500リクエスト・1000表示に満たない、または欠損（調整可能な探索用基準）",
                }
            )
            continue
        baseline = old.loc[
            (old["ad_unit"] == row["ad_unit"]) & (old["format"] == row["format"]) & (old["platform"] == row["platform"])
        ]
        peers = now.loc[
            (now["format"] == row["format"])
            & (now["platform"] == row["platform"])
            & (now["ad_unit"] != row["ad_unit"])
            & (now["impressions"] >= 1000)
            & (now["days"] >= 7)
        ]
        baseline_valid = (
            not baseline.empty
            and baseline.iloc[0]["days"] >= 7
            and baseline.iloc[0]["days"] == previous["date"].nunique()
            and baseline.iloc[0]["impressions"] >= 1000
            and baseline.iloc[0]["requests"] >= 500
        )
        if not baseline_valid and peers.empty:
            output.append({"対象": label, "判定": "保留", "根拠": "十分な過去実績・同形式同OSの比較対象がありません"})
            continue
        signals = []
        for metric in ("match_rate", "show_rate", "ecpm"):
            if pd.isna(row[metric]):
                continue
            if baseline_valid:
                before = baseline.iloc[0][metric]
                if before and not pd.isna(before):
                    relative = row[metric] / before
                    if metric == "ecpm":
                        significant = relative < 0.8  # Descriptive candidate, no statistical significance claim.
                    else:
                        denominator = "requests" if metric == "match_rate" else "matched"
                        n1, n0 = row[denominator], baseline.iloc[0][denominator]
                        se = (
                            math.sqrt(max(0, row[metric] * (1 - row[metric]) / n1 + before * (1 - before) / n0))
                            if n1 and n0
                            else float("inf")
                        )
                        significant = relative < 0.9 and before - row[metric] > 1.96 * se
                    if significant:
                        signals.append(f"{metric}: 同じ枠の直前同日数比{relative:.0%}")
            if not peers.empty:
                median = peers[metric].median()
                if median > 0 and row[metric] < median * 0.8:
                    signals.append(f"{metric}: 同形式・同OSの他枠中央値比{row[metric] / median:.0%}")
        output.append(
            {
                "対象": label,
                "判定": "確認候補" if signals else "顕著な低下の根拠なし",
                "根拠": " / ".join(signals)
                if signals
                else "比較可能な過去・同形式の差を確認。eCPMは国構成や季節性も確認",
            }
        )
    return pd.DataFrame(output)


def export_csv(df, report=None, demo=False):
    output = df.copy()
    if report:
        output["source"] = report.source
        output["report_status"] = report.status
        output["fetched_at_utc"] = report.fetched_at
        output["timezone"] = report.metadata.get("timezone", report.metadata.get("timeZone", "unknown"))
        output["currency"] = report.metadata.get("currency", report.metadata.get("currencyCode", "not_applicable"))
    output["demo"] = demo
    # Spreadsheet formula injection protection, without converting numeric negatives to text.
    for col in output.select_dtypes(include=["object", "string"]).columns:
        output[col] = output[col].map(
            lambda v: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else v
        )
    buffer = io.StringIO()
    output.to_csv(buffer, index=False, na_rep="", quoting=csv.QUOTE_MINIMAL)
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")
