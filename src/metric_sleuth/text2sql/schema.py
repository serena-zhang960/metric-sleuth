"""读取 shop 库表结构（列、类型、中文注释、外键、维度取值），拼成放进 prompt 的精简文本。

分两层：load_schema() 连数据库读取（读一次即可）；render_schema() 是纯计算，把读到的结构拼成文本，可单独测试。
命令行查看效果：uv run python -m metric_sleuth.text2sql.schema
"""

from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import Engine, inspect, text

from metric_sleuth.db import get_agent_engine


@dataclass(frozen=True)
class Column:
    name: str
    type: str                   # 如 "int unsigned"、"decimal(12, 2)"
    comment: str
    nullable: bool
    primary_key: bool
    references: str | None      # 外键指向，如 "users.id"


@dataclass(frozen=True)
class Table:
    name: str
    comment: str
    columns: tuple[Column, ...]


@dataclass(frozen=True)
class DimensionValues:
    title: str                  # 如 "provinces.region（大区）及所属省份 province_name"
    lines: tuple[str, ...]      # 如 ("华北：北京、天津、……", ……)


@dataclass(frozen=True)
class SchemaInfo:
    database: str
    server_version: str
    tables: tuple[Table, ...]
    dimensions: tuple[DimensionValues, ...]


# 维度的实际取值：放进 prompt，模型才会写 region = '华东'，而不是 '华东地区'
_GROUPED_DIMENSIONS = (
    ("provinces.region（大区）及所属省份 provinces.province_name",
     "SELECT region, GROUP_CONCAT(province_name ORDER BY id SEPARATOR '、') FROM provinces "
     "GROUP BY region ORDER BY MIN(id)"),
    ("categories.top_category（一级品类）及其下的 categories.category_name（二级品类）",
     "SELECT top_category, GROUP_CONCAT(category_name ORDER BY id SEPARATOR '、') FROM categories "
     "GROUP BY top_category ORDER BY MIN(id)"),
)
_FLAT_DIMENSIONS = (
    ("channels.channel_name（渠道）", "SELECT GROUP_CONCAT(channel_name ORDER BY id SEPARATOR '、') FROM channels"),
)


def load_schema(engine: Engine) -> SchemaInfo:
    """从数据库读出表结构和维度取值。表按名称排序，保证每次生成的文本完全一样。"""
    insp = inspect(engine)
    tables = []
    for name in sorted(insp.get_table_names()):
        pk = set(insp.get_pk_constraint(name)["constrained_columns"])
        refs = {fk["constrained_columns"][0]: f"{fk['referred_table']}.{fk['referred_columns'][0]}"
                for fk in insp.get_foreign_keys(name)}
        columns = tuple(
            Column(name=c["name"], type=c["type"].compile(dialect=engine.dialect).lower(),
                   comment=c.get("comment") or "", nullable=c["nullable"],
                   primary_key=c["name"] in pk, references=refs.get(c["name"]))
            for c in insp.get_columns(name)
        )
        tables.append(Table(name, insp.get_table_comment(name)["text"] or "", columns))

    with engine.connect() as conn:
        database, version = conn.execute(text("SELECT DATABASE(), VERSION()")).one()
        dims = [DimensionValues(title, tuple(f"{k}：{v}" for k, v in conn.execute(text(sql))))
                for title, sql in _GROUPED_DIMENSIONS]
        dims += [DimensionValues(title, (conn.execute(text(sql)).scalar(),)) for title, sql in _FLAT_DIMENSIONS]
        first, last = conn.execute(text("SELECT DATE(MIN(ordered_at)), DATE(MAX(ordered_at)) FROM orders")).one()
        dims.append(DimensionValues("订单数据的时间范围（orders.ordered_at）", (f"{first} ~ {last}",)))
    return SchemaInfo(database, version, tuple(tables), tuple(dims))


def render_column(col: Column) -> str:
    flags = "".join([" 主键" if col.primary_key else "",
                     f" → {col.references}" if col.references else "",
                     " 可空" if col.nullable else ""])
    return f"  - {col.name} {col.type}{flags}：{col.comment}"


def render_schema(info: SchemaInfo) -> str:
    """拼成精简文本：每张表一段，每列一行（列名 类型 主键/外键/可空：注释），最后是维度取值。"""
    major_minor = ".".join(info.server_version.split(".")[:2])
    lines = [f"数据库：MySQL {major_minor}，库名 {info.database}", "", "## 表结构"]
    for table in info.tables:
        lines.append(f"表 {table.name}：{table.comment}")
        lines.extend(render_column(c) for c in table.columns)
    lines += ["", "## 维度取值（写筛选条件时必须使用这些原值）"]
    for dim in info.dimensions:
        lines.append(f"- {dim.title}：")
        lines.extend(f"  {line}" for line in dim.lines)
    return "\n".join(lines)


@lru_cache
def get_schema_text() -> str:
    """供 prompt 使用：读一次、缓存住。表结构变了要重启程序。"""
    return render_schema(load_schema(get_agent_engine()))


if __name__ == "__main__":
    text_ = get_schema_text()
    print(text_)
    print(f"\n（共 {len(text_)} 个字符）")
