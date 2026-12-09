import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest
import requests

from shukatu_analytics.api import AdMob, Cache, GA4, Transport, collect, ga_filter
from shukatu_analytics.demo import demo_bundle
from shukatu_analytics.metrics import (
    ad_totals,
    calendar_rows,
    candidate_insights,
    daily_kpis,
    diagnostic_summary,
    export_csv,
    funnel_arpdau,
    measured_arpdau,
    month_projection,
    sanitize_diagnostics,
    simulation,
)
from shukatu_analytics.model import Report, SafeError
from shukatu_analytics.security import REPO, SCOPES, TokenStore, dpapi, load_config, outside_repo


@pytest.fixture
def config():
    return {
        "publisher_id": "pub-1234",
        "property_id": "12345",
        "currency": "JPY",
        "expected_admob_timezone": "America/Los_Angeles",
        "expected_ga4_timezone": "Asia/Tokyo",
        "production_data_verified": True,
        "ga4_revenue_link_verified": False,
        "targets": [{"platform": "Android", "admob_app_id": "ca-app-pub-1234~1234", "stream_id": "1234"}],
    }


class Response:
    def __init__(self, data, code=200):
        self.data, self.status_code, self.headers = data, code, {}

    def json(self):
        return self.data


class Session:
    def __init__(self, responses):
        self.responses, self.calls = iter(responses), []

    def request(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        value = next(self.responses)
        if isinstance(value, Exception):
            raise value
        return value


class FakeTransport:
    def __init__(self, responses):
        self.responses, self.calls, self.fetch_times = iter(responses), [], []

    def call(self, method, url, body=None):
        self.calls.append((method, url, body))
        return next(self.responses)


def ga_payload(rows, dims, metrics, **meta):
    return {
        "dimensionHeaders": [{"name": n} for n in dims],
        "metricHeaders": [{"name": n} for n in metrics],
        "rowCount": len(rows),
        "rows": [
            {"dimensionValues": [{"value": str(v)} for v in d], "metricValues": [{"value": str(v)} for v in m]}
            for d, m in rows
        ],
        "metadata": {"timeZone": "Asia/Tokyo", "currencyCode": "JPY", **meta},
    }


def ad_payload(count=1, warning=False):
    return [
        {"header": {"localizationSettings": {"currencyCode": "JPY"}}},
        {
            "row": {
                "dimensionValues": {
                    "DATE": {"value": "20261001"},
                    "APP": {"value": "ca-app-pub-1234~1234"},
                    "AD_UNIT": {"value": "unit"},
                    "FORMAT": {"value": "banner"},
                    "PLATFORM": {"value": "Android"},
                    "COUNTRY": {"value": "JP"},
                },
                "metricValues": {
                    "AD_REQUESTS": {"integerValue": "100"},
                    "MATCHED_REQUESTS": {"integerValue": "80"},
                    "IMPRESSIONS": {"integerValue": "40"},
                    "ESTIMATED_EARNINGS": {"microsValue": "1234567"},
                },
            }
        },
        {"footer": {"matchingRowCount": str(count), "warnings": [{"type": "DATA_DELAYED"}] if warning else []}},
    ]


def test_external_paths_and_config(tmp_path, config):
    with pytest.raises(SafeError):
        outside_repo(REPO / "fake-token.json")
    file = tmp_path / "analytics.local.json"
    file.write_text(json.dumps(config))
    assert load_config(file)["property_id"] == "12345"
    config["targets"][0]["stream_id"] = "REPLACE_ME"
    file.write_text(json.dumps(config))
    with pytest.raises(SafeError):
        load_config(file)


@pytest.mark.skipif(os.name != "nt", reason="Windows DPAPI")
def test_real_dpapi_roundtrip_and_no_plaintext(tmp_path):
    clear = b"synthetic-test-no-real-credential"
    encrypted = dpapi(clear)
    assert clear not in encrypted
    assert dpapi(encrypted, decrypt=True) == clear
    store = TokenStore(tmp_path / "test.dpapi")
    store.write({"scopes": list(SCOPES), "token_uri": "https://oauth2.googleapis.com/token", "token": clear.decode()})
    assert clear not in store.path.read_bytes()
    assert store.read()["token"] == clear.decode()


def test_token_store_rejects_write_scopes(tmp_path, monkeypatch):
    monkeypatch.setattr("shukatu_analytics.security.dpapi", lambda value, decrypt=False: value)
    store = TokenStore(tmp_path / "test.dpapi")
    store.write(
        {
            "scopes": ["https://www.googleapis.com/auth/analytics.edit"],
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    )
    with pytest.raises(SafeError):
        store.read()


def test_refresh_failures_are_sanitized(monkeypatch):
    from shukatu_analytics.security import authorized_session

    class Store:
        def read(self):
            raise RuntimeError("SECRET_MUST_NOT_LEAK")

    with pytest.raises(SafeError) as caught:
        authorized_session(Store())
    assert "SECRET" not in str(caught.value)


def test_transport_retries_and_no_error_body_or_redirects():
    waits = []
    session = Session([Response({}, 429), Response({}, 503), Response({"ok": True})])
    result = Transport(session, sleep=waits.append).call("GET", "https://admob.googleapis.com/v1/accounts/pub-1234")
    assert result == {"ok": True} and waits == [1, 2]
    assert all(not kwargs["allow_redirects"] for _, kwargs in session.calls)
    bad = Session([Response({"secret": "SECRET"}, 403)])
    with pytest.raises(SafeError) as caught:
        Transport(bad).call("GET", "https://admob.googleapis.com/v1/accounts/pub-1234")
    assert caught.value.status == "permission" and "SECRET" not in str(caught.value)
    assert len(bad.calls) == 1


def test_transport_refuses_arbitrary_hosts_and_writes():
    transport = Transport(Session([]))
    for method, url in (
        ("GET", "https://evil.example/"),
        ("DELETE", "https://admob.googleapis.com/v1/accounts/pub-1234"),
        ("POST", "https://admob.googleapis.com/v1/accounts/pub-1234"),
    ):
        with pytest.raises(SafeError):
            transport.call(method, url)


def test_network_failure_stops_after_bounded_retry():
    session = Session([requests.ConnectionError("SECRET")] * 4)
    with pytest.raises(SafeError) as caught:
        Transport(session, sleep=lambda _: None).call("GET", "https://admob.googleapis.com/v1/accounts/pub-1234")
    assert len(session.calls) == 4 and "SECRET" not in str(caught.value)


def test_cache_preserves_fetch_time_and_does_not_cache_failure(tmp_path):
    cache = Cache(tmp_path / "cache.sqlite3")
    session = Session([Response({"ok": 1})])
    transport = Transport(session, cache)
    url = "https://admob.googleapis.com/v1/accounts/pub-1234"
    transport.call("GET", url)
    transport.call("GET", url)
    assert len(session.calls) == 1 and transport.fetch_times[0] == transport.fetch_times[1]
    forced = Transport(Session([Response({}, 401)]), cache, force=True)
    with pytest.raises(SafeError):
        forced.call("GET", url)
    assert Transport(Session([]), cache).call("GET", url) == {"ok": 1}


def test_admob_micros_filter_zero_and_missing(config):
    transport = FakeTransport([ad_payload()])
    report = AdMob(transport, config)._chunk(date(2026, 10, 1), date(2026, 10, 1))
    assert report.rows[0]["revenue"] == 1.234567
    spec = transport.calls[0][2]["reportSpec"]
    assert "timeZone" not in spec and spec["dimensionFilters"][0]["matchesAny"]["values"] == ["ca-app-pub-1234~1234"]
    payload = ad_payload()
    payload[1]["row"]["metricValues"]["IMPRESSIONS"]["integerValue"] = "0"
    del payload[1]["row"]["metricValues"]["ESTIMATED_EARNINGS"]
    row = AdMob(FakeTransport([payload]), config)._chunk(date(2026, 10, 1), date(2026, 10, 1)).rows[0]
    assert row["impressions"] == 0 and row["revenue"] is None


def test_admob_truncation_and_warnings_are_not_success(config):
    report = AdMob(FakeTransport([ad_payload(2, True)]), config)._chunk(date(2026, 10, 1), date(2026, 10, 1))
    assert report.status == "partial" and report.warnings


def test_admob_truncation_splits_intervals_without_double_counting(config):
    transport = FakeTransport([ad_payload(9), ad_payload(), ad_payload()])
    report = AdMob(transport, config)._chunk(date(2026, 10, 1), date(2026, 10, 2))
    assert len(report.rows) == 2 and len(transport.calls) == 3


def test_ga4_paging_and_threshold_flags(config):
    first = ga_payload([(["20261001"], [12])], ["date"], ["activeUsers"], subjectToThresholding=True)
    first["rowCount"] = 2
    second = ga_payload([(["20261002"], [15])], ["date"], ["activeUsers"])
    transport = FakeTransport([first, second])
    report = GA4(transport, config).daily(date(2026, 10, 1), date(2026, 10, 2))
    assert report.status == "partial" and len(report.rows) == 2
    assert transport.calls[1][2]["offset"] == "1"
    assert report.rows[0]["date"] == "2026-10-01"


def test_ga4_rolling_uses_deduplicated_ranges_not_daily_sum(config):
    payload = ga_payload([(["w7_20261001"], [20]), (["w30_20261001"], [55])], ["dateRange"], ["activeUsers"])
    transport = FakeTransport([payload])
    report = GA4(transport, config).rolling(date(2026, 10, 1), date(2026, 10, 1))
    assert [r["users"] for r in report.rows] == [20, 55]
    request = transport.calls[0][2]
    assert request["dimensions"] == []
    assert request["dateRanges"][1]["startDate"] == "2026-09-02"


def test_ga4_target_filters_never_include_other_streams(config):
    assert ga_filter(config, "Android", "JP")["andGroup"]["expressions"][0]["filter"]["inListFilter"]["values"] == [
        "1234"
    ]


def test_ga4_currency_request_and_truncation_warning(config):
    payload = ga_payload(
        [(["20261001"], [12])],
        ["date"],
        ["activeUsers"],
        dataTruncationReasons=[{"type": "DATA_TRUNCATION_TYPE_UNSPECIFIED"}],
    )
    transport = FakeTransport([payload])
    report = GA4(transport, config).daily(date(2026, 10, 1), date(2026, 10, 1))
    assert transport.calls[0][2]["currencyCode"] == "JPY"
    assert report.status == "partial" and report.metadata["dataTruncationReasons"]


def test_ga4_accepts_equivalent_tokyo_alias_and_preserves_actual_name(config):
    payload = ga_payload([(["20261001"], [12])], ["date"], ["activeUsers"], timeZone="Etc/GMT-9")
    report = GA4(FakeTransport([payload]), config).daily(date(2026, 10, 1), date(2026, 10, 1))
    assert report.status == "ok" and report.metadata["timeZone"] == "Etc/GMT-9"
    assert report.metadata["equivalent_expected_timezone"] == "Asia/Tokyo"


def test_timezone_boundaries_check_full_period_including_dst():
    from shukatu_analytics.timezones import same_day_boundaries

    assert same_day_boundaries("Asia/Tokyo", "Etc/GMT-9", date(2026, 1, 1), date(2026, 12, 31))
    assert not same_day_boundaries("Asia/Tokyo", "Etc/GMT+9", date(2026, 10, 1), date(2026, 10, 1))
    assert same_day_boundaries("America/New_York", "Etc/GMT+5", date(2026, 1, 1), date(2026, 1, 31))
    assert not same_day_boundaries("America/New_York", "Etc/GMT+5", date(2026, 1, 1), date(2026, 7, 1))


def test_unconfigured_platform_rejected_before_authentication(config, monkeypatch):
    monkeypatch.setattr("shukatu_analytics.api.authorized_session", lambda: pytest.fail("must not authenticate"))
    with pytest.raises(SafeError) as caught:
        collect(config, date(2026, 10, 1), date(2026, 10, 7), platform="iOS")
    assert caught.value.status == "configuration"


def test_live_dashboard_offers_only_configured_ios(config, monkeypatch):
    from streamlit.testing.v1 import AppTest

    config["targets"][0]["platform"] = "iOS"
    monkeypatch.setattr("shukatu_analytics.security.load_config", lambda: config)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30).run()
    app.sidebar.radio[0].set_value("実データ（読み取り専用）").run()
    assert not app.exception
    assert app.sidebar.selectbox[1].options == ["iOS"]


def test_retention_masks_future_zero_and_cohort_no_date_ranges(config):
    day = datetime.now(ZoneInfo("Asia/Tokyo")).date() - timedelta(days=2)
    payload = ga_payload(
        [([f"d{day:%Y%m%d}", "0001"], [10, 20]), ([f"d{day:%Y%m%d}", "0030"], [0, 20])],
        ["cohort", "cohortNthDay"],
        ["cohortActiveUsers", "cohortTotalUsers"],
    )
    transport = FakeTransport([payload])
    report = GA4(transport, config).retention(day, day)
    assert "dateRanges" not in transport.calls[0][2]
    assert report.rows[0]["retention"] == 0.5
    assert report.rows[2]["status"] == "immature" and report.rows[2]["retention"] is None


def test_diagnostics_require_test_ad_definition_and_never_fallback(config):
    transport = FakeTransport([{"dimensions": [], "metrics": []}])
    result = GA4(transport, config).diagnostics(date(2026, 10, 1), date(2026, 10, 1))
    assert result.status == "not_configured" and len(transport.calls) == 1


def test_diagnostics_filters_test_events_and_sanitizes_unknowns(config):
    names = ["action", "ad_format", "placement", "test_ad", "reason"]
    metadata = {"dimensions": [{"apiName": "customEvent:" + n} for n in names], "metrics": []}
    payload = ga_payload(
        [(["20261001", "Android", "JP", "skipped", "appOpen", "appResume", "notReady"], [3])],
        [
            "date",
            "platform",
            "countryId",
            "customEvent:action",
            "customEvent:ad_format",
            "customEvent:placement",
            "customEvent:reason",
        ],
        ["eventCount"],
    )
    transport = FakeTransport([metadata, payload])
    report = GA4(transport, config).diagnostics(date(2026, 10, 1), date(2026, 10, 1))
    expressions = transport.calls[1][2]["dimensionFilter"]["andGroup"]["expressions"]
    assert any(
        e["filter"].get("fieldName") == "customEvent:test_ad" and e["filter"]["stringFilter"]["value"] == "0"
        for e in expressions
    )
    assert report.rows[0]["reason"] == "notReady"
    assert sanitize_diagnostics([{"customEvent:action": "PRIVATE-TEXT"}]) == ([], 1)


def test_collection_errors_do_not_invent_zero_or_demo(config):
    class Broken(FakeTransport):
        def call(self, *args, **kwargs):
            raise SafeError("permission", "403")

    bundle = collect(config, date(2026, 10, 1), date(2026, 10, 1), transport=Broken([]))
    assert not bundle.demo and all(r.status == "permission" and r.rows == [] for r in bundle.reports.values())


def test_weighted_aggregation_and_missing_are_distinct():
    df = pd.DataFrame(
        [
            {"date": "2026-10-01", "revenue": 1, "requests": 10, "matched": 10, "impressions": 10},
            {"date": "2026-10-02", "revenue": 9, "requests": 990, "matched": 90, "impressions": 90},
        ]
    )
    result = ad_totals(df).iloc[0]
    assert result["ecpm"] == 100 and result["match_rate"] == 0.1 and result["show_rate"] == 1
    missing = calendar_rows(df, date(2026, 10, 1), date(2026, 10, 3), ["revenue"])
    assert pd.isna(missing.iloc[2]["revenue"]) and missing.iloc[2]["status"] == "missing"
    df.loc[0, "revenue"] = None
    assert pd.isna(ad_totals(df).iloc[0]["revenue"])


def test_arpdau_holds_mismatched_timezones_and_unverified_traffic():
    end = datetime.now(ZoneInfo("Asia/Tokyo")).date() - timedelta(days=1)
    start = end - timedelta(days=5)
    bundle = demo_bundle(start, end)
    assert measured_arpdau(bundle, start, end)[0] is not None
    bundle.config["ga4_revenue_link_verified"] = False
    bundle.reports["admob"].metadata["timezone"] = "America/Los_Angeles"
    assert daily_kpis(bundle, start, end)["arpdau"].isna().all()
    bundle.config["ga4_revenue_link_verified"] = True
    assert daily_kpis(bundle, start, end)["arpdau"].notna().all()
    bundle.config["production_data_verified"] = False
    assert measured_arpdau(bundle, start, end)[0] is None


def test_simulations_separate_request_and_impression_funnels():
    assert funnel_arpdau(10, 0.5, 0.8, 100) == 0.4
    result = simulation(0.4)
    assert list(result["DAU_scenario"]) == [100, 500, 1000, 5000, 10000]
    assert result.iloc[0]["monthly_scenario"] == 1200 and result.iloc[0]["annual_scenario"] == 14600
    assert simulation(None).empty


def test_candidate_hold_for_small_sample_and_unverified():
    bundle = demo_bundle(date(2026, 10, 1), date(2026, 10, 2))
    df = pd.DataFrame(bundle.reports["admob"].rows).query("date >= '2026-10-01' and date <= '2026-10-02'")
    assert candidate_insights(df, df)["判定"].eq("保留").all()
    assert candidate_insights(df, df, False).iloc[0]["判定"] == "保留"


def test_diagnostic_averages_and_csv_formula_protection():
    bundle = demo_bundle(date(2026, 10, 1), date(2026, 10, 2))
    summary = diagnostic_summary(pd.DataFrame(bundle.reports["ga_diagnostics"].rows))
    assert summary.iloc[0]["average_load_ms"] == 750
    csv = export_csv(pd.DataFrame({"label": ["=1+1", "ok"], "value": [None, 0]}), Report("GA4"))
    assert "'=1+1" in csv.decode("utf-8-sig")
    assert ",0.0," in csv.decode("utf-8-sig")


@pytest.mark.parametrize("period", ["本日", "昨日", "直近7日", "直近30日", "直近90日"])
def test_dashboard_mock_renders_without_network(period, monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("STREAMLIT_BROWSER_GATHER_USAGE_STATS", "false")
    monkeypatch.setattr(requests.sessions.Session, "request", lambda *a, **k: pytest.fail("mock must not use network"))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=40)
    app.run()
    app.sidebar.selectbox[0].select(period).run()
    assert not app.exception, [e.message for e in app.exception]


def test_dashboard_live_failure_stays_live_and_keeps_missing(monkeypatch, config):
    from streamlit.testing.v1 import AppTest
    from shukatu_analytics.model import Bundle

    reports = {
        name: Report("AdMob" if name == "admob" else "GA4", "permission", warnings=["HTTP 403"])
        for name in (
            "admob",
            "ga_daily",
            "ga_rolling",
            "ga_period",
            "ga_versions",
            "ga_monetization",
            "ga_retention",
            "ga_diagnostics",
        )
    }
    monkeypatch.setenv("STREAMLIT_BROWSER_GATHER_USAGE_STATS", "false")
    monkeypatch.setattr("shukatu_analytics.security.load_config", lambda: config)
    monkeypatch.setattr("shukatu_analytics.api.collect", lambda *a, **k: Bundle(reports, config))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30).run()
    app.sidebar.radio[0].set_value("実データ（読み取り専用）").run()
    app.sidebar.button[0].click().run()
    assert not app.exception, [e.message for e in app.exception]
    assert any("permission" in warning.value for warning in app.warning)
    assert not any("モックデータです" in warning.value for warning in app.warning)
    assert app.metric[0].value == "—"


