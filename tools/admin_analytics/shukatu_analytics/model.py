from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def days(start: date, end: date):
    for offset in range((end - start).days + 1):
        yield start + timedelta(days=offset)


@dataclass
class Report:
    source: str
    status: str = "ok"
    rows: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    fetched_at: str = field(default_factory=utc_now)

    def to_dict(self):
        return asdict(self)


@dataclass
class Bundle:
    reports: dict[str, Report]
    config: dict
    demo: bool = False


class SafeError(Exception):
    """Only fixed, credential-free messages may cross the API/UI boundary."""

    def __init__(self, status: str, code: str):
        self.status = status
        self.code = code
        super().__init__(code)
