"""订单、明细、用户（纯计算）：按"每个切片每天的订单数"逐天生成，逐天产出，内存里只保留一天的数据。

决策 5C：新老客混合。每个订单先决定是新客还是老客——新客在下单时当场创建（注册时间在首单前不久，
注册渠道 = 首单渠道）；老客从"省份抽样池"里抽取。池里一个用户每多下一单，就有一定概率再多出现一次，
出现次数越多越容易被抽中，于是自然形成"少数用户贡献大量复购"的长尾。
决策 1A：一个订单内的商品都来自同一个二级品类（cross_category_prob > 0 时才会搭配同一级品类的其他品类）。
"""

from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import NamedTuple

import numpy as np
from faker import Faker

from metric_sleuth.datagen.factors import DayPromo, Expectation
from metric_sleuth.datagen.params import Params
from metric_sleuth.datagen.pricing import CENT, ZERO, discounted_price, full_reduction_amount, price_order
from metric_sleuth.datagen.products import CategoryCatalog
from metric_sleuth.datagen.reference import CATEGORIES, CHANNELS, PROVINCES
from metric_sleuth.datagen.rows import OrderItemRow, OrderRow, OrderStatus, UserRow
from metric_sleuth.datagen.traffic import TrafficSample


class DayBatch(NamedTuple):
    day: date
    users: list[UserRow]          # 当天注册的用户（新客 + 当天注册但从未下单的用户）
    orders: list[OrderRow]
    items: list[OrderItemRow]


def _normalized(weights) -> np.ndarray:
    w = np.array(weights, dtype=float)
    return w / w.sum()