def test_month_projection_holds_missing_dates_and_partial_api():
    today = datetime.now(ZoneInfo("Asia/Tokyo")).date()
    bundle = demo_bundle(today - timedelta(days=6), today)
    # On day 1 there are no closed days, and the forecast must remain unavailable.
    actual, forecast, complete = month_projection(bundle)
    assert actual is not None
    if today.day == 1:
        assert forecast is None and not complete
    bundle.reports["admob"].rows = [r for r in bundle.reports["admob"].rows if r["date"] != str(today.replace(day=1))]
    assert month_projection(bundle)[1] is None
    bundle.reports["admob"].status = "partial"
    assert month_projection(bundle)[1] is None


def test_weighted_arpdau_not_arithmetic_average():
    today = datetime.now(ZoneInfo("Asia/Tokyo")).date()
    start, end = today - timedelta(days=2), today - timedelta(days=1)
    bundle = demo_bundle(start, end)
    bundle.reports["admob"].rows = [
        {"date": str(start), "revenue": 10, "impressions": 100, "requests": 100, "matched": 100},
        {"date": str(end), "revenue": 10, "impressions": 100, "requests": 100, "matched": 100},
    ]
    bundle.reports["ga_daily"].rows = [
        {"date": str(start), "dau": 10, "new_users": 1, "engagement_seconds": 100},
        {"date": str(end), "dau": 90, "new_users": 1, "engagement_seconds": 900},
    ]
    assert measured_arpdau(bundle, start, end)[0] == 0.2


