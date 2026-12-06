"""金额计算（纯计算，全部用 Decimal）：单品直降、满减、优惠按比例分摊、尾差处理。"""

from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import NamedTuple, Sequence

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def to_money(x: float | Decimal | int) -> Decimal:
    """转成两位小数的 Decimal。float 先转字符串，避免把二进制误差带进来。"""
    if isinstance(x, float):
        x = Decimal(repr(x))
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def discounted_price(list_price: Decimal, keep_ratio: float) -> Decimal:
    """单品直降后的成交单价：标价 × 保留比例，四舍五入到分，最低 0.01 元。"""
    price = (list_price * Decimal(repr(keep_ratio))).quantize(CENT, rounding=ROUND_HALF_UP)
    return max(min(price, list_price), CENT)


def full_reduction_amount(goods_amount: Decimal, threshold: int, off: int) -> Decimal:
    """满减：每满 threshold 元减 off 元，最多减到只剩 0.01 元。"""
    times = int(goods_amount // threshold)
    return min(Decimal(times * off), goods_amount - CENT).quantize(CENT) if times else ZERO


def allocate_discount(line_amounts: Sequence[Decimal], discount: Decimal) -> list[Decimal]:
    """把整单优惠按金额比例分摊到各行。

    前面各行向下取整到分，尾差全部计入最后一行，保证各行之和恰好等于 discount。
    调用方应把金额最大的行放在最后，这样尾差不会超过该行金额。
    """
    total = sum(line_amounts, ZERO)
    if discount < ZERO or discount > total:
        raise ValueError(f"优惠金额 {discount} 不在 [0, {total}] 范围内")
    if discount == ZERO:
        return [ZERO] * len(line_amounts)
    allocated = [(discount * a / total).quantize(CENT, rounding=ROUND_DOWN) for a in line_amounts[:-1]]
    last = discount - sum(allocated, ZERO)
    if last > line_amounts[-1]:
        raise ValueError("尾差超过最后一行金额：请把金额最大的行放在最后")
    return allocated + [last]


class PricedLine(NamedTuple):
    quantity: int
    list_price: Decimal
    unit_price: Decimal
    allocated_discount: Decimal
    paid_amount: Decimal


class PricedOrder(NamedTuple):
    lines: list[PricedLine]
    goods_amount: Decimal
    discount_amount: Decimal
    paid_amount: Decimal


def price_order(lines: Sequence[tuple[int, Decimal, Decimal]], discount: Decimal) -> PricedOrder:
    """lines：每行 (数量, 标价, 成交单价)，已按行金额从小到大排好。返回带分摊和实付的完整金额。"""
    amounts = [q * unit for q, _, unit in lines]
    goods = sum(amounts, ZERO)
    discount = min(discount, goods)
    allocated = allocate_discount(amounts, discount)
    priced = [PricedLine(q, lp, up, a, amt - a) for (q, lp, up), amt, a in zip(lines, amounts, allocated)]
    return PricedOrder(priced, goods, discount, goods - discount)
