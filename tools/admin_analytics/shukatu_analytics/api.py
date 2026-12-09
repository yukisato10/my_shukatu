"""Fixed, read-only Google REST calls. Never send application/user records."""

import hashlib
import json
import sqlite3
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from .model import Bundle, Report, SafeError, days, utc_now
from .security import authorized_session, data_dir, outside_repo
from .timezones import same_day_boundaries

ADMOB = "https://admob.googleapis.com/v1/"
GA = "https://analyticsdata.googleapis.com/v1beta/"
RAW = ("AD_REQUESTS", "MATCHED_REQUESTS", "IMPRESSIONS", "ESTIMATED_EARNINGS")
AD_NAMES = dict(zip(RAW, ("requests", "matched", "impressions", "revenue")))
AD_NAMES["CLICKS"] = "clicks"
GA_NAMES = {
    "date": "date",
    "activeUsers": "dau",
    "newUsers": "new_users",
    "userEngagementDuration": "engagement_seconds",
    "totalAdRevenue": "ga_revenue",
    "publisherAdImpressions": "ga_impressions",
    "appVersion": "app_version",
    "platform": "platform",
    "countryId": "country",
}


class Cache:
    def __init__(self, path: Path):
        self.path = outside_repo(path)
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS reports (key TEXT PRIMARY KEY, fetched REAL, payload TEXT)")

    def get(self, key, ttl):
        with sqlite3.connect(self.path) as db:
            row = db.execute("SELECT fetched,payload FROM reports WHERE key=?", (key,)).fetchone()
        return json.loads(row[1]) if row and time.time() - row[0] < ttl else None

    def put(self, key, payload):
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT OR REPLACE INTO reports VALUES (?,?,?)", (key, time.time(), json.dumps(payload)))


class Transport:
    def __init__(self, session, cache=None, force=False, sleep=time.sleep):
        self.session, self.cache, self.force, self.sleep = session, cache, force, sleep
        self.fetch_times = []

    def call(self, method, url, body=None):
        # Only explicitly listed reporting/metadata methods are reachable, including POST reports.
        import re

        allowed = (
            r"https://admob\.googleapis\.com/v1/accounts/pub-\d+(?:/networkReport:generate)?",
            r"https://analyticsdata\.googleapis\.com/v1beta/properties/\d+(?:/metadata|:runReport)",
        )
        if not any(re.fullmatch(pattern, url) for pattern in allowed):
            raise SafeError("configuration", "許可されていないAPIです")
        if method not in ("GET", "POST") or (method == "POST") != url.endswith((":generate", ":runReport")):
            raise SafeError("configuration", "読み取り専用メソッドのみ利用できます")
        key = hashlib.sha256(json.dumps([url, body], sort_keys=True).encode()).hexdigest()
        cached = self.cache.get(key, 900) if self.cache and not self.force else None
        if cached is not None:
            self.fetch_times.append(cached["fetched_at"])
            return cached["data"]
        for attempt in range(4):
            try:
                response = self.session.request(method, url, json=body, timeout=(10, 90), allow_redirects=False)
                code = response.status_code
                if code in (429, 500, 502, 503, 504) and attempt < 3:
                    retry = response.headers.get("Retry-After", "")
                    delay = min(int(retry), 30) if retry.isdigit() else 2**attempt
                    self.sleep(delay)
                    continue
                if code != 200:
                    status = {400: "unsupported", 401: "authentication", 403: "permission", 429: "quota"}.get(
                        code, "failed"
                    )
                    raise SafeError(status, f"Google API HTTP {code}（本文・認証情報は記録しません）")
                data = response.json()
                stamp = utc_now()
                if self.cache:
                    self.cache.put(key, {"data": data, "fetched_at": stamp})
                self.fetch_times.append(stamp)
                return data
            except (requests.RequestException, ValueError):
                if attempt == 3:
                    raise SafeError("failed", "通信またはAPI応答形式のエラー") from None
                self.sleep(2**attempt)


def ad_date(value):
    return {"year": value.year, "month": value.month, "day": value.day}


def ga_filter(config, platform="ALL", country=""):
    targets = [t for t in config["targets"] if platform == "ALL" or t["platform"] == platform]
    filters = [{"filter": {"fieldName": "streamId", "inListFilter": {"values": [t["stream_id"] for t in targets]}}}]
    if country:
        filters.append({"filter": {"fieldName": "countryId", "stringFilter": {"matchType": "EXACT", "value": country}}})
    return {"andGroup": {"expressions": filters}}