class OrderGenerator:
    def __init__(self, params: Params, exp: Expectation, sample: TrafficSample,
                 catalogs: dict[int, CategoryCatalog], promos: list[DayPromo], rng: np.random.Generator):
        self.p = params
        self.op = params.order
        self.exp = exp
        self.sample = sample
        self.catalogs = catalogs
        self.promos = promos
        self.rng = rng
        self.days_ = params.days

        self._fake = Faker("zh_CN")
        self._fake.seed_instance(int(rng.integers(2 ** 31)))
        self._w_province = _normalized([p.weight for p in PROVINCES])
        self._w_channel = _normalized([c.weight for c in CHANNELS])
        self._hour_p = _normalized(self.op.hour_weights)
        tops = [c.top_category for c in CATEGORIES]
        self._lam_items = np.array([self.op.extra_items_lambda[t] for t in tops])
        self._lam_qty = [self.op.extra_quantity_lambda[t] for t in tops]
        self._siblings = [[j for j, t in enumerate(tops) if t == tops[k] and j != k] for k in range(len(tops))]
        self._probs = {k: np.diff(cat.cdf, prepend=0.0) for k, cat in catalogs.items()}
        status = list(self.op.status_probs.items())
        self._status_names: list[OrderStatus] = [s for s, _ in status]
        self._status_cdf = np.cumsum(_normalized([w for _, w in status]))

        self._pools: list[list[int]] = [[] for _ in PROVINCES]   # 每个省份的老客抽样池
        self._next_user = 1
        self._next_order = 1
        self._next_item = 1
        self._never_buy_by_day = self._schedule_never_buy()

    # ---------- 用户 ----------

    def _random_moment(self, start: datetime, end: datetime, n: int) -> list[datetime]:
        span = int((end - start).total_seconds())
        offsets = np.sort(self.rng.integers(0, span, size=n))
        return [start + timedelta(seconds=int(s)) for s in offsets]

    def _schedule_never_buy(self) -> dict[int, list[datetime]]:
        """从未下单的用户：注册时间均匀分布在整个时间范围，按"第几天"分组（数据开始前的记为 -1）。"""
        start = datetime.combine(self.op.users_registered_from, time())
        end = datetime.combine(self.p.end + timedelta(days=1), time())
        by_day: dict[int, list[datetime]] = {}
        for t in self._random_moment(start, end, self.op.never_buy_users):
            d = (t.date() - self.p.start).days
            by_day.setdefault(max(d, -1), []).append(t)
        return by_day

    def _new_user(self, registered_at: datetime, channel_idx: int, province_idx: int) -> UserRow:
        row = UserRow(id=self._next_user, user_name=self._fake.name(), registered_at=registered_at,
                      register_channel_id=channel_idx + 1, current_province_id=province_idx + 1)
        self._next_user += 1
        return row

    def _random_user(self, registered_at: datetime) -> UserRow:
        c = int(self.rng.choice(len(CHANNELS), p=self._w_channel))
        p = int(self.rng.choice(len(PROVINCES), p=self._w_province))
        return self._new_user(registered_at, c, p)

    def initial_users(self) -> list[UserRow]:
        """数据开始之前注册的用户：会下单的老客（进入抽样池）+ 从未下单的用户，按注册时间排序后编号。"""
        start = datetime.combine(self.op.users_registered_from, time())
        end = datetime.combine(self.p.start, time())
        buyers = [(t, True) for t in self._random_moment(start, end, self.op.initial_users)]
        idle = [(t, False) for t in self._never_buy_by_day.get(-1, [])]
        rows = []
        for t, is_buyer in sorted(buyers + idle):
            row = self._random_user(t)
            if is_buyer:
                self._pools[row.current_province_id - 1].append(row.id)
            rows.append(row)
        return rows

    def _other_province(self, p: int) -> int:
        while True:
            q = int(self.rng.choice(len(PROVINCES), p=self._w_province))
            if q != p:
                return q

    # ---------- 订单 ----------

    def days(self) -> Iterator[DayBatch]:
        for d, day in enumerate(self.days_):
            yield self._one_day(d, day)

    def _one_day(self, d: int, day: date) -> DayBatch:
        rng, op = self.rng, self.op
        users = [self._random_user(t) for t in self._never_buy_by_day.get(d, [])]
        counts = self.sample.orders[d]
        c_idx, p_idx, k_idx = np.nonzero(counts)
        n = counts[c_idx, p_idx, k_idx]
        total = int(n.sum())
        if total == 0:
            return DayBatch(day, users, [], [])

        # 把"切片 × 订单数"展开成一个个订单，并按下单时间排序（订单 id 随时间递增）
        cs, ps, ks = np.repeat(c_idx, n), np.repeat(p_idx, n), np.repeat(k_idx, n)
        secs = rng.choice(24, size=total, p=self._hour_p) * 3600 + rng.integers(0, 3600, size=total)
        order = np.argsort(secs, kind="stable")
        cs, ps, ks, secs = cs[order].tolist(), ps[order].tolist(), ks[order].tolist(), secs[order].tolist()

        # 一次性抽好本日所有订单需要的随机数（比逐个调用快得多）
        u_new, u_mis, u_pick, u_boost, u_first = (rng.random(total) for _ in range(5))
        u_coupon, u_cross = rng.random(total), rng.random(total)
        coupon_rate = rng.uniform(*op.coupon_rate_range, size=total)
        extra_items = rng.poisson(self._lam_items[ks]).tolist()
        pay_delay = rng.integers(op.pay_delay_seconds[0], op.pay_delay_seconds[1] + 1, size=total).tolist()
        lead = rng.integers(op.register_lead_seconds[0], op.register_lead_seconds[1] + 1, size=total).tolist()
        statuses = [self._status_names[i] for i in np.searchsorted(self._status_cdf, rng.random(total))]
        if d >= len(self.days_) - op.pending_tail_days:
            pending = rng.random(total) < op.pending_prob
            statuses = ["pending" if pend else s for s, pend in zip(statuses, pending)]

        day_start = datetime.combine(day, time())
        promo = self.promos[d]
        orders: list[OrderRow] = []
        items: list[OrderItemRow] = []
        new_today: list[UserRow] = []
        for i in range(total):
            c, p, k = cs[i], ps[i], ks[i]
            ordered_at = day_start + timedelta(seconds=secs[i])

            # ---- 用户：新客当场创建，老客从抽样池里抽 ----
            user_id = None
            if u_new[i] >= op.new_customer_ratio:
                q = p if u_mis[i] >= op.province_mismatch_ratio else self._other_province(p)
                pool = self._pools[q]
                if pool:
                    user_id = pool[int(u_pick[i] * len(pool))]
                    if u_boost[i] < op.repeat_boost:
                        pool.append(user_id)
            if user_id is None:
                user = self._new_user(ordered_at - timedelta(seconds=lead[i]), c, p)
                new_today.append(user)
                user_id = user.id

            # ---- 购物篮：同一品类按热度抽 1 + Poisson 个不同商品 ----
            cat = self.catalogs[k]
            m = min(1 + extra_items[i], len(cat.product_ids))
            if m == 1:
                picks = [(k, int(np.searchsorted(cat.cdf, u_first[i])))]
            else:
                picks = [(k, int(j)) for j in rng.choice(len(cat.product_ids), size=m, replace=False, p=self._probs[k])]
            if op.cross_category_prob > 0 and u_cross[i] < op.cross_category_prob and self._siblings[k]:
                k2 = self._siblings[k][int(rng.integers(len(self._siblings[k])))]
                picks.append((k2, int(np.searchsorted(self.catalogs[k2].cdf, rng.random()))))

            # ---- 价格：大促直降 / 平日直降，再乘场景的客单价乘数 ----
            aov = float(self.exp.aov_mult[d, c, p, k])
            lines = []
            for kk, j in picks:
                list_price = self.catalogs[kk].list_prices[j]
                qty = 1 + int(rng.poisson(self._lam_qty[kk]))
                keep = 1.0
                if promo.direct_discount_rate > 0:
                    if rng.random() < op.promo_direct_discount_prob:
                        keep = 1 - promo.direct_discount_rate
                elif rng.random() < op.daily_direct_discount_prob:
                    keep = 1 - op.daily_direct_discount_rate
                keep *= aov
                unit = list_price if keep == 1.0 else discounted_price(list_price, keep)
                lines.append((qty * unit, int(self.catalogs[kk].product_ids[j]), qty, list_price, unit))
            lines.sort(key=lambda x: x[0])   # 金额最大的行放最后，分摊尾差计入它

            # ---- 整单优惠：大促满减，平日按概率用券（整数元）----
            goods = sum((x[0] for x in lines), ZERO)
            if promo.full_reduction:
                discount = full_reduction_amount(goods, *promo.full_reduction)
            elif u_coupon[i] < op.coupon_prob and goods >= op.coupon_min_goods:
                discount = min(Decimal(int(float(goods) * coupon_rate[i])), goods - CENT).quantize(CENT)
            else:
                discount = ZERO
            priced = price_order([(q, lp, up) for _, _, q, lp, up in lines], discount)

            status = statuses[i]
            paid_at = ordered_at + timedelta(seconds=pay_delay[i]) if status in ("paid", "refunded") else None
            order_id = self._next_order
            self._next_order += 1
            orders.append(OrderRow(
                id=order_id, user_id=user_id, channel_id=c + 1, ship_province_id=p + 1, status=status,
                ordered_at=ordered_at, paid_at=paid_at, goods_amount=priced.goods_amount,
                discount_amount=priced.discount_amount, paid_amount=priced.paid_amount,
            ))
            for (_, product_id, *_), line in zip(lines, priced.lines):
                items.append(OrderItemRow(
                    id=self._next_item, order_id=order_id, product_id=product_id, quantity=line.quantity,
                    list_price=line.list_price, unit_price=line.unit_price,
                    allocated_discount=line.allocated_discount, paid_amount=line.paid_amount,
                ))
                self._next_item += 1

        # 当天的新客从第二天起才进入抽样池，保证"老客被抽中时一定已经注册"
        for user in new_today:
            self._pools[user.current_province_id - 1].append(user.id)
        return DayBatch(day, users + new_today, orders, items)
