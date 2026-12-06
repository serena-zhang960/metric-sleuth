"""因子计算（核心，纯计算）：用 numpy 广播算出每个切片的期望会话数、转化率、客单价乘数。

数组形状统一为 (天 D, 渠道 C, 省份 P, 品类 K)，下标约定：
  days[d]、CHANNELS[c]、PROVINCES[p]、CATEGORIES[k]；数据库 id = 下标 + 1。

期望订单数 = sessions × cvr，即三因子模型 GMV = 会话数 × 转化率 × 客单价 中的前两项。
异常注入就是"给数组的一块乘以系数"：场景筛出的天 × 渠道 × 省份 × 品类子块乘以 multiplier。
"""

from typing import NamedTuple

import numpy as np

from metric_sleuth.datagen.params import Params
from metric_sleuth.datagen.reference import CATEGORIES, CHANNELS, PROVINCES
from metric_sleuth.datagen.scenario import Scenario


class Expectation(NamedTuple):
    sessions: np.ndarray   # (D, C, P, K) 期望会话数
    cvr: np.ndarray        # (D, C, P, K) 期望转化率
    aov_mult: np.ndarray   # (D, C, P, K) 成交价乘数，只有 avg_order_value 场景会让它小于 1


class DayPromo(NamedTuple):
    """某一天生效的大促优惠（多个活动重叠时取力度最大的）。"""

    names: tuple[str, ...]
    direct_discount_rate: float
    full_reduction: tuple[int, int] | None


def _normalized(weights) -> np.ndarray:
    w = np.array(weights, dtype=float)
    return w / w.sum()


def _lookup(mapping, names, what: str) -> np.ndarray:
    missing = [n for n in names if n not in mapping]
    if missing:
        raise KeyError(f"参数 {what} 缺少这些键：{missing}")
    return np.array([mapping[n] for n in names], dtype=float)


def daily_promotions(params: Params) -> list[DayPromo]:
    result = []
    for day in params.days:
        active = [e for e in params.calendar if e.start <= day <= e.end]
        rate = max((e.direct_discount_rate for e in active), default=0.0)
        rules = [e.full_reduction for e in active if e.full_reduction]
        best = max(rules, key=lambda r: r[1] / r[0], default=None)
        result.append(DayPromo(tuple(e.name for e in active), rate, best))
    return result


def build_expectation(params: Params, scenarios: list[Scenario] = ()) -> Expectation:
    days = params.days
    tp = params.traffic
    channel_names = [c.name for c in CHANNELS]
    top_of_k = [c.top_category for c in CATEGORIES]

    # ---- 时间轴上的因子 ----
    t_years = np.array([(d - params.start).days / 365 for d in days])
    growth = (1 + _lookup(tp.channel_growth, channel_names, "channel_growth"))[None, :] ** t_years[:, None]  # (D, C)
    weekday = np.array([tp.weekday_mult[d.weekday()] for d in days])                                          # (D,)

    promo_sessions = np.ones((len(days), len(CATEGORIES)))   # (D, K)
    promo_cvr = np.ones(len(days))                           # (D,)
    for e in params.calendar:
        d_mask = np.array([e.start <= d <= e.end for d in days])
        if not d_mask.any():
            continue
        k_mult = np.array([e.sessions_mult * e.top_category_sessions_mult.get(top, 1.0) for top in top_of_k])
        promo_sessions[d_mask] *= k_mult
        promo_cvr[d_mask] *= e.cvr_mult

    # ---- 维度权重（来自 reference.py）----
    w_c = _normalized([c.weight for c in CHANNELS])
    w_p = _normalized([p.weight for p in PROVINCES])
    w_k = _normalized([c.weight for c in CATEGORIES])

    sessions = (growth[:, :, None, None] * weekday[:, None, None, None] * promo_sessions[:, None, None, :]
                * w_c[None, :, None, None] * w_p[None, None, :, None] * w_k[None, None, None, :])

    cvr_c = _lookup(tp.channel_cvr, channel_names, "channel_cvr")
    cvr_k = _lookup(tp.top_category_cvr_mult, top_of_k, "top_category_cvr_mult")
    cvr = np.broadcast_to(cvr_c[None, :, None, None] * cvr_k[None, None, None, :] * promo_cvr[:, None, None, None],
                          sessions.shape).copy()

    # ---- 校准：让不含异常时的期望订单总数 = target_orders ----
    sessions *= tp.target_orders / float((sessions * cvr).sum())

    aov_mult = np.ones(sessions.shape)
    for s in scenarios:
        block = np.ix_(*[np.flatnonzero(m) for m in (s.day_mask(days), *s.filter.masks())])
        target = {"sessions": sessions, "conversion_rate": cvr, "avg_order_value": aov_mult}[s.factor]
        target[block] *= s.multiplier
    return Expectation(sessions, cvr, aov_mult)
