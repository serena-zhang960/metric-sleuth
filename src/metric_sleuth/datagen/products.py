"""生成商品表：对数正态价格、长尾热度权重，并产出按品类分组的抽样表。

约定：抽样表的键是品类在 reference.CATEGORIES 中的下标 k（从 0 开始），对应 categories.id = k + 1。
"""

from datetime import datetime, time, timedelta
from decimal import Decimal
from math import log
from statistics import NormalDist
from typing import NamedTuple

import numpy as np

from metric_sleuth.datagen.params import Params
from metric_sleuth.datagen.pricing import to_money
from metric_sleuth.datagen.reference import CATEGORIES
from metric_sleuth.datagen.rows import ProductRow


class CategoryCatalog(NamedTuple):
    """一个二级品类的抽样表：按热度概率抽商品。三个字段按位置一一对应。"""

    product_ids: np.ndarray        # 商品 id
    cdf: np.ndarray                # 热度的累积概率，最后一个元素为 1，用 searchsorted 抽样
    list_prices: tuple[Decimal, ...]


def _charm_price(p: float) -> float:
    """真实感：价格以 9 结尾（2999、299、39.9）。"""
    if p >= 1000:
        return round(p, -2) - 1
    if p >= 100:
        return round(p, -1) - 1
    return max(round(p) - 0.1, 0.9)


def generate_products(params: Params, rng: np.random.Generator) -> tuple[list[ProductRow], dict[int, CategoryCatalog]]:
    pp = params.product
    z = NormalDist().inv_cdf((1 + pp.price_coverage) / 2)   # 90% 区间对应 ±1.645 个标准差
    start_dt = datetime.combine(params.start, time())
    listed_from_dt = datetime.combine(pp.listed_from, time())
    listed_span = int((start_dt - listed_from_dt).total_seconds())

    rows: list[ProductRow] = []
    catalogs: dict[int, CategoryCatalog] = {}
    next_id = 1
    for k, cat in enumerate(CATEGORIES):
        n = pp.per_category
        # 对数正态：把价格区间看作约 90% 商品所在的范围，反推对数空间的均值和标准差
        mu = (log(cat.min_price) + log(cat.max_price)) / 2
        sigma = (log(cat.max_price) - log(cat.min_price)) / (2 * z)
        raw = np.clip(rng.lognormal(mu, sigma, size=n), cat.min_price, cat.max_price)
        prices = [to_money(min(max(_charm_price(float(p)), cat.min_price), cat.max_price)) for p in raw]

        # 长尾热度：先随机打乱排名，再按 1 / k^s 赋权，避免 id 越小越热门
        ranks = rng.permutation(n) + 1
        weights = 1.0 / ranks.astype(float) ** pp.popularity_exponent
        cdf = np.cumsum(weights / weights.sum())
        cdf[-1] = 1.0

        brands = pp.brands[cat.top_category]
        brand_idx = rng.integers(0, len(brands), size=n)
        series = rng.choice(list("ASXMPR"), size=n)
        models = rng.integers(1, 20, size=n)
        offsets = rng.integers(0, listed_span, size=n)

        ids = np.arange(next_id, next_id + n)
        for i in range(n):
            rows.append(ProductRow(
                id=int(ids[i]),
                product_name=f"{brands[brand_idx[i]]}{cat.name} {series[i]}{int(models[i])}",
                category_id=k + 1,
                current_price=prices[i],
                listed_at=listed_from_dt + timedelta(seconds=int(offsets[i])),
            ))
        catalogs[k] = CategoryCatalog(product_ids=ids, cdf=cdf, list_prices=tuple(prices))
        next_id += n
    return rows, catalogs
