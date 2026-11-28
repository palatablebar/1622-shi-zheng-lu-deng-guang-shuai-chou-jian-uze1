"""迟到复测对当班清单的增量重裁。

设计约束（来自当班操作规则）：

* 未受修订影响的杆保留原窗口，已发窗口不得无故挪动。
* 已开工杆按原读数回查，复测新证据只进下批，不改本班窗口。
* 未开工杆若被修订压到复核线以下，必须进当班补排或转人工。
* 补排先用机动点位（机动点不挤占已发窗口）；机动点不足或无可服务窗时，
  才按风险变化、原点位可顺延与封路余量，裁决是否替换一个低保护点位。
* 相同复测重算必须得到一致结果（纯函数、确定性排序）。
"""
from collections import defaultdict

from .contracts import (
    QueuedEvidence,
    Retest,
    RevisionAction,
    RevisionReport,
    ShiftContext,
    ShiftItem,
    Verdict,
    WorkPhase,
)


class Timeline:
    """按物理杆位（片区+设备组）记录已占时段，半开区间并保留封路余量。"""

    def __init__(self, buffer_minutes: int) -> None:
        self.buffer = buffer_minutes
        self.busy: dict[tuple[str, str], list[tuple[int, int]]] = defaultdict(list)

    def occupy(self, item: ShiftItem, start: int, end: int) -> None:
        lane = item.lane
        for left, right in self.busy[lane]:
            if left < end and start < right:
                raise ValueError(f'{item.key} 与已占时段重叠')
        self.busy[lane].append((start, end))
        self.busy[lane].sort()

    def free_slot(self, item: ShiftItem, context: ShiftContext) -> tuple[int, int] | None:
        """在杆位自身封路区间与当班服务窗交集内寻找第一个可服务窗。"""
        start = max(context.start, item.arrival)
        end_limit = min(context.stop, item.deadline)
        for left, right in self.busy.get(item.lane, ()):
            if right + self.buffer <= start:
                continue
            if start + item.duration + self.buffer <= left:
                break
            start = right + self.buffer
        if start + item.duration > end_limit:
            return None
        return start, start + item.duration

    def slack(self, item: ShiftItem, context: ShiftContext) -> int:
        """原点位封路区间相对作业时长的余量（分钟），用于判断是否可顺延。"""
        end_limit = min(context.stop, item.deadline)
        earliest = max(context.start, item.arrival)
        return max(0, end_limit - earliest - item.duration)


def _retest_index(retests: tuple[Retest, ...]) -> dict[str, Retest]:
    grouped: dict[str, list[Retest]] = defaultdict(list)
    for row in retests:
        grouped[row.key].append(row)
    resolved: dict[str, Retest] = {}
    for key, rows in grouped.items():
        # 同杆多条迟到复测：取证据日最新的一条；同证据日保留确定性的第一条。
        resolved[key] = max(rows, key=lambda row: row.evidence_day)
    return resolved


def _deficit(item: ShiftItem, bound: float) -> float:
    """风险变化量：复核线与修订下界的差额（lx），越大越优先。"""
    return max(0.0, item.floor - bound)


def _sort_risk(item: ShiftItem, retest: Retest) -> float:
    """受影响杆的排序风险；缺测无法重算时视为最高优先（+inf）。"""
    if retest.revised_lower is None:
        return float('inf')
    return _deficit(item, retest.revised_lower)


