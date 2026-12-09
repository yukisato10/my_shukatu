from datetime import date, timedelta

import pandas as pd
import pytest

from shukatu_analytics.api import AdMob, RAW
from shukatu_analytics.ecpm_investigation import aggregate, best_split
from shukatu_analytics.history import HistoryStore, period_source_status
from shukatu_analytics.longitudinal import summarize
from shukatu_analytics.model import Bundle, Report


def test_out_of_period_missing_day_does_not_disable_healthy_month(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    start, end = date(2026, 5, 1), date(2026, 5, 31)
    ads = [
        {"date": str(start + timedelta(days=i)), "revenue": 10, "requests": 100, "matched": 80, "impressions": 50}
        for i in range(31)
    ]
    users = [{"date": str(start + timedelta(days=i)), "dau": 10} for i in range(31)]
    store.save("s", "admob", start, end, Report("AdMob", rows=ads, metadata={"timezone": "Asia/Tokyo"}))
    store.save("s", "ga_daily", start, end, Report("GA4", rows=users, metadata={"timeZone": "Etc/GMT-9"}))
    reports = {name: store.read("s", name, start - timedelta(days=1), end, name) for name in ("admob", "ga_daily")}
    assert reports["admob"].status == "partial"
    bundle = Bundle(reports, {"production_data_verified": False})
    result = summarize(bundle, start, end, "May")
    assert result["admob_report_status"] == "ok" and result["coverage_status"] == "complete_rows"
    assert result["reference_arpdau"] == 1
    assert result["evaluation"] == "reference_only_unverified"
    bad = Report("AdMob", "failed", warnings=["network"])
    store.save("s", "admob", start, start, bad)
    reports["admob"] = store.read("s", "admob", start - timedelta(days=1), end, "AdMob")
    assert period_source_status(reports["admob"], start, end) == "partial"
    assert summarize(Bundle(reports, bundle.config), start, end, "May")["reference_arpdau"] is None


def test_unknown_global_warning_is_not_silently_ignored():
    report = Report("AdMob", "partial")
    assert period_source_status(report, date(2026, 6, 1), date(2026, 6, 30)) == "partial"


def test_weighted_ctr_not_daily_average_and_unknown_not_zero():
    df = pd.DataFrame(
        [
            {
                "date": "2026-06-01",
                "format": "banner",
                "revenue": 1,
                "impressions": 10,
                "clicks": 1,
                "requests": 10,
                "matched": 10,
            },
            {
                "date": "2026-06-02",
                "format": "banner",
                "revenue": 9,
                "impressions": 990,
                "clicks": 9,
                "requests": 1000,
                "matched": 990,
            },
        ]
    )
    row = aggregate(df, ["format"]).iloc[0]
    assert row["ctr"] == 0.01 and row["ecpm"] == 10 and row["clicks"] == 10
    df.loc[0, "clicks"] = None
    assert pd.isna(aggregate(df, ["format"]).iloc[0]["ctr"])


def test_click_api_metric_is_opt_in_and_missing_clicks_stay_unknown():
    class T:
        def call(self, *args):
            return [
                {"header": {"localizationSettings": {"currencyCode": "JPY"}}},
                {
                    "row": {
                        "dimensionValues": {"DATE": {"value": "20260601"}, "APP": {"value": "app"}},
                        "metricValues": {"CLICKS": {"integerValue": "0"}},
                    }
                },
                {"footer": {"matchingRowCount": 1}},
            ]

    config = {"publisher_id": "pub-1", "currency": "JPY", "targets": [{"platform": "iOS", "admob_app_id": "app"}]}
    default = AdMob(T(), config)
    assert default.metrics == RAW
    row = AdMob(T(), config, metrics=RAW + ("CLICKS",))._chunk(date(2026, 6, 1), date(2026, 6, 1)).rows[0]
    assert row["clicks"] == 0 and row["impressions"] is None


def test_exploratory_split_finds_known_step_and_requires_sample():
    rows = []
    start = date(2026, 6, 1)
    for i in range(60):
        ecpm = 100 if i < 30 else 20
        rows.append({"date": str(start + timedelta(days=i)), "ecpm": ecpm, "impressions": 1000, "revenue": ecpm})
    result = best_split(pd.DataFrame(rows))
    assert result["candidate_date"] == "2026-07-01" and result["ratio"] == pytest.approx(0.2)
    assert best_split(pd.DataFrame(rows[:20])) is None


def test_report_html_never_renders_python_none_and_explains_empty(tmp_path):
    from shukatu_analytics.demo import demo_bundle
    from shukatu_analytics.reporting import write_report

    b = demo_bundle(date(2026, 12, 1), date(2026, 12, 1))
    target = write_report(b, date(2026, 12, 1), date(2026, 12, 1), tmp_path / "report")
    content = target.read_text(encoding="utf-8")
    assert "<td>None</td>" not in content
    assert "Not calculated:" in content


def test_offline_cli_reads_only_public_period(tmp_path, monkeypatch):
    import sys
    from shukatu_analytics import reporting

    config = {
        "public_release_date": "2026-03-22",
        "publisher_id": "pub-1",
        "property_id": "2",
        "currency": "JPY",
        "expected_admob_timezone": "Asia/Tokyo",
        "expected_ga4_timezone": "Asia/Tokyo",
        "targets": [],
    }
    calls = []

    def read(self, scope, dataset, start, end, source):
        calls.append((dataset, start, end))
        return Report(source)

    monkeypatch.setattr(reporting, "load_config", lambda: config)
    monkeypatch.setattr(reporting, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(reporting.HistoryStore, "read", read)
    monkeypatch.setattr(reporting, "write_report", lambda *args: tmp_path / "result.html")
    monkeypatch.setattr(sys, "argv", ["reporting", "--offline", "--days", "2555", "--end", "2026-12-08"])
    reporting.main()
    assert len(calls) == 2 and all(start == date(2026, 3, 22) for _, start, _ in calls)


def test_investigation_writes_offline_plot_and_csv(tmp_path, monkeypatch):
    import requests
    from shukatu_analytics.ecpm_investigation import write_investigation
    from shukatu_analytics.history import scope_key

    monkeypatch.setattr(requests.sessions.Session, "request", lambda *a, **k: pytest.fail("offline export network"))
    monkeypatch.setenv("MPLCONFIGDIR", str(tmp_path / "mpl"))
    config = {
        "publisher_id": "pub-1",
        "property_id": "2",
        "currency": "JPY",
        "expected_admob_timezone": "Asia/Tokyo",
        "expected_ga4_timezone": "Asia/Tokyo",
        "targets": [{"platform": "iOS"}],
        "production_data_verified": False,
    }
    s = HistoryStore(tmp_path / "facts.sqlite3")
    rows = []
    for i in range(60):
        for form in ["banner", "app_open"]:
            rows.append(
                {
                    "date": str(date(2026, 5, 1) + timedelta(days=i)),
                    "format": form,
                    "country": "JP",
                    "revenue": 10,
                    "requests": 100,
                    "matched": 90,
                    "impressions": 80,
                    "clicks": 1,
                }
            )
    s.save(scope_key(config, "iOS"), "admob_clicks_v1", date(2026, 5, 1), date(2026, 6, 29), Report("AdMob", rows=rows))
    target, tables = write_investigation(config, s, date(2026, 6, 29), tmp_path / "output")
    assert target.exists() and (target.parent / "ecpm_ctr_trends.png").exists()
    assert (target.parent / "daily_japan_ecpm_ctr.csv").exists()
    assert len(tables["daily_ecpm_ctr"]) == 120
