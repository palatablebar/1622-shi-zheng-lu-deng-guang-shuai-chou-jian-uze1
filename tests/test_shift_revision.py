"""迟到复测重裁引擎的回归用例。

本文件只依赖标准库与被测包，既可由 pytest 收集，也可直接
``python tests/test_shift_revision.py`` 运行（见文件末尾 runner）。
"""
from dataclasses import replace

from lamplux.shift_revision.contracts import (
    Retest,
    RevisionAction,
    ShiftContext,
    ShiftItem,
    WorkPhase,
)
from lamplux.shift_revision.engine import adjudicate
from lamplux.shift_revision.service import items_from_decisions, revise_shift


def make_item(key, *, region='住区支路', pool='ROAD-1', phase=WorkPhase.PENDING,
              floor=11.0, lower=12.0, arrival=400, window=200, duration=14,
              booked=False, start=None, end=None, protection=0, state=''):
    if booked and start is None:
        start, end = arrival, arrival + duration
    return ShiftItem(key, region, pool, phase, floor, lower, arrival, window, duration,
                     booked, start, end, protection, state)


def context(mobile=2, start=360, stop=1005, buffer=10):
    return ShiftContext(start, stop, mobile, buffer)


# 未受修订影响的杆保留原窗口，且不出现在受影响统计中。
def test_unaffected_poles_keep_windows():
    booked = make_item('A', booked=True, start=400, end=414)
    idle = make_item('B', lower=12.5)
    report = adjudicate((booked, idle), (), context())
    by = report.by_key()
    assert by['A'].action == RevisionAction.RETAIN and by['A'].start == 400
    assert by['B'].action == RevisionAction.RETAIN
    assert report.affected == 0 and report.retained == 2
    assert report.mobile_used == 0


# 已开工杆按原读数回查，新证据只进下批，窗口与资源不动。
def test_started_pole_backchecks_and_queues_evidence():
    started = make_item('S', booked=True, start=400, end=414, phase=WorkPhase.STARTED)
    report = adjudicate((started,), (Retest('S', 4.0, 130, '迟到复测'),), context())
    verdict = report.by_key()['S']
    assert verdict.action == RevisionAction.BACKCHECK
    assert verdict.start == 400 and verdict.end == 414
    assert report.mobile_used == 0
    assert report.queued and report.queued[0].key == 'S'
    assert report.affected == 0


# 未开工且无窗口、被压到线下：机动点可用且有可服务窗时补排。
def test_unstarted_below_floor_uses_mobile_slot():
    pole = make_item('P', lower=12.0)
    report = adjudicate((pole,), (Retest('P', 8.0, 130),), context(mobile=2))
    verdict = report.by_key()['P']
    assert verdict.action == RevisionAction.MOBILE_BOOK
    assert verdict.start is not None and verdict.end == verdict.start + pole.duration
    assert report.mobile_used == 1 and report.mobile_left == 1
    assert report.affected == 1 and report.manual == 0


# 复测后仍不低于复核线：保留原处置。
def test_revised_above_floor_is_retained():
    pole = make_item('P', lower=12.0)
    report = adjudicate((pole,), (Retest('P', 11.5, 130),), context())
    assert report.by_key()['P'].action == RevisionAction.RETAIN_REVISED
    assert report.mobile_used == 0


# 未开工但已发窗口的杆被压线下：窗口不挪动，证据进下批。
def test_booked_unstarted_window_is_not_moved():
    pole = make_item('P', booked=True, start=420, end=434, lower=12.0)
    report = adjudicate((pole,), (Retest('P', 5.0, 130),), context())
    verdict = report.by_key()['P']
    assert verdict.action == RevisionAction.RETAIN
    assert verdict.start == 420 and verdict.end == 434
    assert report.queued and report.queued[0].key == 'P'