def adjudicate(items: tuple[ShiftItem, ...], retests: tuple[Retest, ...],
               context: ShiftContext) -> RevisionReport:
    """对当班清单应用迟到复测，返回逐条裁决与资源台账。"""
    if len({row.key for row in items}) != len(items):
        raise ValueError('当班清单出现重复杆位')

    latest_retest = _retest_index(retests)
    known = {row.key: row for row in items}
    unknown = sorted(set(latest_retest) - set(known))
    if unknown:
        raise ValueError(f'复测杆位不在当班清单: {", ".join(unknown)}')

    timeline = Timeline(context.gap_buffer)
    verdicts: dict[str, Verdict] = {}
    queued: list[QueuedEvidence] = []

    # 先把全部已发窗口登记到时间轴，保证补排不会覆盖已占时段。
    for item in items:
        if item.booked and item.start is not None and item.end is not None:
            timeline.occupy(item, item.start, item.end)

    mobile_left = context.mobile_units
    affected = 0
    retained = 0
    manual = 0

    # 受影响杆按风险降序、再按键名确定处理顺序，保证重算幂等。
    affected_items = [item for item in items if item.key in latest_retest]
    affected_items.sort(key=lambda item: (-_sort_risk(item, latest_retest[item.key]), item.key))

    displaced: set[str] = set()
    for item in affected_items:
        retest = latest_retest[item.key]
        before = item.lower_bound
        after = retest.revised_lower

        # 已开工：原读数回查，复测证据只进下批，窗口与资源一律不动。
        if item.phase == WorkPhase.STARTED:
            queued.append(QueuedEvidence(item.key, retest.evidence_day,
                                         '已开工杆按原读数回查，复测新证据只进下批'))
            verdicts[item.key] = Verdict(
                item.key, RevisionAction.BACKCHECK, before, after, item.start, item.end,
                None, '已开工，维持原窗口按原读数回查，新证据转下批')
            continue

        affected += 1

        # 缺测无法重算下界：保守按跌出复核线处理，但只能转人工/补排，不能猜下界。
        crosses = after is None or after < item.floor
        if not crosses:
            retained += 1
            verdicts[item.key] = Verdict(
                item.key, RevisionAction.RETAIN_REVISED, before, after, item.start, item.end,
                None, '复测重算后下界仍不低于复核线，保留原处置与原窗口')
            continue

        # 未开工但已有当班窗口（已发）：不得无故挪走，证据留作下批优先。
        if item.booked:
            queued.append(QueuedEvidence(item.key, retest.evidence_day,
                                         '未开工已发窗口不挪动，复测风险进下批优先复核'))
            verdicts[item.key] = Verdict(
                item.key, RevisionAction.RETAIN, before, after, item.start, item.end,
                None, '已发窗口保留，复测压线下界转下批优先，不在本班挪动')
            continue

        # 未开工且未发窗口、被压到线下：先尝试机动点位补排。
        slot = timeline.free_slot(item, context)
        if mobile_left > 0 and slot is not None:
            start, end = slot
            timeline.occupy(item, start, end)
            mobile_left -= 1
            verdicts[item.key] = Verdict(
                item.key, RevisionAction.MOBILE_BOOK, before, after, start, end, None,
                f'机动点位补排进当班（风险差额 {_deficit(item, after if after is not None else before):.2f} lx）')
            continue

        # 机动点不足或无可服务窗：考虑替换一个低保护点位。
        target = _choose_replacement(item, items, displaced, timeline, context, after)
        if target is not None:
            displaced.add(target.key)
            # 释放被替换杆的原时段，再把高风险杆放进同一窗口。
            timeline.busy[target.lane] = [
                span for span in timeline.busy.get(target.lane, ())
                if not (target.start == span[0] and target.end == span[1])
            ]
            start, end = target.start, target.end  # type: ignore[assignment]
            timeline.occupy(item, start, end)
            verdicts[item.key] = Verdict(
                item.key, RevisionAction.REPLACE, before, after, start, end, target.key,
                f'机动点不可用，替换低保护点位 {target.key}（其保护 {target.protection}）补排')
            # 被替换杆优先在自身封路区间内顺延；顺延不了转下批。
            moved = timeline.free_slot(target, context)
            if moved is not None and timeline.slack(target, context) >= context.gap_buffer:
                m_start, m_end = moved
                timeline.occupy(target, m_start, m_end)
                verdicts[target.key] = Verdict(
                    target.key, RevisionAction.DEMOTE, target.lower_bound, target.lower_bound,
                    m_start, m_end, item.key,
                    f'原点位可顺延（封路余量 {timeline.slack(target, context)} 分钟），让窗给 {item.key}')
            else:
                queued.append(QueuedEvidence(target.key, retest.evidence_day,
                                             f'低保护点位被 {item.key} 替换且无顺延窗，进下批'))
                verdicts[target.key] = Verdict(
                    target.key, RevisionAction.DEMOTE, target.lower_bound, target.lower_bound,
                    None, None, item.key, f'让窗给 {item.key}，本杆无可顺延窗口，转下批')
            continue

        # 两条补排路径都走不通：转人工，保留依据。
        manual += 1
        reason = '复测压到复核线以下，但机动点已尽且无低保护点位可替换，转人工'
        if slot is None:
            reason = '复测压到复核线以下，且无完整可服务窗（封路余量不足），转人工'
        verdicts[item.key] = Verdict(
            item.key, RevisionAction.MANUAL, before, after, None, None, None, reason)

    # 未受修订影响的杆一律保留原窗口/原处置。
    for item in items:
        if item.key not in verdicts:
            retained += 1
            verdicts[item.key] = Verdict(
                item.key, RevisionAction.RETAIN, item.lower_bound, item.lower_bound,
                item.start, item.end, None, '未受复测影响，保留原窗口与原处置')

    ordered = tuple(verdicts[key] for key in sorted(verdicts))
    ledger = _ledger(items, ordered, context.mobile_units, mobile_left)
    summary = (f'受理复测 {len(latest_retest)} 杆，受影响未开工 {affected} 杆；'
               f'保留 {retained} 杆，转人工 {manual} 杆，机动点剩余 {mobile_left}')
    return RevisionReport(ordered, tuple(queued), context.mobile_units - mobile_left, mobile_left,
                          affected, retained, manual, summary, ledger)


