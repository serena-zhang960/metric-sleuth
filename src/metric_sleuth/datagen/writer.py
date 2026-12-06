"""写库：关闭外键检查、清空 shop 库各表、按批写入、恢复外键检查。"""
from typing import NamedTuple

from sqlalchemy import Engine, MetaData, delete, insert, text

BATCH_SIZE = 5000    # 每批写多少行


def write_all(engine: Engine, row_lists: list[list[NamedTuple]]) -> None:
    """清空所有表，再把每一组行写进对应的表。"""
    with engine.begin() as conn:
        metadata = MetaData()
        metadata.reflect(bind=conn)
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))

        try:
            for table in reversed(metadata.sorted_tables):
                conn.execute(delete(table))
            for rows in row_lists:
                if not rows:
                    continue
                name = type(rows[0]).__tablename__
                table = metadata.tables[name]
                for start in range(0, len(rows), BATCH_SIZE):
                    batch = rows[start:start + BATCH_SIZE]
                    conn.execute(insert(table), [r._asdict() for r in batch])
        finally:
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