def merge_reports(source, reports):
    result = Report(source)
    for report in reports:
        result.rows.extend(report.rows)
        result.warnings.extend(report.warnings)
        result.metadata.update(report.metadata)
        if report.status not in ("ok", "missing"):
            result.status = "partial"
    if not result.rows and result.status == "ok":
        result.status = "missing"
    result.warnings = list(dict.fromkeys(result.warnings))
    return result


class AdMob:
    def __init__(self, transport, config, platform="ALL", country="", metrics=None):
        self.t, self.config, self.platform, self.country = transport, config, platform, country
        self.metrics = tuple(metrics or RAW)
        if not set(self.metrics) <= AD_NAMES.keys():
            raise SafeError("configuration", "許可されていない広告指標です")
        self.root = ADMOB + "accounts/" + config["publisher_id"]

    def report(self, start, end):
        account = self.t.call("GET", self.root)
        zone = account["reportingTimeZone"]
        if not same_day_boundaries(zone, self.config["expected_admob_timezone"], start, end):
            raise SafeError("configuration", "AdMobのタイムゾーンが設定値と異なります。設定を確認してください")
        local_today = datetime.now(ZoneInfo(zone)).date()
        end = min(end, local_today)
        pieces = []
        cursor = start
        while cursor <= end:
            last = min(end, cursor + timedelta(days=29))
            pieces.append(self._chunk(cursor, last))
            cursor = last + timedelta(days=1)
        report = merge_reports("AdMob", pieces)
        report.metadata.update(
            timezone=zone,
            currency=self.config["currency"],
            account_currency=account.get("currencyCode"),
            start=str(start),
            end=str(end),
            today=str(local_today),
        )
        report.warnings.append("推定収益。直近日は遅延・無効トラフィック調整等で変動します。空行を0には変換しません。")
        return report

    def _chunk(self, start, end):
        targets = [
            t["admob_app_id"]
            for t in self.config["targets"]
            if self.platform == "ALL" or t["platform"] == self.platform
        ]
        filters = [{"dimension": "APP", "matchesAny": {"values": targets}}]
        if self.country:
            filters.append({"dimension": "COUNTRY", "matchesAny": {"values": [self.country]}})
        spec = {
            "dateRange": {"startDate": ad_date(start), "endDate": ad_date(end)},
            "dimensions": ["DATE", "APP", "AD_UNIT", "FORMAT", "PLATFORM", "COUNTRY"],
            "metrics": list(self.metrics),
            "dimensionFilters": filters,
            "maxReportRows": 100000,
            "localizationSettings": {"currencyCode": self.config["currency"], "languageCode": "en-US"},
        }
        # Omit timeZone: only America/Los_Angeles override is supported; preserve the account default.
        payload = self.t.call("POST", self.root + "/networkReport:generate", {"reportSpec": spec})
        if not isinstance(payload, list):
            raise SafeError("failed", "AdMobレポート形式が不正です")
        report = Report("AdMob")
        footer, header = {}, {}
        header_seen = footer_seen = False
        for item in payload:
            if "header" in item:
                header = item["header"]
                header_seen = True
            if "footer" in item:
                footer = item["footer"]
                footer_seen = True
            if "row" not in item:
                continue
            raw = item["row"]
            dims, metrics = raw.get("dimensionValues", {}), raw.get("metricValues", {})
            row = {k.lower(): v.get("value") for k, v in dims.items()}
            row["date"] = date.fromisoformat(row["date"]).isoformat()
            row["ad_unit_name"] = dims.get("AD_UNIT", {}).get("displayLabel", row.get("ad_unit"))
            if row.get("app") not in targets:
                raise SafeError("failed", "対象アプリ以外の行を検出したため取得を中断しました")
            for key in self.metrics:
                name = AD_NAMES[key]
                value = metrics.get(key, {})
                if key == "ESTIMATED_EARNINGS":
                    row[name] = (
                        float(Decimal(value["microsValue"]) / Decimal(1000000)) if "microsValue" in value else None
                    )
                else:
                    row[name] = int(value["integerValue"]) if "integerValue" in value else None
            report.rows.append(row)
        if not header_seen or not footer_seen:
            report.status = "partial"
            report.warnings.append("AdMob header/footer欠落。集計の完全性を確認できません。")
        returned_currency = header.get("localizationSettings", {}).get("currencyCode")
        if returned_currency and returned_currency != self.config["currency"]:
            raise SafeError("configuration", "AdMob応答の通貨が指定と異なります")
        truncated = int(footer.get("matchingRowCount", len(report.rows))) > len(report.rows)
        if truncated and start < end:
            middle = start + (end - start) // 2
            return merge_reports("AdMob", [self._chunk(start, middle), self._chunk(middle + timedelta(days=1), end)])
        if truncated or footer.get("warnings"):
            report.status = "partial"
            report.warnings.append(
                "AdMob集計制限・警告あり（行数制限/データ可用性）。完全な数値として判断しないでください。"
            )
            report.metadata["warning_types"] = [w.get("type", "UNKNOWN") for w in footer.get("warnings", [])]
        if not report.rows and report.status == "ok":
            report.status = "missing"
        return report


