"""金额计算：分摊之和恰好等于优惠、尾差计入最后一行、满减规则。"""

from decimal import Decimal as D

import pytest

from metric_sleuth.datagen.pricing import (allocate_discount, discounted_price, full_reduction_amount,
                                           price_order, to_money)


def test_to_money_avoids_float_error():
    assert to_money(0.1 + 0.2) == D("0.30")
    assert to_money(2.675) == D("2.68")  # 四舍五入（float 2.675 实际略小于 2.675，用 repr 规避）


def test_allocate_sums_exactly_and_tail_on_last_line():
    lines = [D("33.33"), D("33.33"), D("33.34")]
    alloc = allocate_discount(lines, D("10.00"))
    assert sum(alloc) == D("10.00")
    assert alloc[:2] == [D("3.33"), D("3.33")]   # 前面各行向下取整
    assert alloc[2] == D("3.34")                 # 尾差计入最后一行


def test_allocate_zero_and_out_of_range():
    assert allocate_discount([D("5.00"), D("6.00")], D("0")) == [D("0.00"), D("0.00")]
    with pytest.raises(ValueError):
        allocate_discount([D("5.00")], D("5.01"))


def test_discounted_price_never_exceeds_list_and_has_floor():
    assert discounted_price(D("100.00"), 0.85) == D("85.00")
    assert discounted_price(D("0.05"), 0.01) == D("0.01")


def test_full_reduction():
    assert full_reduction_amount(D("599.00"), 300, 40) == D("40.00")
    assert full_reduction_amount(D("600.00"), 300, 40) == D("80.00")
    assert full_reduction_amount(D("299.99"), 300, 40) == D("0.00")


def test_price_order_consistency():
    order = price_order([(1, D("19.90"), D("19.90")), (2, D("59.00"), D("50.15"))], D("15.00"))
    assert order.goods_amount == D("19.90") + 2 * D("50.15")
    assert order.paid_amount == order.goods_amount - order.discount_amount
    assert sum(l.paid_amount for l in order.lines) == order.paid_amount
    for l in order.lines:
        assert l.paid_amount == l.quantity * l.unit_price - l.allocated_discount
