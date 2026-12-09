"""Durable aggregate history. Transactional replacement, per-day coverage, no credentials."""

import hashlib
import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .model import Report, SafeError, days, utc_now
from .security import outside_repo

MAX_DAYS = 2555


def period_source_status(report, start, end):
    """Check only the dates participating in this calculation."""
    quality = report.metadata.get("day_quality")
    if quality is None:
        return report.status
    statuses = [quality.get(str(day), "unqueried") for day in days(start, end)]
    if not statuses or any(status not in ("ok", "empty") for status in statuses):
        return "partial"
    return "ok" if "ok" in statuses else "missing"


def scope_key(config, platform="ALL", country=""):
    keys = ("publisher_id", "property_id", "currency", "expected_admob_timezone", "expected_ga4_timezone", "targets")
    identity = {key: config[key] for key in keys}
    identity.update(platform=platform, country=country, schema=1)
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


class HistoryStore:
    def __init__(self, path: Path):
        self.path = outside_repo(path)
        with self.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS history_day (
                scope TEXT, dataset TEXT, day TEXT, status TEXT, rows_json TEXT, metadata_json TEXT,
                warnings_json TEXT, fetched_at TEXT, PRIMARY KEY(scope,dataset,day))""")
            db.execute("""CREATE TABLE IF NOT EXISTS history_issue (
                scope TEXT, dataset TEXT, day TEXT, status TEXT, warning TEXT, attempted_at TEXT,
                PRIMARY KEY(scope,dataset,day))""")

    def connect(self):
        return sqlite3.connect(self.path, timeout=30)

    def coverage(self, scope, dataset, start, end):
        with self.connect() as db:
            rows = db.execute(
                "SELECT day,status,fetched_at FROM history_day WHERE scope=? AND dataset=? AND day BETWEEN ? AND ? ORDER BY day",
                (scope, dataset, str(start), str(end)),
            ).fetchall()
        return {day: {"status": status, "fetched_at": stamp} for day, status, stamp in rows}

    def plan(self, scope, dataset, start, end, force=False, now=None):
        now = now or datetime.now(timezone.utc)
        covered = self.coverage(scope, dataset, start, end)
        with self.connect() as db:
            retry_days = {
                r[0]
                for r in db.execute(
                    "SELECT day FROM history_issue WHERE scope=? AND dataset=? AND day BETWEEN ? AND ?",
                    (scope, dataset, str(start), str(end)),
                )
            }
        recent_start = now.date() - timedelta(days=35 if dataset == "ga_retention" else 7)
        needed = []
        for day in days(start, end):
            saved = covered.get(str(day))
            if force or str(day) in retry_days or not saved or saved["status"] not in ("ok", "empty"):
                needed.append(day)
            elif day >= recent_start and (now - datetime.fromisoformat(saved["fetched_at"])).total_seconds() >= 3600:
                needed.append(day)
        # At most 30 days/request, and never span a previously completed gap.
        windows = []
        for day in needed:
            if windows and day == windows[-1][1] + timedelta(days=1) and (day - windows[-1][0]).days < 30:
                windows[-1] = (windows[-1][0], day)
            else:
                windows.append((day, day))
        return windows

    def save(self, scope, dataset, start, end, report):
        by_day = {}
        for row in report.rows:
            if not start <= date.fromisoformat(row["date"]) <= end:
                raise SafeError("failed", "要求期間外の行を検出したため履歴に保存しません")
            by_day.setdefault(row["date"], []).append(row)
        success = report.status in ("ok", "missing")
        with self.connect() as db:
            for day in days(start, end):
                stamp = str(day)
                values = by_day.get(stamp, [])
                previous = db.execute(
                    "SELECT status FROM history_day WHERE scope=? AND dataset=? AND day=?", (scope, dataset, stamp)
                ).fetchone()
                if not success:
                    db.execute(
                        "INSERT OR REPLACE INTO history_issue VALUES (?,?,?,?,?,?)",
                        (scope, dataset, stamp, report.status, " / ".join(report.warnings), utc_now()),
                    )
                    # Preserve complete old snapshots; never replace them with partial/failed data.
                    if previous and previous[0] in ("ok", "empty"):
                        continue
                else:
                    db.execute(
                        "DELETE FROM history_issue WHERE scope=? AND dataset=? AND day=?", (scope, dataset, stamp)
                    )
                status = ("ok" if values else "empty") if success else report.status
                db.execute(
                    "INSERT OR REPLACE INTO history_day VALUES (?,?,?,?,?,?,?,?)",
                    (
                        scope,
                        dataset,
                        stamp,
                        status,
                        json.dumps(values),
                        json.dumps(report.metadata),
                        json.dumps(report.warnings),
                        report.fetched_at,
                    ),
                )

    def read(self, scope, dataset, start, end, source):
        report = Report(source)
        with self.connect() as db:
            saved = db.execute(
                "SELECT day,status,rows_json,metadata_json,warnings_json,fetched_at FROM history_day WHERE scope=? AND dataset=? AND day BETWEEN ? AND ? ORDER BY day",
                (scope, dataset, str(start), str(end)),
            ).fetchall()
            issues = db.execute(
                "SELECT day,status,warning FROM history_issue WHERE scope=? AND dataset=? AND day BETWEEN ? AND ?",
                (scope, dataset, str(start), str(end)),
            ).fetchall()
        for _, _, rows, meta, warnings, _ in saved:
            report.rows.extend(json.loads(rows))
            report.metadata.update(json.loads(meta))
            report.warnings.extend(json.loads(warnings))
        counts = {}
        day_quality = {}
        for _, status, *_ in saved:
            counts[status] = counts.get(status, 0) + 1
        for day, status, *_ in saved:
            day_quality[day] = status
        for day, status, _ in issues:
            day_quality[day] = "refresh_failed:" + status
        expected = (end - start).days + 1
        if issues or len(saved) != expected or any(s not in ("ok", "empty") for s in counts):
            report.status = "partial"
            report.warnings.extend(warning for _, _, warning in issues)
            report.warnings.append(
                "履歴に未取得・部分取得・再取得失敗があります。保存済みの成功値は保持しますが、新しい値として扱いません。"
            )
        elif not report.rows:
            report.status = "missing"
        if saved:
            report.fetched_at = min(r[5] for r in saved)
        observed = [r["date"] for r in report.rows]
        report.metadata.update(
            start=str(start),
            end=str(end),
            history=True,
            coverage=counts,
            requested_days=expected,
            unqueried_days=expected - len(saved),
            refresh_issue_days=len(issues),
            earliest_observed=min(observed) if observed else None,
            latest_observed=max(observed) if observed else None,
            oldest_component_fetch=report.fetched_at,
            latest_component_fetch=max((r[5] for r in saved), default=None),
            day_quality=day_quality,
        )
        report.warnings = list(dict.fromkeys(report.warnings))
        return report

    def sync(self, scope, dataset, start, end, fetch, source, force=False, progress=None):
        windows = self.plan(scope, dataset, start, end, force=force)
        for index, (first, last) in enumerate(windows):
            if progress:
                progress(dataset, index + 1, len(windows), first, last)
            try:
                report = fetch(first, last)
            except SafeError as exc:
                report = Report(source, exc.status, warnings=[exc.code])
            except Exception:
                report = Report(source, "failed", warnings=["履歴取得に失敗しました。応答本文は表示しません。"])
            self.save(scope, dataset, first, last, report)
            if report.status in ("authentication", "permission", "quota", "configuration"):
                break  # Do not exhaust quota by repeating a global failure across years.
        result = self.read(scope, dataset, start, end, source)
        result.metadata["planned_windows"] = len(windows)
        return result
