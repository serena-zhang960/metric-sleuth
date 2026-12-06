"""场景校验：写错名字、日期颠倒、筛不到切片都要在启动时报错。"""

from datetime import date
from pathlib import Path

import pytest

from metric_sleuth.config import ROOT_DIR
from metric_sleuth.datagen.scenario import Scenario, check_in_range, load_scenarios

BASE = dict(name="t", start="2026-11-01", end="2026-11-30", factor="sessions", multiplier=0.5)


def test_single_value_becomes_tuple():
    s = Scenario.model_validate({**BASE, "filter": {"region": "华东", "category": ["手机", "平板"]}})
    assert s.filter.region == ("华东",) and s.filter.category == ("手机", "平板")


@pytest.mark.parametrize("bad", [
    {"filter": {"region": "华冬"}},                       # 名称写错
    {"filter": {"region": "华东", "province": "广东"}},    # 省份不属于大区 → 筛不到切片
    {"start": "2026-12-01"},                              # 结束早于开始
    {"factor": "avg_order_value", "multiplier": 1.2},      # 客单价只能压低
    {"multiplier": 0},
    {"unknown_field": 1},                                 # 不认识的字段
])
def test_invalid_scenarios_rejected(bad):
    with pytest.raises(ValueError):
        Scenario.model_validate({**BASE, **bad})


def test_masks():
    s = Scenario.model_validate({**BASE, "filter": {"region": "华东", "category": "手机", "channel": "抖音"}})
    channel, province, category = s.filter.masks()
    assert channel.sum() == 1 and province.sum() == 7 and category.sum() == 1


def test_bundled_scenario_files_are_valid():
    paths = sorted((ROOT_DIR / "data" / "scenarios").glob("*.yaml"))
    scenarios = load_scenarios(paths)
    assert len(scenarios) >= 2
    check_in_range(scenarios, date(2024, 12, 1), date(2026, 11, 30))
