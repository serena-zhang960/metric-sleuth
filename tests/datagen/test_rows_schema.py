"""rows.py 的字段必须和 DDL 的列一一对应（名称、顺序、可空性），防止两份定义不一致。"""

import re
import typing

import pytest

from metric_sleuth.config import ROOT_DIR
from metric_sleuth.datagen import rows

DDL = (ROOT_DIR / "docker" / "mysql" / "init" / "02-shop-schema.sql").read_text(encoding="utf-8")
ROW_CLASSES = [rows.ProvinceRow, rows.CategoryRow, rows.ChannelRow, rows.ProductRow, rows.UserRow,
               rows.OrderRow, rows.OrderItemRow, rows.TrafficRow]


def ddl_columns(table: str) -> list[tuple[str, bool]]:
    body = re.search(rf"CREATE TABLE {table} \((.*?)\n\)", DDL, re.S).group(1)
    cols = []
    for line in body.splitlines():
        m = re.match(r"\s+([a-z_]+)\s+[A-Z]+", line)
        if m:
            cols.append((m.group(1), "NOT NULL" not in line))
    return cols


@pytest.mark.parametrize("cls", ROW_CLASSES, ids=lambda c: c.__name__)
def test_row_matches_ddl(cls):
    cols = ddl_columns(cls.__tablename__)
    assert list(cls._fields) == [c for c, _ in cols]
    hints = typing.get_type_hints(cls)
    for name, nullable in cols:
        assert (type(None) in typing.get_args(hints[name])) == nullable, name
