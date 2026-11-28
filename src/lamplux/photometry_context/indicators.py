from math import log1p, sqrt


def derive(values: tuple[float, ...]) -> tuple[float, ...]:
    """从灯杆抽检单原始读数生成五个模型轴。"""
    hours, voltage, spacing, initial, canopy, days = values
    supply = (voltage - 220) / 15
    shade = canopy / 100.0 * sqrt(spacing / 28.0)
    soiling = log1p(days / 25)
    maintenance = initial * (1 - min(0.75, shade))
    return hours, supply, shade, maintenance, soiling