class GA4:
    def __init__(self, transport, config, platform="ALL", country=""):
        self.t, self.config = transport, config
        self.root = GA + "properties/" + config["property_id"]
        self.filter = ga_filter(config, platform, country)

    def metadata(self):
        return self.t.call("GET", self.root + "/metadata")

    def report(self, dimensions, metrics, ranges=None, extra=None):
        body = {
            "dimensions": [{"name": d} for d in dimensions],
            "metrics": [{"name": m} for m in metrics],
            "dimensionFilter": self.filter,
            "currencyCode": self.config["currency"],
            "returnPropertyQuota": True,
            "limit": "100000",
            "keepEmptyRows": True,
        }
        if ranges:
            body["dateRanges"] = ranges
        body.update(extra or {})
        result = Report("GA4")
        offset = 0
        while True:
            response = self.t.call("POST", self.root + ":runReport", {**body, "offset": str(offset)})
            names = [d["name"] for d in response.get("dimensionHeaders", [])]
            metric_names = [m["name"] for m in response.get("metricHeaders", [])]
            current = response.get("rows", [])
            for raw in current:
                row = {name: val.get("value") for name, val in zip(names, raw.get("dimensionValues", []))}
                row.update(
                    {
                        name: float(val["value"]) if val.get("value") not in (None, "") else None
                        for name, val in zip(metric_names, raw.get("metricValues", []))
                    }
                )
                if "date" in row:
                    row["date"] = date.fromisoformat(row["date"]).isoformat()
                result.rows.append({GA_NAMES.get(k, k): v for k, v in row.items()})
            meta = response.get("metadata", {})
            result.metadata.update(meta)
            result.metadata["quota"] = response.get("propertyQuota", {})
            zone = meta.get("timeZone")
            periods = body.get("dateRanges") or [c["dateRange"] for c in body.get("cohortSpec", {}).get("cohorts", [])]
            first = min(date.fromisoformat(p["startDate"]) for p in periods)
            last = max(date.fromisoformat(p["endDate"]) for p in periods)
            if "cohortSpec" in body:
                last += timedelta(days=body["cohortSpec"]["cohortsRange"]["endOffset"])
            if zone and not same_day_boundaries(zone, self.config["expected_ga4_timezone"], first, last):
                raise SafeError("configuration", "GA4のタイムゾーンが設定値と異なります")
            if zone and zone != self.config["expected_ga4_timezone"]:
                result.metadata["equivalent_expected_timezone"] = self.config["expected_ga4_timezone"]
            if meta.get("currencyCode") and meta["currencyCode"] != self.config["currency"]:
                raise SafeError("configuration", "GA4応答の通貨が指定と異なります")
            if any(
                meta.get(k)
                for k in (
                    "dataLossFromOtherRow",
                    "subjectToThresholding",
                    "samplingMetadatas",
                    "schemaRestrictionResponse",
                    "dataTruncationReasons",
                )
            ):
                result.status = "partial"
                result.warnings.append(
                    "GA4のしきい値・サンプリング・集約・アクセス制限の可能性あり。metadataを確認してください。"
                )
            offset += len(current)
            if offset >= response.get("rowCount", 0):
                break
            if not current or offset >= 1000000:
                result.status = "partial"
                result.warnings.append("GA4ページング上限/途中終了")
                break
        if not result.rows and result.status == "ok":
            result.status = "missing"
        return result

    def daily(self, start, end):
        return self.report(["date"], ["activeUsers", "newUsers", "userEngagementDuration"], date_ranges(start, end))

    def rolling(self, start, end):
        # activeUsers over each whole range = deduplicated, unlike the sum of daily counts.
        jobs = [(day, width) for day in days(start, end) for width in (7, 30)]
        pieces = []
        for i in range(0, len(jobs), 4):
            group = jobs[i : i + 4]
            ranges = [
                {
                    "startDate": str(day - timedelta(days=width - 1)),
                    "endDate": str(day),
                    "name": f"w{width}_{day:%Y%m%d}",
                }
                for day, width in group
            ]
            part = self.report([], ["activeUsers"], ranges)
            mapped = []
            for row in part.rows:
                name = row.get("dateRange", ranges[0]["name"] if len(ranges) == 1 else "")
                match = next(((day, width) for day, width in group if name == f"w{width}_{day:%Y%m%d}"), None)
                if match:
                    mapped.append({"date": str(match[0]), "window": match[1], "users": row.get("dau")})
                else:
                    part.status = "partial"
                    part.warnings.append("GA4の重複排除期間ラベルを解決できません")
            part.rows = mapped
            pieces.append(part)
        return merge_reports("GA4", pieces)

    def retention(self, start, end):
        pieces = []
        dates = list(days(start, end))
        cutoff = datetime.now(ZoneInfo(self.config["expected_ga4_timezone"])).date() - timedelta(days=1)
        for i in range(0, len(dates), 10):
            group = dates[i : i + 10]
            spec = {
                "cohorts": [
                    {
                        "name": f"d{d:%Y%m%d}",
                        "dimension": "firstSessionDate",
                        "dateRange": {"startDate": str(d), "endDate": str(d)},
                    }
                    for d in group
                ],
                "cohortsRange": {"granularity": "DAILY", "startOffset": 0, "endOffset": 30},
            }
            part = self.report(
                ["cohort", "cohortNthDay"], ["cohortActiveUsers", "cohortTotalUsers"], extra={"cohortSpec": spec}
            )
            lookup = {(r["cohort"], int(r["cohortNthDay"])): r for r in part.rows}
            rows = []
            for day in group:
                for nth in (1, 7, 30):
                    value = lookup.get((f"d{day:%Y%m%d}", nth))
                    status = "immature" if day + timedelta(days=nth) > cutoff else "missing" if value is None else "ok"
                    total = value.get("cohortTotalUsers") if value and status == "ok" else None
                    active = value.get("cohortActiveUsers") if value and status == "ok" else None
                    rows.append(
                        {
                            "date": str(day),
                            "day": nth,
                            "cohort_users": total,
                            "retained": active,
                            "retention": active / total if total and active is not None else None,
                            "status": status,
                        }
                    )
            part.rows = rows
            pieces.append(part)
        return merge_reports("GA4", pieces)

    def diagnostics(self, start, end):
        schema = self.metadata()
        dims = {x["apiName"] for x in schema.get("dimensions", [])}
        metrics = {x["apiName"] for x in schema.get("metrics", [])}
        required = ["customEvent:" + name for name in ("action", "ad_format", "placement", "test_ad")]
        if not set(required) <= dims:
            return Report(
                "GA4",
                "not_configured",
                warnings=["診断用カスタムディメンション（action/ad_format/placement/test_ad）の登録が必要です"],
            )
        optional = ["customEvent:" + name for name in ("reason", "error_code") if "customEvent:" + name in dims]
        latency = [name for name in ("customEvent:latency_ms", "countCustomEvent:latency_ms") if name in metrics]
        expressions = self.filter["andGroup"]["expressions"] + [
            {"filter": {"fieldName": "eventName", "stringFilter": {"matchType": "EXACT", "value": "ad_diagnostic"}}},
            {"filter": {"fieldName": "customEvent:test_ad", "stringFilter": {"matchType": "EXACT", "value": "0"}}},
        ]
        # Restrict categorical diagnostics at the source as well as before rendering.
        for field, values in (
            (
                "action",
                [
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
                ],
            ),
            ("ad_format", ["banner", "native", "appOpen"]),
            ("placement", ["home", "companies", "companyForm", "profile", "news", "appResume", "unspecified"]),
        ):
            expressions.append({"filter": {"fieldName": "customEvent:" + field, "inListFilter": {"values": values}}})
        part = self.report(
            ["date", "platform", "countryId", "customEvent:action", "customEvent:ad_format", "customEvent:placement"]
            + optional,
            ["eventCount"] + latency,
            date_ranges(start, end),
            {"dimensionFilter": {"andGroup": {"expressions": expressions}}},
        )
        from .metrics import sanitize_diagnostics

        part.rows, rejected = sanitize_diagnostics(part.rows)
        if rejected:
            part.status = "partial"
            part.warnings.append("既知の列挙値以外の診断行を除外しました。値は表示しません。")
        if len(latency) < 2:
            part.warnings.append("latency_msカスタム指標未登録。取得時間は計測対象外です。")
        if len(optional) < 2:
            part.warnings.append("reason/error_code未登録。見送り理由・準備失敗の詳細判定に制限があります。")
        return part