def _choose_replacement(item: ShiftItem, items: tuple[ShiftItem, ...], displaced: set[str],
                        timeline: Timeline, context: ShiftContext, after: float | None) -> ShiftItem | None:
    """挑选可被替换的最低保护点位。

    条件：同物理杆位、未开工、已发窗、未被替换过、保护最低、风险不高于申请杆、
    且其窗口能容纳申请杆作业并满足封路余量。
    """
    candidates: list[ShiftItem] = []
    incoming_risk = _deficit(item, after if after is not None else item.lower_bound)
    for target in items:
        if target.key == item.key or target.key in displaced:
            continue
        if target.lane != item.lane or target.phase != WorkPhase.PENDING or not target.booked:
            continue
        if target.protection >= 99:  # 高保护/锁定点位不可替换
            continue
        if _deficit(target, target.lower_bound) > incoming_risk:
            continue
        if target.start is None or target.end is None:
            continue
        # 申请杆须能在被替换杆的原窗口内完成作业。
        if item.duration > (target.end - target.start):
            continue
        # 被替换杆自身还需具备顺延空间，否则不让窗。
        if timeline.slack(target, context) < context.gap_buffer:
            continue
        candidates.append(target)
    if not candidates:
        return None
    # 保护最低优先；同保护取风险差额最小、再按键名，保证确定性。
    candidates.sort(key=lambda row: (row.protection, _deficit(row, row.lower_bound), row.key))
    return candidates[0]


def _ledger(items: tuple[ShiftItem, ...], verdicts: tuple[Verdict, ...],
            mobile_total: int, mobile_left: int) -> dict:
    by_action: dict[str, int] = defaultdict(int)
    indexed = {row.key: row for row in verdicts}
    for row in verdicts:
        by_action[row.action.value] += 1
    booked_kept = sum(1 for item in items
                      if item.booked and indexed[item.key].action
                      in (RevisionAction.RETAIN, RevisionAction.RETAIN_REVISED, RevisionAction.BACKCHECK))
    return {'mobile_total': mobile_total, 'mobile_left': mobile_left,
            'booked_windows_kept': booked_kept,
            'action_counts': dict(sorted(by_action.items()))}
