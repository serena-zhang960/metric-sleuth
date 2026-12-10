"""guard.py 的测试：恶意 / 违规 SQL 全部被拦截，正常查询放行，LIMIT 按上限改写。"""

import re

import pytest

from metric_sleuth.config import ROOT_DIR
from metric_sleuth.text2sql.guard import ALLOWED_TABLES, cap_limit, check_sql


# ---------- 应该放行 ----------
@pytest.mark.parametrize("sql", [
    "SELECT SUM(paid_amount) FROM orders WHERE status = 'paid'",
    "SELECT product_name FROM products WHERE product_name = 'DELETE' LIMIT 5",  # 字符串里的 DELETE 不误伤
    "SELECT COUNT(*) FROM orders -- 以后再 drop",                               # 注释里的 drop 不误伤
    "WITH t AS (SELECT id FROM orders) SELECT COUNT(*) FROM t",                # WITH 的临时表名不误伤
    "SELECT id FROM orders UNION SELECT id FROM users",
    "SELECT COUNT(*) FROM orders;",                                            # 模型常在结尾加分号
    "SELECT COUNT(*) FROM shop.orders",                                        # 写明 shop 库也可以
])
def test_safe_sql_passes(sql):
    r = check_sql(sql)
    assert r.ok, r.reason
    assert r.code is None
    assert r.sql


# ---------- 应该拦截（同时断言拦截类别，避免"因为别的原因碰巧被拒绝"）----------
@pytest.mark.parametrize("sql, code", [
    ("", "empty"),
    ("   ", "empty"),
    ("SELEC id FROM orders", "parse_error"),                           # 语法错误
    ("SELECT * FROM orders INTO OUTFILE '/tmp/x'", "parse_error"),     # 导出文件，sqlglot 解析不了
    ("SELECT 1; DROP TABLE orders", "multi_statement"),
    ("DELETE FROM orders", "not_select"),                              # 写操作
    ("UPDATE orders SET paid_amount = 0", "not_select"),
    ("DROP TABLE orders", "not_select"),
    ("INSERT INTO orders SELECT * FROM orders", "not_select"),         # 里面有 SELECT，但根节点是 INSERT
    ("GRANT ALL ON *.* TO agent_ro", "not_select"),
    ("SHOW TABLES", "not_select"),
    ("SELECT * FROM mysql.user", "table_not_allowed"),                 # 系统库
    ("SELECT * FROM information_schema.tables", "table_not_allowed"),
    ("SELECT * FROM mysql.orders", "table_not_allowed"),               # 表名在白名单，但库不对
    ("SELECT * FROM secret_table", "table_not_allowed"),               # 不在白名单的表
    ("SELECT SLEEP(10)", "function_not_allowed"),                      # 危险函数
    ("select sleep(10)", "function_not_allowed"),                      # 小写也要拦
    ("SELECT id FROM orders WHERE id = (SELECT SLEEP(1))", "function_not_allowed"),  # 藏在子查询里
    ("SELECT BENCHMARK(1000000, MD5('a'))", "function_not_allowed"),
    ("SELECT LOAD_FILE('/etc/passwd')", "function_not_allowed"),
    ("SELECT id FROM orders FOR UPDATE", "locking_read"),              # 加锁读，会阻塞写入
])
def test_dangerous_sql_rejected(sql, code):
    r = check_sql(sql)
    assert not r.ok
    assert r.code == code, f"期望 {code}，实际 {r.code}：{r.reason}"
    assert r.sql is None
    assert r.reason


# ---------- LIMIT 改写 ----------
@pytest.mark.parametrize("sql, expected, rewritten", [
    ("SELECT id FROM orders", "SELECT id FROM orders LIMIT 100", True),
    ("SELECT id FROM orders LIMIT 10000", "SELECT id FROM orders LIMIT 100", True),
    ("SELECT id FROM orders LIMIT 5", "SELECT id FROM orders LIMIT 5", False),
    ("SELECT id FROM orders LIMIT 100", "SELECT id FROM orders LIMIT 100", False),
    ("SELECT id FROM orders LIMIT 20, 500", "SELECT id FROM orders LIMIT 100 OFFSET 20", True),
    # 聚合只返回一行，补上 LIMIT 不影响结果；limit_rewritten=True 不代表"被截断"
    ("SELECT SUM(paid_amount) FROM orders", "SELECT SUM(paid_amount) FROM orders LIMIT 100", True),
    ("SELECT id FROM orders UNION SELECT id FROM users",
     "SELECT id FROM orders UNION SELECT id FROM users LIMIT 100", True),   # 加在整个 UNION 的最外层
])
def test_limit_rewrite(sql, expected, rewritten):
    # 注意：期望文本依赖 sqlglot 的输出格式（如 LIMIT 20, 500 → LIMIT 100 OFFSET 20），升级 sqlglot 后可能要调整
    r = check_sql(sql)
    assert r.ok, r.reason
    assert r.sql == expected
    assert r.limit_rewritten is rewritten


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM orders /*!50000 , SLEEP(5) */",   # MySQL 可执行注释：内容会被执行
    "SELECT COUNT(*) FROM orders -- 以后再 drop",
])
def test_comments_stripped(sql):
    """交给数据库的 SQL 里不能保留任何注释。"""
    r = check_sql(sql)
    assert r.ok, r.reason
    assert "/*" not in r.sql and "--" not in r.sql and "SLEEP" not in r.sql.upper()


@pytest.mark.parametrize("n, expected", [(None, 100), (10000, 100), (5, 5), (100, 100)])
def test_cap_limit(n, expected):
    assert cap_limit(n) == expected


def test_allowed_tables_match_ddl():
    """白名单和 DDL 是两份定义，用测试保证它们一致。"""
    ddl = (ROOT_DIR / "docker" / "mysql" / "init" / "02-shop-schema.sql").read_text(encoding="utf-8")
    assert ALLOWED_TABLES == set(re.findall(r"CREATE TABLE (\w+)", ddl))