# 机动点耗尽：替换同杆位最低保护点位，被替换杆顺延或转下批。
def test_replaces_lowest_protection_when_mobile_exhausted():
    high_risk = make_item('H', pool='ROAD-1', lower=12.0, arrival=400, window=300)
    low = make_item('L', pool='ROAD-1', booked=True, start=500, end=514,
                    lower=12.0, protection=1, window=300)
    guarded = make_item('G', pool='ROAD-1', booked=True, start=600, end=614,
                        lower=12.0, protection=5, window=300)
    report = adjudicate((high_risk, low, guarded), (Retest('H', 4.0, 130),), context(mobile=0))
    assert report.by_key()['H'].action == RevisionAction.REPLACE
    assert report.by_key()['H'].replaced_key == 'L'
    assert report.by_key()['L'].action == RevisionAction.DEMOTE
    assert report.by_key()['G'].action == RevisionAction.RETAIN
    # 替换后高风险杆占据被替换杆的原窗口。
    assert report.by_key()['H'].start == 500


# 顺延空间不足（封路余量不够）时被替换杆转下批，且不留悬空窗口。
def test_displaced_pole_without_slack_goes_next_batch():
    high_risk = make_item('H', pool='ROAD-1', lower=12.0, arrival=400, window=60)
    low = make_item('L', pool='ROAD-1', booked=True, start=400, end=414,
                    lower=12.0, protection=1, arrival=400, window=30)
    report = adjudicate((high_risk, low), (Retest('H', 4.0, 130),),
                        context(mobile=0, start=360, stop=1005, buffer=10))
    # L 的封路窗只到 430，作业 14 分钟且需 10 分钟余量，无法顺延。
    assert report.by_key()['H'].action == RevisionAction.REPLACE
    demoted = report.by_key()['L']
    assert demoted.action == RevisionAction.DEMOTE and demoted.start is None
    assert any(q.key == 'L' for q in report.queued)


# 机动点用尽且无低保护点位可替换：转人工并保留依据。
def test_manual_when_no_mobile_and_no_replace_target():
    pole = make_item('P', pool='ROAD-9', lower=12.0)
    report = adjudicate((pole,), (Retest('P', 4.0, 130),), context(mobile=0))
    verdict = report.by_key()['P']
    assert verdict.action == RevisionAction.MANUAL
    assert report.manual == 1 and verdict.basis


# 没有完整可服务窗（封路余量不足）时转人工。
def test_no_service_window_falls_to_manual():
    # arrival 很靠后，作业时长超出当班 stop 与封路死线。
    pole = make_item('P', lower=12.0, arrival=995, window=20, duration=14)
    report = adjudicate((pole,), (Retest('P', 4.0, 130),), context(mobile=2, stop=1005))
    assert report.by_key()['P'].action == RevisionAction.MANUAL


# 相同复测重算幂等，且与复测到达顺序无关。
def test_same_retests_recalculate_identically():
    poles = (make_item('A', lower=12.0), make_item('B', pool='ROAD-2', lower=13.0))
    retests = (Retest('A', 5.0, 130), Retest('B', 6.0, 131))
    first = adjudicate(poles, retests, context())
    second = adjudicate(tuple(reversed(poles)), tuple(reversed(retests)), context())
    assert first.as_dict() == second.as_dict()
    # 再算一次仍然一致。
    third = adjudicate(poles, retests, context())
    assert third.by_key()['A'] == first.by_key()['A']


# 同杆多条复测取证据日最新一条。
def test_latest_evidence_wins_for_same_pole():
    pole = make_item('P', lower=12.0)
    retests = (Retest('P', 5.0, 128), Retest('P', 9.0, 132))
    report = adjudicate((pole,), retests, context(mobile=1))
    verdict = report.by_key()['P']
    assert verdict.after_bound == 9.0  # 最新证据，仍线下但风险更低
    assert verdict.action == RevisionAction.MOBILE_BOOK


