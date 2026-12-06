"""异常场景：读取 data/scenarios/*.yaml，用 pydantic 校验，并把筛选条件翻译成数组下标。

一个场景 = 时间范围 + 维度筛选 + 作用的因子 + 乘数。场景文件本身就是迭代 5 归因评测的标准答案。
筛选规则：同一维度内的多个取值是"或"，不同维度之间是"且"；某个维度不写表示不限。
"""

from datetime import date
from pathlib import Path
from typing import Literal

import numpy as np
import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from metric_sleuth.datagen.reference import CATEGORIES, CHANNELS, PROVINCES

Factor = Literal["sessions", "conversion_rate", "avg_order_value"]

_REGIONS = {p.region for p in PROVINCES}
_PROVINCES = {p.name for p in PROVINCES}
_TOP_CATEGORIES = {c.top_category for c in CATEGORIES}
_CATEGORIES = {c.name for c in CATEGORIES}
_CHANNELS = {c.name for c in CHANNELS}


class ScenarioFilter(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    region: tuple[str, ...] = ()
    province: tuple[str, ...] = ()
    top_category: tuple[str, ...] = ()
    category: tuple[str, ...] = ()
    channel: tuple[str, ...] = ()

    @field_validator("*", mode="before")
    @classmethod
    def _str_to_tuple(cls, v):
        """YAML 里写单个值（华东）或列表（[华东, 华南]）都可以。"""
        return (v,) if isinstance(v, str) else v

    @model_validator(mode="after")
    def _names_exist(self):
        checks = [("region", self.region, _REGIONS), ("province", self.province, _PROVINCES),
                  ("top_category", self.top_category, _TOP_CATEGORIES),
                  ("category", self.category, _CATEGORIES), ("channel", self.channel, _CHANNELS)]
        for field_name, values, allowed in checks:
            unknown = [v for v in values if v not in allowed]
            if unknown:
                raise ValueError(f"{field_name} 里有不存在的取值 {unknown}，可选：{sorted(allowed)}")
        return self

    def masks(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """返回 (渠道, 省份, 品类) 三个布尔数组，长度分别等于 reference 里对应元组的长度。"""
        channel = np.array([not self.channel or c.name in self.channel for c in CHANNELS])
        province = np.array([(not self.region or p.region in self.region)
                             and (not self.province or p.name in self.province) for p in PROVINCES])
        category = np.array([(not self.top_category or c.top_category in self.top_category)
                             and (not self.category or c.name in self.category) for c in CATEGORIES])
        return channel, province, category


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    description: str = ""
    start: date                                  # 含
    end: date                                    # 含
    filter: ScenarioFilter = ScenarioFilter()
    factor: Factor
    multiplier: float = Field(gt=0)

    @model_validator(mode="after")
    def _check(self):
        if self.end < self.start:
            raise ValueError(f"结束日期 {self.end} 早于开始日期 {self.start}")
        if self.factor == "avg_order_value" and self.multiplier > 1:
            raise ValueError("avg_order_value 是通过压低成交价实现的，multiplier 不能大于 1")
        if not all(m.any() for m in self.filter.masks()):
            raise ValueError("筛选条件没有匹配到任何切片（比如省份不属于所选大区）")
        return self

    def day_mask(self, days: tuple[date, ...]) -> np.ndarray:
        return np.array([self.start <= d <= self.end for d in days])


def load_scenarios(paths: list[Path]) -> list[Scenario]:
    scenarios = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        try:
            scenarios.append(Scenario.model_validate(data))
        except ValueError as e:
            raise ValueError(f"场景文件 {path} 校验失败：\n{e}") from e
    names = [s.name for s in scenarios]
    if len(names) != len(set(names)):
        raise ValueError(f"场景名重复：{names}")
    return scenarios


def check_in_range(scenarios: list[Scenario], start: date, end: date) -> None:
    for s in scenarios:
        if s.start < start or s.end > end:
            raise ValueError(f"场景「{s.name}」的时间 {s.start} ~ {s.end} 超出数据范围 {start} ~ {end}")
