"""Long-term aggregate comparisons. Arithmetic attribution is not causal evidence."""

import itertools
import math
from datetime import date

import pandas as pd

from .metrics import ad_totals, divide, frame, select, strict_sum
from .timezones import same_day_boundaries
from .history import period_source_status


def summarize(bundle, start, end, label):
    ad_report, ga_report = bundle.reports["admob"], bundle.reports["ga_daily"]
    ads = select(frame(ad_report), start, end)
    users = select(frame(ga_report), start, end)
    totals = ad_totals(ads)
    result = {
        "period": label,
        "start": str(start),
        "end": str(end),
        "calendar_days": (end - start).days + 1,
        "ad_days": int(ads["date"].nunique()) if not ads.empty else 0,
        "ga_days": int(users["date"].nunique()) if not users.empty else 0,
    }
    result.update(
        totals.iloc[0].to_dict()
        if not totals.empty
        else {key: None for key in ("revenue", "requests", "matched", "impressions", "ecpm", "match_rate", "show_rate")}
    )
    complete = result["ad_days"] == result["ga_days"] == result["calendar_days"]
    ad_complete = result["ad_days"] == result["calendar_days"]
    ad_status = period_source_status(ad_report, start, end)
    ga_status = period_source_status(ga_report, start, end)
    result["admob_report_status"] = ad_status
    result["ga4_report_status"] = ga_status
    healthy = ad_status == ga_status == "ok"
    result["coverage_status"] = "complete_rows" if complete else "incomplete_rows"
    if ad_status not in ("ok", "missing") or ga_status not in ("ok", "missing"):
        result["coverage_status"] = "partial_api_data"
    result["mean_daily_revenue"] = divide(result.get("revenue"), result["calendar_days"]) if ad_complete else None
    result["observed_daily_revenue"] = divide(result.get("revenue"), result["ad_days"])
    user_days = strict_sum(users["dau"]) if not users.empty else None
    result["user_days"] = user_days
    result["average_dau"] = (
        divide(user_days, result["calendar_days"]) if result["ga_days"] == result["calendar_days"] else None
    )
    zones_match = same_day_boundaries(
        ad_report.metadata.get("timezone"), ga_report.metadata.get("timeZone"), start, end
    )
    comparable = complete and zones_match and healthy
    result["reference_arpdau"] = divide(result.get("revenue"), user_days) if comparable else None
    result["impressions_per_user_day"] = divide(result.get("impressions"), user_days) if comparable else None
    result["requests_per_user_day"] = divide(result.get("requests"), user_days) if comparable else None
    result["evaluation"] = (
        "verified" if bundle.config.get("production_data_verified") and comparable else "reference_only_unverified"
    )
    return result


def period_table(bundle, start, end, grain="month"):
    ads = select(frame(bundle.reports["admob"]), start, end)
    if ads.empty:
        return pd.DataFrame()
    # Leading years without observed activity are not zero-income operating years.
    first, last = max(start, date.fromisoformat(ads["date"].min())), end
    freq = "M" if grain == "month" else "Y"
    result = []
    for period in pd.period_range(first, last, freq=freq):
        calendar_first, calendar_last = period.start_time.date(), period.end_time.date()
        a, b = max(start, calendar_first), min(end, calendar_last)
        row = summarize(bundle, a, b, str(period))
        row["full_calendar_period"] = a == calendar_first and b == calendar_last
        result.append(row)
    return pd.DataFrame(result)


def top_months(monthly, measure="revenue"):
    if monthly.empty:
        return monthly.copy()
    # No ranking of partial calendar months as if they were complete months.
    eligible = monthly.loc[monthly["full_calendar_period"]]
    if measure != "revenue":
        eligible = eligible.loc[eligible["coverage_status"].eq("complete_rows")]
    return eligible.dropna(subset=[measure]).sort_values(measure, ascending=False).head(5).copy()


def format_periods(bundle, start, end, grain="month"):
    ads = select(frame(bundle.reports["admob"]), start, end)
    if ads.empty:
        return pd.DataFrame()
    ads["period"] = ads["date"].str.slice(0, 7 if grain == "month" else 4)
    grouped = ad_totals(ads, ["period", "format"])
    totals = grouped.groupby("period")["revenue"].agg(strict_sum)
    grouped["revenue_share"] = [divide(row.revenue, totals[row.period]) for row in grouped.itertuples()]
    return grouped


def factor_attribution(before, after):
    keys = ("average_dau", "requests_per_user_day", "match_rate", "show_rate", "ecpm")
    labels = ("DAU", "リクエスト/人日", "マッチ率", "表示率", "eCPM（形式構成の影響を含む）")
    if any(pd.isna(row.get(k)) for row in (before, after) for k in keys):
        return pd.DataFrame()
    a, b = [float(before[k]) for k in keys], [float(after[k]) for k in keys]
    effects = [0.0] * len(keys)
    # Exact Shapley decomposition; symmetric, ordering-independent, supports zero values.
    permutations = list(itertools.permutations(range(len(keys))))
    for order in permutations:
        values = a.copy()
        previous = math.prod(values) / 1000
        for index in order:
            values[index] = b[index]
            current = math.prod(values) / 1000
            effects[index] += (current - previous) / len(permutations)
            previous = current
    return pd.DataFrame(
        [
            {
                "factor": label,
                "before": a[i],
                "after": b[i],
                "revenue_change_per_day": effects[i],
                "change_30day_equivalent": effects[i] * 30,
            }
            for i, label in enumerate(labels)
        ]
    )


