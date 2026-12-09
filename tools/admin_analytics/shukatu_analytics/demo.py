"""Deterministic synthetic aggregates, never downloaded production/user data."""

import math
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .model import Bundle, Report, days
from .history import MAX_DAYS


def demo_bundle(start: date, end: date):
    today = datetime.now(ZoneInfo("Asia/Tokyo")).date()
    first = max(
        today - timedelta(days=MAX_DAYS - 1), min(start - timedelta(days=(end - start).days + 1), today.replace(day=1))
    )
    last = max(end, today)
    config = {
        "publisher_id": "demo",
        "property_id": "demo",
        "currency": "JPY",
        "production_data_verified": True,
        "ga4_revenue_link_verified": True,
        "expected_admob_timezone": "Asia/Tokyo",
        "expected_ga4_timezone": "Asia/Tokyo",
    }
    ads, users, money, rolling, retention, diagnostic = [], [], [], [], [], []
    for index, day in enumerate(days(first, last)):
        stamp = str(day)
        dau = round(180 + 25 * math.sin(day.toordinal() / 5))
        # One deliberately missing day demonstrates gaps; never silently treat it as zero.
        missing_day = last - timedelta(days=12)
        if day != missing_day:
            first_ad_index = len(ads)
            for platform, share in (("Android", 0.6), ("iOS", 0.4)):
                for form, per_dau, ecpm in (("banner", 10, 45), ("native", 3, 180), ("appOpen", 0.35, 500)):
                    for country, fraction in (("JP", 0.9), ("US", 0.1)):
                        requests = round(dau * per_dau * share * fraction)
                        matched = round(requests * (0.7 if form == "native" else 0.9))
                        impressions = round(matched * (0.58 if form == "appOpen" else 0.88))
                        ads.append(
                            {
                                "date": stamp,
                                "app": "DEMO_" + platform,
                                "ad_unit": "DEMO_" + platform + "_" + form,
                                "ad_unit_name": platform + " " + form,
                                "format": form,
                                "platform": platform,
                                "country": country,
                                "requests": requests,
                                "matched": matched,
                                "impressions": impressions,
                                "revenue": impressions * ecpm / 1000,
                            }
                        )
            users.append({"date": stamp, "dau": dau, "new_users": round(dau * 0.12), "engagement_seconds": dau * 140})
            day_ads = ads[first_ad_index:]
            money.append(
                {
                    "date": stamp,
                    "ga_revenue": sum(r["revenue"] for r in day_ads),
                    "ga_impressions": sum(r["impressions"] for r in day_ads),
                }
            )
        if start <= day <= end:
            rolling.extend(
                [
                    {"date": stamp, "window": 7, "users": round(dau * 3.3)},
                    {"date": stamp, "window": 30, "users": round(dau * 8.7)},
                ]
            )
            for nth, rate in ((1, 0.45), (7, 0.28), (30, 0.18)):
                mature = day + timedelta(days=nth) < today
                retention.append(
                    {
                        "date": stamp,
                        "day": nth,
                        "cohort_users": 25 if mature else None,
                        "retained": round(25 * rate) if mature else None,
                        "retention": round(25 * rate) / 25 if mature else None,
                        "status": "ok" if mature else "immature",
                    }
                )
            for action, count, reason in (
                ("request", 230, ""),
                ("loaded", 190, ""),
                ("loadFailed", 35, ""),
                ("impression", 150, ""),
                ("skipped", 40, "notReady"),
                ("skipped", 20, "cooldown"),
            ):
                diagnostic.append(
                    {
                        "date": stamp,
                        "ad_format": "appOpen",
                        "placement": "appResume",
                        "action": action,
                        "platform": "Android",
                        "country": "JP",
                        "reason": reason,
                        "error_code": 3 if action == "loadFailed" else None,
                        "eventCount": count,
                        "latency_sum_ms": count * 750 if action in ("loaded", "loadFailed") else None,
                        "latency_count": count if action in ("loaded", "loadFailed") else None,
                    }
                )
    common = {"timeZone": "Asia/Tokyo", "currencyCode": "JPY"}
    reports = {
        "admob": Report(
            "AdMob MOCK",
            rows=ads,
            metadata={"timezone": "Asia/Tokyo", "currency": "JPY", "today": str(today)},
            warnings=["モック: 12日前を意図的に欠損。実収益ではありません。"],
        ),
        "ga_daily": Report("GA4 MOCK", rows=users, metadata=common),
        "ga_monetization": Report("GA4 MOCK", rows=money, metadata=common),
        "ga_rolling": Report("GA4 MOCK", rows=rolling, metadata=common),
        "ga_period": Report(
            "GA4 MOCK", rows=[{"dau": 1200, "new_users": 130, "engagement_seconds": 230000}], metadata=common
        ),
        "ga_versions": Report(
            "GA4 MOCK",
            rows=[
                {
                    "app_version": "1.0.8",
                    "platform": "Android",
                    "dau": 600,
                    "new_users": 80,
                    "engagement_seconds": 90000,
                },
                {"app_version": "1.0.9", "platform": "iOS", "dau": 400, "new_users": 50, "engagement_seconds": 80000},
            ],
            metadata=common,
        ),
        "ga_retention": Report("GA4 MOCK", rows=retention, metadata=common),
        "ga_diagnostics": Report("GA4 MOCK", rows=diagnostic, metadata=common),
    }
    return Bundle(reports, config, demo=True)
