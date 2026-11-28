"""把当班预览单据适配成复测重裁引擎的输入。

复核线与作业时长口径与 :mod:`lamplux.survey_segments.domain` 保持一致，
避免在两个模块里各写一份阈值。
"""
from .contracts import Retest, RevisionReport, ShiftContext, ShiftItem, WorkPhase
from .engine import adjudicate


def review_floor(region: str) -> float:
    return 17.0 if '快速' in region else 11.0


def service_minutes(spacing: float | None) -> int:
    return 21 if spacing is not None and spacing >= 46 else 14


def item_from_decision(row: dict, phase: WorkPhase, protection: int = 0) -> ShiftItem:
    region = row['region']
    interval = row.get('interval')
    lower = float(interval[0]) if interval else 0.0
    spacing = (row.get('raw') or {}).get('spacing')
    booked = row['status'] == 'booked' and row.get('start') is not None
    state = row.get('status', '')
    if state == 'locked':
        protection = 99
    return ShiftItem(
        key=row['key'], region=region, pool=row['pool'], phase=phase,
        floor=review_floor(region), lower_bound=lower,
        arrival=int(row['arrival']), window=int(row['window']),
        duration=service_minutes(spacing), booked=booked,
        start=row.get('start'), end=row.get('end'),
        protection=protection, state=state)


def items_from_decisions(decisions: list[dict], started_keys: frozenset[str] = frozenset(),
                         protection_by_key: dict[str, int] | None = None) -> tuple[ShiftItem, ...]:
    protection_by_key = protection_by_key or {}
    items: list[ShiftItem] = []
    for row in decisions:
        phase = WorkPhase.STARTED if row['key'] in started_keys else WorkPhase.PENDING
        items.append(item_from_decision(row, phase, protection_by_key.get(row['key'], 0)))
    return tuple(items)


def retest_from_payload(row: dict) -> Retest:
    lower = row.get('revised_lower')
    return Retest(key=row['key'],
                  revised_lower=None if lower is None else float(lower),
                  evidence_day=int(row['evidence_day']),
                  note=str(row.get('note', '')))


def revise_shift(decisions: list[dict], retest_rows: list[dict], context: ShiftContext,
                 started_keys: frozenset[str] = frozenset(),
                 protection_by_key: dict[str, int] | None = None) -> RevisionReport:
    """从当班处置单与复测载荷执行一次重裁。"""
    items = items_from_decisions(decisions, started_keys, protection_by_key)
    retests = tuple(retest_from_payload(row) for row in retest_rows)
    return adjudicate(items, retests, context)
