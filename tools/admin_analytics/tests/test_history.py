from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

from shukatu_analytics.api import AdMob
from shukatu_analytics.demo import demo_bundle
from shukatu_analytics.history import HistoryStore, scope_key
from shukatu_analytics.longitudinal import (
    factor_attribution,
    format_mix_attribution,
    period_table,
    recovery_scenarios,
    top_months,
)
from shukatu_analytics.model import Report


def test_durable_history_difference_and_empty_days(tmp_path):
    path = tmp_path / "history.sqlite3"
    store = HistoryStore(path)
    a, b = date(2020, 1, 1), date(2020, 1, 3)
    calls = []

    def fetch(first, last):
        calls.append((first, last))
        return Report("AdMob", rows=[{"date": str(first), "revenue": 0}], metadata={"currency": "JPY"})

    result = store.sync("scope", "admob", a, b, fetch, "AdMob")
    assert result.rows[0]["revenue"] == 0 and result.metadata["coverage"] == {"ok": 1, "empty": 2}
    reopened = HistoryStore(path)
    assert reopened.plan("scope", "admob", a, b) == []
    reopened.sync("scope", "admob", a, b + timedelta(days=1), fetch, "AdMob")
    assert calls == [(a, b), (b + timedelta(days=1), b + timedelta(days=1))]


