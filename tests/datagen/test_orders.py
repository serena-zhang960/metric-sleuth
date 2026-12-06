"""小规模端到端生成（不连数据库）：检查订单、明细、用户之间的不变量，以及相同种子可复现。"""

from dataclasses import replace

import numpy as np
import pytest

from metric_sleuth.datagen.factors import build_expectation, daily_promotions
from metric_sleuth.datagen.orders import OrderGenerator
from metric_sleuth.datagen.params import Params
from metric_sleuth.datagen.products import generate_products
from metric_sleuth.datagen.traffic import sample_traffic


def generate(seed: int, target_orders: int = 3000):
    params = Params()
    params = replace(params, traffic=replace(params.traffic, target_orders=target_orders))
    rng_p, rng_t, rng_o = np.random.default_rng(seed).spawn(3)
    products, catalogs = generate_products(params, rng_p)
    exp = build_expectation(params)
    sample = sample_traffic(exp, params, rng_t)
    gen = OrderGenerator(params, exp, sample, catalogs, daily_promotions(params), rng_o)
    users = gen.initial_users()
    orders, items = [], []
    for batch in gen.days():
        users += batch.users
        orders += batch.orders
        items += batch.items
    return params, products, sample, users, orders, items


@pytest.fixture(scope="module")
def data():
    return generate(seed=7)


def test_counts_match_sample(data):
    _, _, sample, _, orders, _ = data
    assert len(orders) == int(sample.orders.sum())


def test_ids_unique_and_increasing(data):
    _, _, _, users, orders, items = data
    for rows in (users, orders, items):
        ids = [r.id for r in rows]
        assert ids == list(range(1, len(ids) + 1))
    assert all(a.ordered_at <= b.ordered_at for a, b in zip(orders, orders[1:]))


def test_amounts(data):
    _, _, _, _, orders, items = data
    by_order = {}
    for it in items:
        by_order.setdefault(it.order_id, []).append(it)
        assert it.paid_amount == it.quantity * it.unit_price - it.allocated_discount
        assert 0 <= it.allocated_discount and it.unit_price <= it.list_price
    for o in orders:
        lines = by_order[o.id]
        assert o.goods_amount == sum(l.quantity * l.unit_price for l in lines)
        assert o.discount_amount == sum(l.allocated_discount for l in lines)
        assert o.paid_amount == o.goods_amount - o.discount_amount == sum(l.paid_amount for l in lines)
        assert len({l.product_id for l in lines}) == len(lines)   # 唯一键 (order_id, product_id)


def test_single_category_per_order(data):
    _, products, _, _, orders, items = data
    cat_of = {p.id: p.category_id for p in products}
    cats = {}
    for it in items:
        cats.setdefault(it.order_id, set()).add(cat_of[it.product_id])
    assert all(len(c) == 1 for c in cats.values())


def test_status_and_times(data):
    params, _, _, users, orders, _ = data
    registered = {u.id: u.registered_at for u in users}
    for o in orders:
        assert (o.paid_at is not None) == (o.status in ("paid", "refunded"))
        assert o.paid_at is None or o.paid_at >= o.ordered_at
        assert registered[o.user_id] <= o.ordered_at
        assert params.start <= o.ordered_at.date() <= params.end


def test_reproducible():
    a, b = generate(seed=11, target_orders=500), generate(seed=11, target_orders=500)
    assert a[4] == b[4] and a[5] == b[5] and a[3] == b[3]
    c = generate(seed=12, target_orders=500)
    assert a[4] != c[4]