# 缺测无法重算下界时按压线处理，不猜测数值。
def test_missing_revised_lower_treated_as_breach():
    pole = make_item('P', lower=12.0)
    report = adjudicate((pole,), (Retest('P', None, 130),), context(mobile=1))
    assert report.by_key()['P'].action == RevisionAction.MOBILE_BOOK
    assert report.by_key()['P'].after_bound is None


# 资源守恒与已发窗口不被覆盖。
def test_mobile_accounting_and_no_overlap():
    booked = make_item('Z', booked=True, start=400, end=414, protection=99)
    a = make_item('A', lower=12.0)
    b = make_item('B', pool='ROAD-2', lower=13.0)
    report = adjudicate((booked, a, b),
                        (Retest('A', 4.0, 130), Retest('B', 3.0, 130)), context(mobile=1))
    assert report.mobile_used + report.mobile_left == 1
    # 一个用机动点补排，另一个无机动点且无替换对象 → 转人工。
    actions = {report.by_key()['A'].action, report.by_key()['B'].action}
    assert RevisionAction.MOBILE_BOOK in actions and RevisionAction.MANUAL in actions
    # 原已发窗口保持不变。
    assert report.by_key()['Z'].start == 400 and report.by_key()['Z'].end == 414


# 复测指向清单外杆位应报错，避免静默丢弃。
def test_unknown_retest_key_rejected():
    pole = make_item('A')
    try:
        adjudicate((pole,), (Retest('GHOST', 5.0, 130),), context())
    except ValueError as error:
        assert '不在当班清单' in str(error)
    else:  # pragma: no cover
        raise AssertionError('应当拒绝清单外复测')


# 清单内重复杆位应报错。
def test_duplicate_items_rejected():
    pole = make_item('A')
    try:
        adjudicate((pole, replace(pole, lower_bound=10.0)), (), context())
    except ValueError as error:
        assert '重复' in str(error)
    else:  # pragma: no cover
        raise AssertionError('应当拒绝重复杆位')


# 服务适配层：从 preview 处置单构造并重裁，复核线随片区变化。
def test_service_adapter_maps_decisions():
    decisions = [
        {'key': 'F1', 'region': '快速路', 'pool': 'ROAD-4', 'arrival': 400, 'window': 200,
         'status': 'wait', 'start': None, 'end': None, 'interval': [18.0, 22.0],
         'raw': {'spacing': 50.0}},
        {'key': 'N1', 'region': '住区支路', 'pool': 'ROAD-3', 'arrival': 420, 'window': 180,
         'status': 'booked', 'start': 420, 'end': 434, 'interval': [10.0, 13.0],
         'raw': {'spacing': 30.0}},
    ]
    ctx = ShiftContext(360, 1005, 1)
    report = revise_shift(decisions, [{'key': 'F1', 'revised_lower': 12.0, 'evidence_day': 130}], ctx)
    f1 = report.by_key()['F1']
    # 快速路复核线 17，修订后 12 在线下；spacing>=46 → 时长 21。
    assert f1.action == RevisionAction.MOBILE_BOOK and f1.end - f1.start == 21
    assert report.by_key()['N1'].action == RevisionAction.RETAIN


# 适配层对无 interval 的单据用 0 下界，且锁定点位保护最高不可替换。
def test_adapter_marks_locked_as_protected():
    decisions = [
        {'key': 'L1', 'region': '住区支路', 'pool': 'ROAD-3', 'arrival': 400, 'window': 200,
         'status': 'locked', 'start': None, 'end': None, 'interval': None, 'raw': {}},
    ]
    items = items_from_decisions(decisions)
    assert items[0].protection == 99 and items[0].lower_bound == 0.0


def _run_all():
    tests = [(name, obj) for name, obj in sorted(globals().items())
             if name.startswith('test_') and callable(obj)]
    for name, fn in tests:
        fn()
        print(f'PASS {name}')
    print(f'\n{len(tests)} tests passed')


if __name__ == '__main__':
    import sys
    sys.path.insert(0, 'src')
    _run_all()
