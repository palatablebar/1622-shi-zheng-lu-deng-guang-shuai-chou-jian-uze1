from ..photometry_context.contracts import Prepared
from .contracts import Disposition, Draft


def interpret(resolved: Prepared, value: float, uncertainty: float) -> Draft:
    probe = resolved.record

    def block(reason: str) -> Draft:
        return Draft(resolved,Disposition.MANUAL,0,0,1,0,0,reason,'')

    def normal(reason: str) -> Draft:
        return Draft(resolved,Disposition.NORMAL,0,0,1,0,0,reason,'')

    def proposal(qty: int, priority: float, minutes: int, reason: str, resource: str,
                 *, minimum: int | None = None, unit: int = 1) -> Draft:
        return Draft(resolved,Disposition.BOOKED,qty,qty if minimum is None else minimum,
                     unit,priority,minutes,reason,resource)

    hours, voltage, spacing, initial, canopy, days = resolved.raw
    if voltage < 197 and probe.window < 44:
        return block('电源暂态偏低，需先排除供电异常')
    road_minimum = 17 if '快速' in probe.region else 11
    pessimistic = value - uncertainty * .39
    if pessimistic > road_minimum and canopy < 48:
        return normal('保守估计仍高于该路段维护复核值')
    minutes = 21 if spacing >= 46 else 14
    deficit = max(0.0, road_minimum-pessimistic)
    urgent = 1.1 * hours + 4.5 * deficit + 0.2 * canopy
    return proposal(1, urgent, minutes, '优先覆盖路段等级所需的最低照度，避免相邻采样重叠', '巡测里程')
