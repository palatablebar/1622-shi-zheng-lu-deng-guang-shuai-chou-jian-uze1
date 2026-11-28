from bisect import bisect_left
from dataclasses import dataclass
from statistics import mean
import numpy as np

from .contracts import LearningRow, Probe


@dataclass(frozen=True)
class IsotonicInterval:
    last_hour: float
    weighted_sum: float
    weight: float

    def observed(self) -> float:
        return self.weighted_sum/self.weight


def monotonic_table(values: list[tuple[float,float,float]]) -> tuple[IsotonicInterval, ...]:
    groups: dict[float, list[float]] = {}
    for hour, efficiency, weight in values:
        aggregate = groups.setdefault(hour, [0.,0.])
        aggregate[0] += efficiency*weight
        aggregate[1] += weight
    ordered = []
    for hour, (total, weight) in sorted(groups.items()):
        ordered.append(IsotonicInterval(hour,total,weight))
        while len(ordered) >= 2 and ordered[-2].observed() < ordered[-1].observed():
            right = ordered.pop()
            left = ordered.pop()
            ordered.append(IsotonicInterval(right.last_hour,left.weighted_sum+right.weighted_sum,left.weight+right.weight))
    return tuple(ordered)


@dataclass(frozen=True)
class LampDegradation:
    curve: tuple[IsotonicInterval, ...]
    region_adjustment: dict[str,float]
    voltage_slope: float

    def predict(self, probe: Probe) -> float:
        wear, voltage, shading, effective_new, cleaning = probe.standard
        age, actual_voltage, spacing, initial, canopy, days = probe.raw
        location = bisect_left(tuple(block.last_hour for block in self.curve),age)
        block = self.curve[min(location,len(self.curve)-1)]
        surface = initial * max(.22,1-.007*canopy)
        correction = self.voltage_slope*(actual_voltage-220)
        cleaning_loss = min(initial*.2,.0065*days)
        return max(1.,surface*block.observed()+correction-cleaning_loss+self.region_adjustment.get(probe.region,0))

    def describe(self) -> dict:
        return {'degradation_curve': [(item.last_hour,item.observed(),item.weight) for item in self.curve],
                'voltage_response_lux_per_v': self.voltage_slope,'road_calibration_lux': self.region_adjustment}


def fit_estimator(rows: tuple[LearningRow, ...]) -> LampDegradation:
    points = []
    voltage = .062
    for row in rows:
        age,power,spacing,initial,canopy,days = row.probe.raw
        surface = initial*max(.22,1-.007*canopy)
        corrected = (row.outcome-voltage*(power-220)+days*.0065)/surface
        points.append((round(age,1),max(.12,min(1.36,corrected)),min(1.4,surface/18)))
    curve = monotonic_table(points)
    base = LampDegradation(curve,{},voltage)
    sectors: dict[str,list[float]] = {}
    for item in rows:
        sectors.setdefault(item.probe.region,[]).append(item.outcome-base.predict(item.probe))
    adjustments = {key:float(np.clip(mean(values)*len(values)/(len(values)+8),-2.5,2.5)) for key,values in sectors.items()}
    return LampDegradation(curve,adjustments,voltage)