def format_mix_attribution(before, after, before_days, after_days):
    if before.empty or after.empty:
        return pd.DataFrame()
    merged = before.merge(after, on="format", suffixes=("_before", "_after"), how="outer")
    # Absent formats / zero impressions have no measured price: do not impute an eCPM.
    if merged[["ecpm_before", "ecpm_after", "impressions_before", "impressions_after"]].isna().any().any():
        return pd.DataFrame()
    i0, i1 = merged["impressions_before"].sum(), merged["impressions_after"].sum()
    if not i0 or not i1:
        return pd.DataFrame()
    w0, w1 = merged["impressions_before"] / i0, merged["impressions_after"] / i1
    p0, p1 = merged["ecpm_before"], merged["ecpm_after"]
    ecpm0, ecpm1 = (w0 * p0).sum(), (w1 * p1).sum()
    volume0, volume1 = i0 / before_days, i1 / after_days
    average_volume = (volume0 + volume1) / 2
    effects = [
        ("表示数/日の変化", (volume1 - volume0) * (ecpm0 + ecpm1) / 2 / 1000),
        ("広告形式の表示構成比", ((w1 - w0) * (p0 + p1) / 2).sum() * average_volume / 1000),
        ("形式内eCPM（国構成等の影響も含む）", ((p1 - p0) * (w0 + w1) / 2).sum() * average_volume / 1000),
    ]
    return pd.DataFrame(
        [
            {"factor": name, "revenue_change_per_day": value, "change_30day_equivalent": value * 30}
            for name, value in effects
        ]
    )


def recovery_scenarios(current, historical, dau=100):
    if historical.empty or current.get("reference_arpdau") is None:
        return pd.DataFrame()
    out = []

    def add(period, scenario, arpdau, warning):
        out.append(
            {
                "historical_period": period,
                "scenario": scenario,
                "dau_assumed": dau,
                "arpdau_assumed": arpdau,
                "monthly_30day_estimate": arpdau * dau * 30 if arpdau is not None else None,
                "status": "hypothetical_not_forecast",
                "limitation": warning,
            }
        )

    add(
        "current", "現在の参考ARPDAUを維持", current["reference_arpdau"], "データ品質未確認。売上推定であり利益ではない"
    )
    q, m, s, p = (current.get(k) for k in ("requests_per_user_day", "match_rate", "show_rate", "ecpm"))
    for row in historical.to_dict(orient="records"):
        if all(v is not None and not pd.isna(v) for v in (q, m, p, row.get("show_rate"))):
            add(
                row["period"],
                "表示率だけ過去水準",
                q * m * row["show_rate"] * p / 1000,
                "同じ需要・機会のまま回復する仮定。表示増加や継続率を保証しない",
            )
        if all(v is not None and not pd.isna(v) for v in (q, m, s, row.get("ecpm"))):
            add(
                row["period"],
                "eCPMだけ過去水準",
                q * m * s * row["ecpm"] / 1000,
                "広告市況・国・形式構成が再現する保証なし",
            )
        add(
            row["period"],
            "参考ARPDAUを過去水準",
            row.get("reference_arpdau"),
            "需要・露出・単価をまとめて再現する上限寄りの仮定。未確認データ",
        )
    return pd.DataFrame(out)


def compare_formats(bundle, periods):
    rows = []
    for label, start, end in periods:
        part = ad_totals(select(frame(bundle.reports["admob"]), start, end), ["format"])
        if part.empty:
            continue
        revenue = strict_sum(part["revenue"])
        part["period"] = label
        part["revenue_share"] = [divide(value, revenue) for value in part["revenue"]]
        part["calendar_days"] = (end - start).days + 1
        rows.extend(part.to_dict(orient="records"))
    return pd.DataFrame(rows)


def native_visibility_scenarios(bundle, current_start, current_end, historical_formats, dau=100):
    current = summarize(bundle, current_start, current_end, "current")
    user_days = current.get("user_days")
    if current.get("reference_arpdau") is None or not user_days:
        return pd.DataFrame()
    formats = ad_totals(select(frame(bundle.reports["admob"]), current_start, current_end), ["format"])
    native = formats.loc[formats["format"] == "native"]
    if native.empty or pd.isna(native.iloc[0]["ecpm"]):
        return pd.DataFrame()
    row = native.iloc[0]
    rows = []
    base = current["reference_arpdau"] * dau * 30
    current_native = row["revenue"] / user_days * dau * 30
    for old in historical_formats.loc[historical_formats["format"] == "native"].to_dict(orient="records"):
        target = old.get("show_rate")
        if target is None or pd.isna(target):
            continue
        assumed = row["matched"] / user_days * dau * 30 * target * row["ecpm"] / 1000
        rows.append(
            {
                "historical_period": old["period"],
                "native_show_rate_assumed": target,
                "total_monthly_30day_estimate": base - current_native + assumed,
                "increment_vs_current": assumed - current_native,
                "dau_assumed": dau,
                "status": "hypothetical_not_forecast",
                "limitation": "現在のマッチ/人日とeCPMを維持し実表示が増える仮定。リクエスト削減だけでは成立しない。価格標本も小さい",
            }
        )
    return pd.DataFrame(rows)
