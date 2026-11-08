from datetime import date, datetime, timezone

import pytest

from app.domain.deadline_resolver import is_overdue, resolve_deadline


def relative(unit='days', amount=7, anchor='receipt'):
    return {'kind': 'relative', 'unit': unit, 'amount': amount, 'anchor': anchor}


@pytest.mark.parametrize('value', ['2026-11-23', date(2020, 2, 29)])
def test_absolute_is_literal_and_independent_of_anchors(value):
    result = resolve_deadline({'kind': 'absolute', 'date': value}, receipt_date=date(2030, 1, 1))
    assert result.status == 'resolved' and result.due_date == (date.fromisoformat(value) if isinstance(value, str) else value)
    assert result.anchor_date is None


@pytest.mark.parametrize('mention', [{}, {'kind': 'none'}])
def test_no_deadline(mention):
    assert resolve_deadline(mention).status == 'none'


@pytest.mark.parametrize('unit,amount,start,expected', [
    ('days', 7, '2026-12-28', '2027-01-04'),
    ('days', 1, '2024-02-28', '2024-02-29'),
    ('weeks', 2, '2026-11-01', '2026-11-15'),
    ('months', 1, '2026-01-31', '2026-02-28'),
    ('months', 1, '2024-01-31', '2024-02-29'),
    ('months', 13, '2023-01-31', '2024-02-29'),
    ('months', 2, '2026-12-31', '2027-02-28'),
])
def test_calendar_arithmetic_and_clamping(unit, amount, start, expected):
    result = resolve_deadline(relative(unit, amount), receipt_date=start)
    assert result.status == 'resolved' and result.due_date == date.fromisoformat(expected)
    assert result.anchor_date == date.fromisoformat(start)


@pytest.mark.parametrize('anchor,warning', [('receipt', 'receipt_date_unknown'), ('letter_date', 'letter_date_unknown')])
def test_missing_anchor_is_pending(anchor, warning):
    result = resolve_deadline(relative(anchor=anchor))
    assert result.status == 'needs_anchor' and result.due_date is None and result.warnings == (warning,)


def test_letter_date_is_used_instead_of_receipt():
    result = resolve_deadline(relative(anchor='letter_date'), letter_date='2026-10-20', receipt_date='2026-11-20')
    assert result.due_date == date(2026, 10, 27)


@pytest.mark.parametrize('anchor', ['other', 'unknown', None])
def test_other_is_not_guessed_even_if_dates_exist(anchor):
    result = resolve_deadline(relative(anchor=anchor), receipt_date='2026-11-01', letter_date='2026-10-01')
    assert result.status == 'unresolvable' and result.warnings == ('deadline_anchor_unsupported',)


def test_business_days_are_unsupported_even_when_anchor_is_missing():
    result = resolve_deadline(relative('business_days'))
    assert result.status == 'unresolvable' and result.warnings == ('business_days_unsupported',)


@pytest.mark.parametrize('mention,receipt', [
    ({'kind': 'invalid'}, None), ({'kind': 'absolute', 'date': '2026-02-30'}, None),
    ({'kind': 'absolute', 'date': '20261123'}, None), ({'kind': 'absolute', 'date': None}, None),
    (relative(amount=0), '2026-01-01'), (relative(amount=-1), None), (relative(amount=True), None),
    (relative(amount=10001), None), (relative(unit='years'), None), (relative(), 'invalid'),
    (relative(), '9999-12-31'), (relative('months', 10000), '9999-01-01'),
])
def test_malformed_or_overflowing_deadlines_are_warnings(mention, receipt):
    result = resolve_deadline(mention, receipt_date=receipt)
    assert result.status == 'unresolvable' and result.due_date is None and result.warnings == ('invalid_deadline',)


def test_overdue_uses_configured_timezone_and_strictly_previous_day():
    instant = datetime(2026, 11, 8, 23, 30, tzinfo=timezone.utc)
    due = date(2026, 11, 8)
    assert is_overdue(due, 'Europe/Berlin', now=instant)
    assert not is_overdue(due, 'America/Bogota', now=instant)
    assert not is_overdue(None, 'Europe/Berlin', now=instant)
    assert is_overdue(date(2000, 1, 1), 'Europe/Berlin')
    with pytest.raises(ValueError, match='aware'):
        is_overdue(due, 'Europe/Berlin', now=datetime(2026, 11, 8))
