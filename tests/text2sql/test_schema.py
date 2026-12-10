"""schema.py 的测试：渲染是纯计算，直接测；读数据库的部分在数据库没启动时自动跳过。"""

import pytest
from sqlalchemy.exc import OperationalError

from metric_sleuth.text2sql.schema import Column, DimensionValues, SchemaInfo, Table, render_schema

FAKE = SchemaInfo(
    database="shop",
    server_version="8.4.3",
    tables=(Table("orders", "订单表", (
        Column("id", "int unsigned", "订单 ID", nullable=False, primary_key=True, references=None),
        Column("user_id", "int unsigned", "下单用户", nullable=False, primary_key=False, references="users.id"),
        Column("paid_at", "datetime", "支付时间", nullable=True, primary_key=False, references=None),
    )),),
    dimensions=(DimensionValues("channels.channel_name（渠道）", ("APP、抖音",)),),
)


def test_render_schema():
    text = render_schema(FAKE)
    assert text.startswith("数据库：MySQL 8.4，库名 shop")
    assert "表 orders：订单表" in text
    assert "  - id int unsigned 主键：订单 ID" in text
    assert "  - user_id int unsigned → users.id：下单用户" in text
    assert "  - paid_at datetime 可空：支付时间" in text
    assert "  APP、抖音" in text


def test_render_is_deterministic():
    assert render_schema(FAKE) == render_schema(FAKE)


def test_real_schema():
    """连真实数据库（agent_ro）：8 张表、外键和维度取值都在。数据库没启动时跳过。"""
    from metric_sleuth.text2sql.schema import get_schema_text
    try:
        text = get_schema_text()
    except OperationalError:
        pytest.skip("数据库没启动")
    for table in ("categories", "channels", "daily_traffic", "order_items", "orders", "products", "provinces", "users"):
        assert f"表 {table}：" in text
    assert "user_id integer unsigned → users.id" in text
    assert "华东：上海、江苏、浙江、安徽、福建、江西、山东" in text
    assert "APP、小程序、抖音、PC" in text
