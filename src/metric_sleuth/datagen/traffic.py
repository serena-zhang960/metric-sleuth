"""抽样（纯计算）：把期望值变成整数——会话数 ~ Poisson(期望 × 噪声)，订单数 ~ Poisson(会话数 × 转化率)。

订单由流量推导，所以三因子在数据里真的成立：B 场景把会话数乘 0.6，订单和 GMV 会自然跟着降。
"""

from collections.abc import Iterator
from datetime import date
from typing import NamedTuple

import numpy as np

from metric_sleuth.datagen.factors import Expectation
from metric_sleuth.datagen.params import Params
from metric_sleuth.datagen.rows import TrafficRow


class TrafficSample(NamedTuple):
    sessions: np.ndarray   # (D, C, P, K) 整数会话数
    orders: np.ndarray     # (D, C, P, K) 整数订单数，不超过会话数


def sample_traffic(exp: Expectation, params: Params, rng: np.random.Generator) -> TrafficSample:
    sigma = params.traffic.daily_noise_sigma
    d, c = exp.sessions.shape[:2]
    # 按"天 × 渠道"的乘性噪声，均值为 1（对数正态的 mean 取 -σ²/2）
    noise = rng.lognormal(-sigma ** 2 / 2, sigma, size=(d, c, 1, 1))
    sessions = rng.poisson(exp.sessions * noise)
    orders = np.minimum(rng.poisson(sessions * exp.cvr), sessions)
    return TrafficSample(sessions, orders)


def traffic_rows(sample: TrafficSample, days: tuple[date, ...]) -> Iterator[TrafficRow]:
    """逐天产出日流量表的行。会话数为 0 的切片不写（查不到即为 0），能少写约三成的行。"""
    next_id = 1
    for d, day in enumerate(days):
        c_idx, p_idx, k_idx = np.nonzero(sample.sessions[d])
        values = sample.sessions[d][c_idx, p_idx, k_idx]
        for c, p, k, v in zip(c_idx.tolist(), p_idx.tolist(), k_idx.tolist(), values.tolist()):
            yield TrafficRow(id=next_id, stat_date=day, channel_id=c + 1, province_id=p + 1,
                             category_id=k + 1, sessions=v)
            next_id += 1
