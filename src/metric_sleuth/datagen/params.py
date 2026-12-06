"""基线参数：按阶段分组（商品 / 流量 / 订单）的不可变 dataclass。

所有"描述世界长什么样"的数字都集中在这里；每次运行会变的只有随机种子和异常场景（YAML）。
按渠道、按一级品类取值的参数用只读映射（MappingProxyType），键名必须和 reference.py 里的名称一致。
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from types import MappingProxyType
from typing import Mapping


def _ro(d: dict) -> Mapping:
    """把 dict 包成只读映射，防止运行中被改掉。"""
    return MappingProxyType(dict(d))


TOP_CATEGORIES = ("手机数码", "家用电器", "服饰鞋包", "美妆个护", "食品生鲜")


@dataclass(frozen=True)
class ProductParams:
    per_category: int = 50                 # 每个二级品类的商品数
    popularity_exponent: float = 1.0       # 长尾热度：排名第 k 的商品权重 = 1 / k^s
    price_coverage: float = 0.90           # 价格区间覆盖约 90% 的商品，用来反推对数正态参数
    listed_from: date = date(2023, 1, 1)   # 最早上架日期；所有商品都在数据开始日期之前上架
    # 虚构品牌，按一级品类区分；商品名 = 品牌 + 二级品类 + 系列型号
    brands: Mapping[str, tuple[str, ...]] = field(default_factory=lambda: _ro({
        "手机数码": ("星耀", "极光", "云帆", "墨石", "青禾"),
        "家用电器": ("暖岛", "清风", "北极星", "恒源"),
        "服饰鞋包": ("素野", "白桦", "轻屿", "拾光", "南山"),
        "美妆个护": ("柔光", "若水", "初雪", "花间"),
        "食品生鲜": ("田园记", "山里香", "鲜到家", "小满", "谷雨"),
    }))


@dataclass(frozen=True)
class TrafficParams:
    target_orders: int = 500_000           # 校准目标：不含异常时，全部切片的期望订单数之和
    # 各渠道的年增长率（会话数），抖音增长快、PC 萎缩
    channel_growth: Mapping[str, float] = field(default_factory=lambda: _ro({
        "APP": 0.10, "小程序": 0.15, "抖音": 0.45, "PC": -0.15,
    }))
    # 周一 ~ 周日的会话数系数
    weekday_mult: tuple[float, ...] = (0.95, 0.95, 0.97, 0.98, 1.03, 1.10, 1.06)
    # 各渠道的基础转化率（订单数 / 会话数）
    channel_cvr: Mapping[str, float] = field(default_factory=lambda: _ro({
        "APP": 0.045, "小程序": 0.035, "抖音": 0.020, "PC": 0.030,
    }))
    # 各一级品类的转化率系数：高价品类转化低，快消品转化高
    top_category_cvr_mult: Mapping[str, float] = field(default_factory=lambda: _ro({
        "手机数码": 0.50, "家用电器": 0.45, "服饰鞋包": 1.00, "美妆个护": 1.10, "食品生鲜": 1.50,
    }))
    daily_noise_sigma: float = 0.06        # 按"天 × 渠道"的乘性噪声（对数正态，均值为 1）


@dataclass(frozen=True)
class OrderParams:
    # ---- 用户（决策 5C：新老客混合，新客在首单时创建）----
    users_registered_from: date = date(2022, 1, 1)  # 数据开始前就存在的老用户，最早注册日期
    initial_users: int = 12_000            # 数据开始前已注册、会下单的老用户
    never_buy_users: int = 6_000           # 注册后从未下单的用户（注册时间分布在整个时间范围）
    new_customer_ratio: float = 0.08       # 每个订单是新客首单的概率
    province_mismatch_ratio: float = 0.05  # 老客订单寄往其他省份（送礼、出差）的概率
    repeat_boost: float = 0.3              # 每下一单，该用户被再次抽中的权重 +1 的概率（富者愈富，形成复购长尾）
    register_lead_seconds: tuple[int, int] = (600, 3 * 86400)  # 新客注册时间在首单前 10 分钟 ~ 3 天
    # ---- 购物篮（决策 1A：单品类订单）----
    cross_category_prob: float = 0.0      # 预留：搭配同一级品类下其他二级品类的概率，迭代 5 加难度时调大
    extra_items_lambda: Mapping[str, float] = field(default_factory=lambda: _ro({  # 额外商品数 ~ Poisson
        "手机数码": 0.15, "家用电器": 0.05, "服饰鞋包": 0.40, "美妆个护": 0.50, "食品生鲜": 0.80,
    }))
    extra_quantity_lambda: Mapping[str, float] = field(default_factory=lambda: _ro({  # 每行额外件数 ~ Poisson
        "手机数码": 0.05, "家用电器": 0.02, "服饰鞋包": 0.15, "美妆个护": 0.25, "食品生鲜": 0.70,
    }))
    # ---- 状态与时间 ----
    status_probs: Mapping[str, float] = field(default_factory=lambda: _ro({
        "paid": 0.90, "cancelled": 0.06, "refunded": 0.04,
    }))
    pending_tail_days: int = 1             # 数据最后 N 天的订单才可能是"待支付"
    pending_prob: float = 0.25
    pay_delay_seconds: tuple[int, int] = (5, 900)
    # 0 ~ 23 点的下单时间权重：晚上 8 ~ 10 点最高
    hour_weights: tuple[float, ...] = (
        0.6, 0.3, 0.15, 0.1, 0.08, 0.1, 0.25, 0.5, 0.8, 1.0, 1.1, 1.1,
        1.2, 1.1, 1.0, 1.0, 1.0, 1.05, 1.1, 1.3, 1.6, 1.8, 1.6, 1.1,
    )
    # ---- 优惠（大促期间的直降、满减在 PromoEvent 里）----
    daily_direct_discount_prob: float = 0.10   # 平日单品直降的概率
    daily_direct_discount_rate: float = 0.05
    promo_direct_discount_prob: float = 0.60   # 大促期间单品直降的概率
    coupon_prob: float = 0.15                  # 平日使用优惠券的概率
    coupon_rate_range: tuple[float, float] = (0.03, 0.08)
    coupon_min_goods: int = 50                 # 商品金额满 50 元才能用券


@dataclass(frozen=True)
class PromoEvent:
    """一个大促或节假日。多个活动重叠时，会话数和转化率系数相乘，优惠取最大的。"""

    name: str
    start: date
    end: date                              # 含当天
    sessions_mult: float = 1.0
    cvr_mult: float = 1.0
    top_category_sessions_mult: Mapping[str, float] = field(default_factory=lambda: _ro({}))
    direct_discount_rate: float = 0.0      # 单品直降比例
    full_reduction: tuple[int, int] | None = None  # 满减：每满 X 元减 Y 元


# 春节日期每年不同，只能写死（数据覆盖 2024-12 ~ 2026-11）
CHINESE_NEW_YEAR = {2025: date(2025, 1, 29), 2026: date(2026, 2, 17)}


def default_calendar() -> tuple[PromoEvent, ...]:
    """决策 4B：双 11 + 618 + 春节（另加年货节、双 12）。"""
    events: list[PromoEvent] = []
    for year in (2024, 2025):
        events.append(PromoEvent(f"{year}双12", date(year, 12, 12), date(year, 12, 12),
                                 sessions_mult=1.5, cvr_mult=1.2,
                                 direct_discount_rate=0.05, full_reduction=(300, 20)))
    for year, cny in CHINESE_NEW_YEAR.items():
        events.append(PromoEvent(f"{year}年货节", cny - timedelta(days=20), cny - timedelta(days=7),
                                 sessions_mult=1.1,
                                 top_category_sessions_mult=_ro({"食品生鲜": 1.6}),
                                 full_reduction=(200, 20)))
        # 春节前后物流停运、用户返乡，整体回落
        events.append(PromoEvent(f"{year}春节", cny - timedelta(days=6), cny + timedelta(days=7),
                                 sessions_mult=0.65, cvr_mult=0.9))
    for year in (2025, 2026):
        events += [
            PromoEvent(f"{year}618预热", date(year, 6, 1), date(year, 6, 17),
                       sessions_mult=1.25, cvr_mult=1.05,
                       direct_discount_rate=0.08, full_reduction=(300, 30)),
            PromoEvent(f"{year}618当天", date(year, 6, 18), date(year, 6, 18),
                       sessions_mult=2.2, cvr_mult=1.4,
                       direct_discount_rate=0.12, full_reduction=(300, 40)),
            PromoEvent(f"{year}双11预热", date(year, 10, 31), date(year, 11, 10),
                       sessions_mult=1.35, cvr_mult=1.1,
                       top_category_sessions_mult=_ro({"手机数码": 1.15, "家用电器": 1.15}),
                       direct_discount_rate=0.10, full_reduction=(300, 40)),
            PromoEvent(f"{year}双11当天", date(year, 11, 11), date(year, 11, 11),
                       sessions_mult=3.0, cvr_mult=1.6,
                       top_category_sessions_mult=_ro({"手机数码": 1.2, "家用电器": 1.2}),
                       direct_discount_rate=0.15, full_reduction=(300, 50)),
            PromoEvent(f"{year}双11返场", date(year, 11, 12), date(year, 11, 13),
                       sessions_mult=1.3, direct_discount_rate=0.08, full_reduction=(300, 30)),
        ]
    return tuple(events)


@dataclass(frozen=True)
class Params:
    start: date = date(2024, 12, 1)        # 数据开始日期（含）
    end: date = date(2026, 11, 30)         # 数据结束日期（含）
    product: ProductParams = field(default_factory=ProductParams)
    traffic: TrafficParams = field(default_factory=TrafficParams)
    order: OrderParams = field(default_factory=OrderParams)
    calendar: tuple[PromoEvent, ...] = field(default_factory=default_calendar)

    @property
    def days(self) -> tuple[date, ...]:
        """数据覆盖的每一天。数组第 0 维的下标 d 对应 days[d]。"""
        n = (self.end - self.start).days + 1
        return tuple(self.start + timedelta(days=i) for i in range(n))
