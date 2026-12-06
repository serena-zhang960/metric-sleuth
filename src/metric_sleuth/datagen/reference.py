"""维度参考数据（省份、品类、渠道及其权重），并转换为维度表的行。"""
from typing import NamedTuple

from metric_sleuth.datagen.rows import CategoryRow, ChannelRow, ProvinceRow


class ProvinceRef(NamedTuple):
    name: str          # 省份名
    region: str        # 大区
    weight: float      # 权重


class CategoryRef(NamedTuple):
    name: str          # 二级品类名
    top_category: str  # 一级品类
    min_price: int     # 价格下限（元）
    max_price: int     # 价格上限（元）
    weight: float


class ChannelRef(NamedTuple):
    name: str
    weight: float


# ========== 参考资料 ==========
# 注意：元素顺序决定 id（第 1 条就是 1 号），定下来后不要随意调换顺序，新增只加在末尾。
# 用元组而不是列表：模块级常量全程序共享一份，元组无法被 append / sort 意外改掉。

# 31 个省份，按七大区排列。权重按人口和经济规模分档，只看相对大小。
PROVINCES: tuple[ProvinceRef, ...] = (
    # 华北
    ProvinceRef("北京", "华北", 6),
    ProvinceRef("天津", "华北", 3),
    ProvinceRef("河北", "华北", 4),
    ProvinceRef("山西", "华北", 2),
    ProvinceRef("内蒙古", "华北", 1.5),
    # 东北
    ProvinceRef("辽宁", "东北", 3),
    ProvinceRef("吉林", "东北", 1.5),
    ProvinceRef("黑龙江", "东北", 2),
    # 华东
    ProvinceRef("上海", "华东", 6),
    ProvinceRef("江苏", "华东", 9),
    ProvinceRef("浙江", "华东", 8),
    ProvinceRef("安徽", "华东", 4),
    ProvinceRef("福建", "华东", 5),
    ProvinceRef("江西", "华东", 3),
    ProvinceRef("山东", "华东", 7),
    # 华中
    ProvinceRef("河南", "华中", 5),
    ProvinceRef("湖北", "华中", 5),
    ProvinceRef("湖南", "华中", 4),
    # 华南
    ProvinceRef("广东", "华南", 10),
    ProvinceRef("广西", "华南", 3),
    ProvinceRef("海南", "华南", 1),
    # 西南
    ProvinceRef("重庆", "西南", 3.5),
    ProvinceRef("四川", "西南", 5),
    ProvinceRef("贵州", "西南", 2),
    ProvinceRef("云南", "西南", 2.5),
    ProvinceRef("西藏", "西南", 0.3),
    # 西北
    ProvinceRef("陕西", "西北", 3),
    ProvinceRef("甘肃", "西北", 1.2),
    ProvinceRef("青海", "西北", 0.4),
    ProvinceRef("宁夏", "西北", 0.5),
    ProvinceRef("新疆", "西北", 1.5),
)

# 5 个一级品类 × 4 个二级品类 = 20 个。价格区间单位：元。
# 场景 A 要用到"手机"，必须保留；二级品类名不能重复（表上有唯一约束）。
CATEGORIES: tuple[CategoryRef, ...] = (
    # 手机数码
    CategoryRef("手机", "手机数码", 1000, 8000, 8),
    CategoryRef("耳机", "手机数码", 50, 1500, 6),
    CategoryRef("平板", "手机数码", 1500, 6000, 3),
    CategoryRef("充电配件", "手机数码", 20, 200, 7),
    # 家用电器
    CategoryRef("冰箱", "家用电器", 1500, 8000, 3),
    CategoryRef("洗衣机", "家用电器", 1200, 5000, 3),
    CategoryRef("空调", "家用电器", 2000, 8000, 3),
    CategoryRef("小家电", "家用电器", 50, 800, 6),
    # 服饰鞋包
    CategoryRef("男装", "服饰鞋包", 80, 800, 6),
    CategoryRef("女装", "服饰鞋包", 80, 1000, 8),
    CategoryRef("运动鞋", "服饰鞋包", 200, 1500, 5),
    CategoryRef("箱包", "服饰鞋包", 100, 2000, 3),
    # 美妆个护
    CategoryRef("护肤", "美妆个护", 50, 1500, 6),
    CategoryRef("彩妆", "美妆个护", 30, 600, 5),
    CategoryRef("洗护", "美妆个护", 20, 150, 7),
    CategoryRef("香水", "美妆个护", 200, 1500, 2),
    # 食品生鲜
    CategoryRef("零食", "食品生鲜", 10, 100, 9),
    CategoryRef("水果", "食品生鲜", 20, 200, 7),
    CategoryRef("酒水饮料", "食品生鲜", 20, 500, 5),
    CategoryRef("粮油调味", "食品生鲜", 15, 150, 6),
)

# 场景 B 要用到"抖音"，必须保留。
CHANNELS: tuple[ChannelRef, ...] = (
    ChannelRef("APP", 5),
    ChannelRef("小程序", 2.5),
    ChannelRef("抖音", 2),
    ChannelRef("PC", 0.5),
)


# ========== 把参考资料转成维度表的行 ==========
# 按元素顺序编 id（从 1 开始），只取表里有的列，权重、价格区间不写进数据库。


def province_rows() -> list[ProvinceRow]:
    rows = []
    for i, p in enumerate(PROVINCES, start=1):
        rows.append(ProvinceRow(id=i, province_name=p.name, region=p.region))
    return rows


def category_rows() -> list[CategoryRow]:
    rows = []
    for i, c in enumerate(CATEGORIES, start=1):
        rows.append(CategoryRow(id=i, category_name=c.name, top_category=c.top_category))
    return rows


def channel_rows() -> list[ChannelRow]:
    rows = []
    for i, ch in enumerate(CHANNELS, start=1):
        rows.append(ChannelRow(id=i, channel_name=ch.name))
    return rows