def test_ga4_missing_timezone_does_not_authorize_alternative_arpdau():
    today = datetime.now(ZoneInfo("Asia/Tokyo")).date()
    start, end = today - timedelta(days=5), today - timedelta(days=1)
    bundle = demo_bundle(start, end)
    bundle.reports["ga_daily"].metadata = {}
    assert daily_kpis(bundle, start, end)["arpdau"].isna().all()


def test_auth_callback_logging_suppressed_even_if_root_debug(caplog):
    import logging
    from shukatu_analytics.security import quiet_auth_logging

    with caplog.at_level(logging.DEBUG):
        quiet_auth_logging()
        logging.getLogger("google_auth_oauthlib.flow").info("synthetic OAuth callback code must not be logged")
        logging.getLogger("requests_oauthlib.oauth2_session").debug("synthetic OAuth token must not be logged")
    assert "must not be logged" not in caplog.text


def test_candidates_need_comparison_and_detect_own_historical_ecpm_drop():
    current = pd.DataFrame(
        [
            {
                "date": f"2026-10-{day:02d}",
                "ad_unit": "unit",
                "format": "banner",
                "platform": "Android",
                "requests": 2000,
                "matched": 1500,
                "impressions": 1000,
                "revenue": 20,
            }
            for day in range(1, 8)
        ]
    )
    no_history = current.iloc[0:0].copy()
    assert candidate_insights(current, no_history).iloc[0]["判定"] == "保留"
    previous = current.copy()
    previous["revenue"] = 40
    result = candidate_insights(current, previous).iloc[0]
    assert result["判定"] == "確認候補" and "ecpm" in result["根拠"]