def test_failed_refresh_never_overwrites_success_and_is_visible(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    day = date(2020, 1, 1)
    good = Report("AdMob", rows=[{"date": str(day), "revenue": 123}])
    store.save("s", "admob", day, day, good)
    store.sync(
        "s",
        "admob",
        day,
        day,
        lambda a, b: Report("AdMob", "failed", warnings=["network failure"]),
        "AdMob",
        force=True,
    )
    result = store.read("s", "admob", day, day, "AdMob")
    assert result.status == "partial" and result.rows[0]["revenue"] == 123
    assert result.fetched_at == good.fetched_at and result.metadata["refresh_issue_days"] == 1
    # A later normal sync must retry a previously failed refresh, even when good rows are retained.
    assert store.plan("s", "admob", day, day) == [(day, day)]
    store.sync("s", "admob", day, day, lambda a, b: good, "AdMob")
    assert store.read("s", "admob", day, day, "AdMob").status == "ok"


def test_refresh_recent_days_and_immature_cohorts(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    now = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
    first, last = date(2026, 11, 1), date(2026, 12, 8)
    saved = Report("GA4", fetched_at="2026-12-09T08:00:00+00:00")
    store.save("s", "ga_daily", first, last, saved)
    store.save("s", "ga_retention", first, last, saved)
    daily = store.plan("s", "ga_daily", first, last, now=now)
    cohorts = store.plan("s", "ga_retention", first, last, now=now)
    assert daily[0][0] == date(2026, 12, 2)
    assert cohorts[0][0] == date(2026, 11, 4)


def test_history_partial_response_retried_and_idempotent(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    day = date(2020, 1, 1)
    report = Report("AdMob", "partial", rows=[{"date": str(day), "revenue": 1}])
    store.save("s", "admob", day, day, report)
    assert store.plan("s", "admob", day, day) == [(day, day)]
    report.status = "ok"
    store.save("s", "admob", day, day, report)
    store.save("s", "admob", day, day, report)
    assert len(store.read("s", "admob", day, day, "AdMob").rows) == 1


def test_history_fingerprint_separates_targets_currency_and_filters():
    config = {
        "publisher_id": "pub-1",
        "property_id": "2",
        "currency": "JPY",
        "expected_admob_timezone": "Asia/Tokyo",
        "expected_ga4_timezone": "Asia/Tokyo",
        "targets": [{"platform": "iOS", "stream_id": "3"}],
    }
    original = scope_key(config, "iOS")
    assert original != scope_key({**config, "currency": "USD"}, "iOS")
    assert original != scope_key(config, "iOS", "JP")
    assert original == scope_key({**config, "production_data_verified": True}, "iOS")


def test_admob_empty_footer_is_valid_empty_response():
    class T:
        def call(self, *args):
            return [{"header": {"localizationSettings": {"currencyCode": "JPY"}}}, {"footer": {}}]

    config = {"publisher_id": "pub-1", "currency": "JPY", "targets": [{"platform": "iOS", "admob_app_id": "app"}]}
    result = AdMob(T(), config)._chunk(date(2020, 1, 1), date(2020, 1, 30))
    assert result.status == "missing" and result.rows == []


def test_periods_do_not_impute_missing_days_or_sum_users_as_mau():
    b = demo_bundle(date(2026, 10, 1), date(2026, 11, 30))
    b.reports["admob"].rows = [r for r in b.reports["admob"].rows if r["date"] != "2026-10-02"]
    result = period_table(b, date(2026, 10, 1), date(2026, 11, 30))
    october = result.loc[result["period"] == "2026-10"].iloc[0]
    assert october["coverage_status"] == "incomplete_rows" and pd.isna(october["reference_arpdau"])
    assert pd.isna(october["mean_daily_revenue"])
    assert "mau" not in result.columns
    # Revenue rank retains incomplete calendar months with labels; efficiency rank excludes them.
    assert "2026-10" in top_months(result)["period"].tolist()
    assert "2026-10" not in top_months(result, "reference_arpdau")["period"].tolist()


def test_factor_attribution_is_exact_symmetric_and_handles_zero():
    a = {"average_dau": 100, "requests_per_user_day": 5, "match_rate": 0.8, "show_rate": 0.5, "ecpm": 100}
    b = {"average_dau": 80, "requests_per_user_day": 6, "match_rate": 0.9, "show_rate": 0.6, "ecpm": 50}
    forward = factor_attribution(a, b)
    expected = 80 * 6 * 0.9 * 0.6 * 50 / 1000 - 100 * 5 * 0.8 * 0.5 * 100 / 1000
    assert forward["revenue_change_per_day"].sum() == pytest.approx(expected)
    reverse = factor_attribution(b, a)
    assert forward["revenue_change_per_day"].tolist() == pytest.approx((-reverse["revenue_change_per_day"]).tolist())
    assert factor_attribution({**a, "ecpm": 0}, b)["revenue_change_per_day"].sum() == pytest.approx(12.96)
    assert factor_attribution({**a, "average_dau": None}, b).empty


def test_format_mix_decomposition_does_not_double_count():
    a = pd.DataFrame(
        [{"format": "banner", "impressions": 100, "ecpm": 10}, {"format": "native", "impressions": 100, "ecpm": 100}]
    )
    b = pd.DataFrame(
        [{"format": "banner", "impressions": 150, "ecpm": 20}, {"format": "native", "impressions": 50, "ecpm": 120}]
    )
    result = format_mix_attribution(a, b, 1, 1)
    assert result["revenue_change_per_day"].sum() == pytest.approx((150 * 20 + 50 * 120 - 100 * 10 - 100 * 100) / 1000)
    assert format_mix_attribution(a, b.iloc[:1], 1, 1).empty


def test_historical_scenarios_are_hypothetical_and_do_not_fill_unknowns():
    current = {"reference_arpdau": 0.2, "requests_per_user_day": 5, "match_rate": 0.8, "show_rate": 0.5, "ecpm": 100}
    historical = pd.DataFrame([{"period": "2026-06", "show_rate": 0.7, "ecpm": 200, "reference_arpdau": 1.0}])
    result = recovery_scenarios(current, historical)
    assert result.iloc[0]["monthly_30day_estimate"] == 600
    assert result.iloc[-1]["monthly_30day_estimate"] == 3000
    assert result["status"].eq("hypothetical_not_forecast").all()


@pytest.mark.parametrize("period_index", [5, 6, 7])
def test_long_dashboard_mock_renders(period_index, monkeypatch):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    import requests

    monkeypatch.setattr(requests.sessions.Session, "request", lambda *a, **k: pytest.fail("mock network"))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=90).run()
    app.sidebar.selectbox[0].select(app.sidebar.selectbox[0].options[period_index]).run(timeout=90)
    assert not app.exception, [e.message for e in app.exception]


def test_html_report_is_local_aggregate_only(tmp_path, monkeypatch):
    import requests
    from shukatu_analytics.reporting import write_report

    monkeypatch.setattr(
        requests.sessions.Session, "request", lambda *a, **k: pytest.fail("offline export must not use network")
    )
    bundle = demo_bundle(date(2026, 10, 1), date(2026, 11, 30))
    bundle.config["unused_private_token"] = "SYNTHETIC_MUST_NOT_EXPORT"
    target = write_report(bundle, date(2026, 10, 1), date(2026, 11, 30), tmp_path / "exports")
    assert target.exists() and (target.parent / "top5_current.csv").exists()
    assert "SYNTHETIC_MUST_NOT_EXPORT" not in target.read_text(encoding="utf-8")
    assert "<script src=" not in target.read_text(encoding="utf-8")


def test_native_scenario_requires_real_impression_growth_not_only_fewer_requests():
    from shukatu_analytics.longitudinal import native_visibility_scenarios, summarize
    from shukatu_analytics.metrics import ad_totals, frame, select

    a, b = date(2026, 10, 1), date(2026, 10, 7)
    bundle = demo_bundle(a, b)
    native = ad_totals(select(frame(bundle.reports["admob"]), a, b), ["format"]).query("format == 'native'").iloc[0]
    historical = pd.DataFrame([{"period": "baseline", "format": "native", "show_rate": native["show_rate"]}])
    result = native_visibility_scenarios(bundle, a, b, historical)
    current = summarize(bundle, a, b, "current")
    assert result.iloc[0]["increment_vs_current"] == pytest.approx(0)
    assert result.iloc[0]["total_monthly_30day_estimate"] == pytest.approx(current["reference_arpdau"] * 100 * 30)
