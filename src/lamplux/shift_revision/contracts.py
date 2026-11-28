"""当班清单遭遇迟到复测后的领域契约。

本模块只描述数据结构，裁决逻辑见 :mod:`lamplux.shift_revision.engine`。
所有对象均为不可值，便于在 API、CLI 与归档之间传递和复算。
"""
from dataclasses import dataclass, field
from enum import StrEnum


class WorkPhase(StrEnum):
    """杆位在当班清单上的作业阶段。"""

    PENDING = 'pending'      # 未开工
    STARTED = 'started'      # 已开工


class RevisionAction(StrEnum):
    """逐条裁决动作。"""

    RETAIN = 'retain'                # 保留原窗口/原处置，未受修订影响
    RETAIN_REVISED = 'retain_revised'  # 受复测影响但重算后仍在线上，保留原处置
    BACKCHECK = 'backcheck'          # 已开工，按原读数回查，新证据进下批
    MOBILE_BOOK = 'mobile_book'      # 用机动点位补排进当班
    REPLACE = 'replace'              # 替换一个低保护点位进当班
    DEMOTE = 'demote'                # 被替换的低保护点位，顺延/下批
    MANUAL = 'manual'                # 无法补排，转人工
    NEXT_BATCH = 'next_batch'        # 新证据只进下批


@dataclass(frozen=True, slots=True)
class ShiftItem:
    """当班清单上的一根杆。

    ``lower_bound`` 是当前预测照度下界（lx）；``floor`` 是该路段复核线。
    未开工杆的下界一旦被复测压到复核线以下，即触发补排裁决。
    """

    key: str
    region: str
    pool: str
    phase: WorkPhase
    floor: float
    lower_bound: float
    arrival: int
    window: int
    duration: int
    booked: bool
    start: int | None
    end: int | None
    protection: int = 0
    state: str = ''

    def __post_init__(self) -> None:
        if not self.key or not self.region or not self.pool:
            raise ValueError('清单杆位缺少标识')
        if not 0 <= self.arrival < self.arrival + self.window <= 1440:
            raise ValueError('封路窗口不合法')
        if self.duration <= 0:
            raise ValueError('作业时长须为正')
        if self.floor < 0 or self.lower_bound < 0:
            raise ValueError('照度下界与复核线不能为负')
        if self.booked and (self.start is None or self.end is None):
            raise ValueError('已发窗口缺少起止时间')
        if self.booked and not (self.arrival <= self.start < self.end <= self.arrival + self.window):
            raise ValueError('已发窗口超出封路区间')

    @property
    def lane(self) -> tuple[str, str]:
        return self.region, self.pool

    @property
    def deadline(self) -> int:
        return self.arrival + self.window

    def below_floor(self, bound: float | None = None) -> bool:
        value = self.lower_bound if bound is None else bound
        return value < self.floor


@dataclass(frozen=True, slots=True)
class Retest:
    """一条迟到复测记录。

    ``revised_lower`` 是用本次复测重算后的预测照度下界；缺测（无法重算）时为 ``None``。
    ``evidence_day`` 用于排序与幂等，不参与资源裁决。
    """

    key: str
    revised_lower: float | None
    evidence_day: int
    note: str = ''

    def __post_init__(self) -> None:
        if not self.key:
            raise ValueError('复测记录缺少杆位标识')
        if self.evidence_day < 0:
            raise ValueError('证据日不能为负')
        if self.revised_lower is not None and self.revised_lower < 0:
            raise ValueError('复测下界不能为负')


@dataclass(frozen=True, slots=True)
class ShiftContext:
    """裁决所需的当班资源与场景参数。"""

    start: int
    stop: int
    mobile_units: int
    gap_buffer: int = 10

    def __post_init__(self) -> None:
        if not 0 <= self.start < self.stop <= 1440:
            raise ValueError('当班服务窗起止不合法')
        if self.mobile_units < 0:
            raise ValueError('机动点位数不能为负')
        if self.gap_buffer < 0:
            raise ValueError('封路余量不能为负')


@dataclass(frozen=True, slots=True)
class Verdict:
    """单根杆的裁决结果。"""

    key: str
    action: RevisionAction
    before_bound: float
    after_bound: float | None
    start: int | None
    end: int | None
    replaced_key: str | None
    basis: str

    def as_dict(self) -> dict:
        return {'key': self.key, 'action': self.action.value,
                'before_lower': round(self.before_bound, 5),
                'after_lower': None if self.after_bound is None else round(self.after_bound, 5),
                'start': self.start, 'end': self.end,
                'replaced_key': self.replaced_key, 'basis': self.basis}


@dataclass(frozen=True, slots=True)
class QueuedEvidence:
    """只进下批、不影响本班已发窗口的证据。"""

    key: str
    evidence_day: int
    reason: str

    def as_dict(self) -> dict:
        return {'key': self.key, 'evidence_day': self.evidence_day, 'reason': self.reason}


@dataclass(frozen=True, slots=True)
class RevisionReport:
    """一次迟到复测重裁的完整结果。"""

    verdicts: tuple[Verdict, ...]
    queued: tuple[QueuedEvidence, ...]
    mobile_used: int
    mobile_left: int
    affected: int
    retained: int
    manual: int
    basis_summary: str
    ledger: dict = field(default_factory=dict)

    def by_key(self) -> dict[str, Verdict]:
        return {row.key: row for row in self.verdicts}

    def as_dict(self) -> dict:
        return {'verdicts': [row.as_dict() for row in self.verdicts],
                'queued_evidence': [row.as_dict() for row in self.queued],
                'mobile_used': self.mobile_used, 'mobile_left': self.mobile_left,
                'affected': self.affected, 'retained': self.retained, 'manual': self.manual,
                'basis_summary': self.basis_summary, 'ledger': self.ledger}
