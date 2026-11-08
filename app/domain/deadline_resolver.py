"""ADR-011 / SAD 8.6: date-only arithmetic; no business-day or legal rules."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import re
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta


@dataclass(frozen=True)
class DeadlineResolution:
    status: str
    due_date: date | None = None
    anchor_date: date | None = None
    warnings: tuple[str, ...] = ()


def _date(value):
    if type(value) is date:
        return value
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise ValueError('invalid_date')
    return date.fromisoformat(value)


def resolve_deadline(mention: dict, *, receipt_date=None, letter_date=None) -> DeadlineResolution:
    kind = mention.get('kind', 'none')
    if kind == 'none':
        return DeadlineResolution('none')
    try:
        if kind == 'absolute':
            return DeadlineResolution('resolved', _date(mention.get('date')))
        if kind != 'relative':
            return DeadlineResolution('unresolvable', warnings=('invalid_deadline',))
        unit = mention.get('unit')
        if unit == 'business_days':
            return DeadlineResolution('unresolvable', warnings=('business_days_unsupported',))
        amount = mention.get('amount')
        if type(amount) is not int or not 1 <= amount <= 10000 or unit not in ('days', 'weeks', 'months'):
            return DeadlineResolution('unresolvable', warnings=('invalid_deadline',))
        anchor = mention.get('anchor')
        if anchor not in ('receipt', 'letter_date'):
            return DeadlineResolution('unresolvable', warnings=('deadline_anchor_unsupported',))
        value = receipt_date if anchor == 'receipt' else letter_date
        if value is None:
            code = 'receipt_date_unknown' if anchor == 'receipt' else 'letter_date_unknown'
            return DeadlineResolution('needs_anchor', warnings=(code,))
        start = _date(value)
        delta = relativedelta(months=amount) if unit == 'months' else timedelta(days=amount * (7 if unit == 'weeks' else 1))
        return DeadlineResolution('resolved', start + delta, start)
    except (ValueError, OverflowError):
        return DeadlineResolution('unresolvable', warnings=('invalid_deadline',))


def is_overdue(due_date: date | None, app_timezone: str, *, now: datetime | None = None) -> bool:
    instant = now if now is not None else datetime.now(timezone.utc)
    if instant.tzinfo is None:
        raise ValueError('An aware clock is required')
    return due_date is not None and due_date < instant.astimezone(ZoneInfo(app_timezone)).date()