def date_ranges(start, end):
    return [{"startDate": str(start), "endDate": str(end)}]


def collect(
    config, start, end, platform="ALL", country="", force=False, transport=None, history_store=None, progress=None
):
    from .history import HistoryStore, MAX_DAYS, scope_key

    if end < start or (end - start).days >= MAX_DAYS:
        raise SafeError("configuration", "期間は1～2,555日で指定してください")
    if platform != "ALL" and not any(target["platform"] == platform for target in config["targets"]):
        raise SafeError("configuration", "このOSは分析対象に設定されていません")
    if transport is None:
        transport = Transport(authorized_session(), Cache(data_dir() / "reports.sqlite3"), force)
        history_store = history_store or HistoryStore(data_dir() / "history.sqlite3")
    ga = GA4(transport, config, platform, country)
    # Historical baseline and month-to-date are acquired independently of the selected view.
    ga_today = datetime.now(ZoneInfo(config["expected_ga4_timezone"])).date()
    end_ga = min(end, ga_today)
    baseline_start = start - timedelta(days=(end - start).days + 1)
    ad_today = datetime.now(ZoneInfo(config["expected_admob_timezone"])).date()
    earliest = max(ga_today, ad_today) - timedelta(days=MAX_DAYS - 1)
    fetch_start = max(earliest, min(baseline_start, ga_today.replace(day=1), ad_today.replace(day=1)))
    fetch_end = max(end, ga_today, ad_today)
    reports = {}
    scope = scope_key(config, platform, country)

    def persistent(name, first, last, call, source):
        if history_store is None:
            return call(first, last)

        def fetch(a, b):
            before = len(transport.fetch_times)
            report = call(a, b)
            stamps = transport.fetch_times[before:]
            if stamps:
                report.fetched_at = min(stamps)
            return report

        return history_store.sync(scope, name, first, last, fetch, source, force, progress)

    limited_start = max(start, end_ga - timedelta(days=89))
    jobs = {
        "admob": lambda: persistent(
            "admob", fetch_start, fetch_end, AdMob(transport, config, platform, country).report, "AdMob"
        ),
        "ga_daily": lambda: persistent("ga_daily", fetch_start, min(fetch_end, ga_today), ga.daily, "GA4"),
        "ga_rolling": lambda: persistent("ga_rolling", limited_start, end_ga, ga.rolling, "GA4"),
        "ga_period": lambda: ga.report(
            [], ["activeUsers", "newUsers", "userEngagementDuration"], date_ranges(start, end_ga)
        ),
        "ga_versions": lambda: ga.report(
            ["appVersion", "platform"],
            ["activeUsers", "newUsers", "userEngagementDuration"],
            date_ranges(start, end_ga),
        ),
        "ga_monetization": lambda: persistent(
            "ga_monetization",
            fetch_start,
            min(fetch_end, ga_today),
            lambda a, b: ga.report(["date"], ["totalAdRevenue", "publisherAdImpressions"], date_ranges(a, b)),
            "GA4",
        ),
        "ga_retention": lambda: persistent("ga_retention", limited_start, end_ga, ga.retention, "GA4"),
        "ga_diagnostics": lambda: ga.diagnostics(start, end_ga),
    }
    for name, job in jobs.items():
        before = len(transport.fetch_times)
        try:
            report = job()
        except SafeError as exc:
            report = Report("AdMob" if name == "admob" else "GA4", exc.status, warnings=[exc.code])
        except Exception:
            report = Report(
                "AdMob" if name == "admob" else "GA4",
                "failed",
                warnings=["応答の解析に失敗しました。秘密情報の保護のため詳細は出力しません。"],
            )
        stamps = transport.fetch_times[before:]
        if stamps:
            if not report.metadata.get("history"):
                report.fetched_at = min(stamps)  # Oldest constituent, never pretend cached data is newly fetched.
            report.metadata["latest_component_fetch"] = max(stamps)
        reports[name] = report
        if name in ("ga_retention", "ga_rolling") and limited_start > start:
            report.metadata["limited_to_recent_90_days"] = True
            report.warnings.append("長期表示のWAU/MAU・コホートは直近90日に限定。日別DAU・収益は全選択期間です。")
    return Bundle(reports, {**config, "platform_filter": platform, "country_filter": country})
