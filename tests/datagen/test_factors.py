"""因子计算：校准后期望订单数等于目标；异常只作用在场景切片上，且恰好乘以 multiplier。"""

import numpy as np
import pytest

from metric_sleuth.datagen.factors import build_expectation, daily_promotions
from metric_sleuth.datagen.params import Params
from metric_sleuth.datagen.scenario import Scenario


@pytest.fixture(scope="module")
def params():
    return Params()


def test_calibration(params):
    base = build_expectation(params)
    assert (base.sessions * base.cvr).sum() == pytest.approx(params.traffic.target_orders)
    assert base.sessions.shape == (730, 4, 31, 20)


@pytest.mark.parametrize("factor, attr", [("sessions", "sessions"), ("conversion_rate", "cvr"),
                                          ("avg_order_value", "aov_mult")])
def test_scenario_only_touches_its_block(params, factor, attr):
    s = Scenario.model_validate(dict(name="t", start="2026-11-01", end="2026-11-30", factor=factor,
                                     multiplier=0.5, filter={"region": "华东", "category": "手机"}))
    base, exp = build_expectation(params), build_expectation(params, [s])
    ratio = getattr(exp, attr) / getattr(base, attr)
    mask = (s.day_mask(params.days)[:, None, None, None] & s.filter.masks()[0][None, :, None, None]
            & s.filter.masks()[1][None, None, :, None] & s.filter.masks()[2][None, None, None, :])
    assert np.allclose(ratio[mask], 0.5)
    assert np.allclose(ratio[~mask], 1.0)


def test_promotions(params):
    promos = dict(zip(params.days, daily_promotions(params)))
    from datetime import date
    assert promos[date(2025, 11, 11)].full_reduction == (300, 50)
    assert promos[date(2025, 3, 5)].names == ()
