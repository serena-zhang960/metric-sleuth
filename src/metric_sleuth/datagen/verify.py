"""写库后用 SQL 核对数据（导入时关闭了外键检查，数据库没替我们查，这里补上）。

每条检查是一条返回"违规行数"的 SQL，结果为 0 才算通过。外键检查根据反射出的外键自动生成。
"""

from datetime import date, timedelta
from typing import NamedTuple

from sqlalchemy import Engine, inspect, text


class CheckResult(NamedTuple):
    name: str
    violations: int

    @property
    def ok(self) -> bool:
        return self.violations == 0


def _checks(engine: Engine, start: date, end: date, single_category: bool) -> list[tuple[str, str]]:
    insp = inspect(engine)
    checks = []
    for table in insp.get_table_names():
        for fk in insp.get_foreign_keys(table):
            col, ref_table, ref_col = fk["constrained_columns"][0], fk["referred_table"], fk["referred_columns"][0]
            checks.append((f"外键 {fk['name']}：{table}.{col} 都能在 {ref_table} 找到",
                           f"SELECT COUNT(*) FROM {table} t LEFT JOIN {ref_table} r ON t.{col} = r.{ref_col} "
                           f"WHERE r.{ref_col} IS NULL"))
    end_excl = end + timedelta(days=1)
    checks += [
        ("每个订单至少有一条明细",
         "SELECT COUNT(*) FROM orders o LEFT JOIN order_items i ON i.order_id = o.id WHERE i.id IS NULL"),
        ("订单金额 = 明细合计（商品金额、优惠、实付）",
         """SELECT COUNT(*) FROM orders o JOIN (
                SELECT order_id, SUM(quantity * unit_price) g, SUM(allocated_discount) a, SUM(paid_amount) p
                FROM order_items GROUP BY order_id) i ON i.order_id = o.id
            WHERE o.goods_amount <> i.g OR o.discount_amount <> i.a OR o.paid_amount <> i.p
               OR o.paid_amount <> o.goods_amount - o.discount_amount"""),
        ("明细：实付 = 数量 × 成交价 − 分摊优惠，且 0 ≤ 分摊优惠、成交价 ≤ 标价",
         """SELECT COUNT(*) FROM order_items
            WHERE paid_amount <> quantity * unit_price - allocated_discount
               OR allocated_discount < 0 OR unit_price > list_price OR unit_price <= 0"""),
        ("支付时间晚于下单时间",
         "SELECT COUNT(*) FROM orders WHERE paid_at IS NOT NULL AND paid_at < ordered_at"),
        ("下单时间在数据范围内",
         f"SELECT COUNT(*) FROM orders WHERE ordered_at < '{start}' OR ordered_at >= '{end_excl}'"),
        ("用户注册时间早于其首单",
         """SELECT COUNT(*) FROM users u JOIN (SELECT user_id, MIN(ordered_at) first_at FROM orders GROUP BY user_id) f
            ON f.user_id = u.id WHERE u.registered_at > f.first_at"""),
        ("商品上架时间早于被购买",
         """SELECT COUNT(*) FROM order_items i JOIN orders o ON o.id = i.order_id JOIN products p ON p.id = i.product_id
            WHERE p.listed_at > o.ordered_at"""),
    ]
    if single_category:
        checks += [
            ("单品类订单：每个订单的明细只属于一个品类",
             """SELECT COUNT(*) FROM (SELECT i.order_id FROM order_items i JOIN products p ON p.id = i.product_id
                GROUP BY i.order_id HAVING COUNT(DISTINCT p.category_id) > 1) x"""),
            ("流量与订单一致：每个切片的订单数 ≤ 会话数",
             """SELECT COUNT(*) FROM (
                    SELECT DATE(o.ordered_at) d, o.channel_id c, o.ship_province_id p, oc.k, COUNT(*) n
                    FROM orders o JOIN (
                        SELECT i.order_id, MIN(pr.category_id) k FROM order_items i
                        JOIN products pr ON pr.id = i.product_id GROUP BY i.order_id) oc ON oc.order_id = o.id
                    GROUP BY d, c, p, oc.k) x
                LEFT JOIN daily_traffic t ON t.stat_date = x.d AND t.channel_id = x.c
                     AND t.province_id = x.p AND t.category_id = x.k
                WHERE x.n > COALESCE(t.sessions, 0)"""),
        ]
    return checks


def run_checks(engine: Engine, start: date, end: date, single_category: bool = True) -> list[CheckResult]:
    results = []
    with engine.connect() as conn:
        for name, sql in _checks(engine, start, end, single_category):
            results.append(CheckResult(name, int(conn.execute(text(sql)).scalar())))
    return results


def summary(engine: Engine) -> dict:
    """几个直观的统计：用于终端打印和运行清单。"""
    with engine.connect() as conn:
        def one(sql):
            return conn.execute(text(sql)).one()

        users, buyers = one("SELECT (SELECT COUNT(*) FROM users), (SELECT COUNT(DISTINCT user_id) FROM orders)")
        repeat = one("""SELECT AVG(n > 1) FROM (SELECT COUNT(*) n FROM orders WHERE status IN ('paid','refunded')
                        GROUP BY user_id) x""")[0]
        mismatch = one("""SELECT AVG(o.ship_province_id <> u.current_province_id) FROM orders o
                          JOIN users u ON u.id = o.user_id""")[0]
        status = dict(conn.execute(text("SELECT status, COUNT(*) FROM orders GROUP BY status")).all())
        gmv_by_top = conn.execute(text("""
            SELECT c.top_category, SUM(i.quantity * i.unit_price) FROM order_items i
            JOIN orders o ON o.id = i.order_id JOIN products p ON p.id = i.product_id
            JOIN categories c ON c.id = p.category_id WHERE o.status IN ('paid','refunded')
            GROUP BY c.top_category ORDER BY 2 DESC""")).all()
    total = sum(float(v) for _, v in gmv_by_top)
    return {
        "用户数": users, "下过单的用户": buyers, "复购用户占比": round(float(repeat), 3),
        "收货省份与当前省份不同的订单占比": round(float(mismatch), 3), "订单状态": status,
        "一级品类 GMV 占比": {k: round(float(v) / total, 3) for k, v in gmv_by_top},
    }
