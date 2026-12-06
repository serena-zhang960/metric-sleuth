"""写库：关闭外键检查、清空 shop 库各表、按批写入、恢复外键检查。

全程用同一个连接（FOREIGN_KEY_CHECKS 是会话级设置）。每次 write() 调用单独提交，
这样订单可以按天流式写入，不必把几百万行都放进内存。中途失败会留下写了一半的数据，
但脚本是幂等的（每次先清空），重新运行一遍即可。
"""

from collections.abc import Iterable
from itertools import batched
from typing import NamedTuple

from sqlalchemy import Engine, MetaData, delete, insert, text

BATCH_SIZE = 5000    # 每批写多少行


class ShopWriter:
    def __init__(self, engine: Engine, batch_size: int = BATCH_SIZE):
        self.engine = engine
        self.batch_size = batch_size
        self.counts: dict[str, int] = {}

    def __enter__(self) -> "ShopWriter":
        self.conn = self.engine.connect()
        self.metadata = MetaData()
        self.metadata.reflect(bind=self.conn)
        self.conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if exc_type is not None:
                self.conn.rollback()
            # 连接会回到连接池，会话变量不会自动复位，必须恢复
            self.conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
            self.conn.commit()
        finally:
            self.conn.close()

    def clear_all(self) -> None:
        """清空 shop 库全部表（seed_rw 没有 DROP 权限，不能 TRUNCATE，只能 DELETE）。"""
        for table in reversed(self.metadata.sorted_tables):
            self.conn.execute(delete(table))
        self.conn.commit()

    def write(self, row_class: type[NamedTuple], rows: Iterable[NamedTuple]) -> int:
        """把一批行写进 row_class.__tablename__ 对应的表并提交，返回写入行数。"""
        table = self.metadata.tables[row_class.__tablename__]
        n = 0
        for batch in batched(rows, self.batch_size):
            self.conn.execute(insert(table), [r._asdict() for r in batch])
            n += len(batch)
        self.conn.commit()
        self.counts[table.name] = self.counts.get(table.name, 0) + n
        return n
