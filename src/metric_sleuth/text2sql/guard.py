"""SQL 安全校验（纯计算）：只放行单条 SELECT、表白名单、拒绝危险函数、LIMIT 取上限。"""

from typing import Literal, NamedTuple

import sqlglot
from sqlglot import exp

MAX_LIMIT = 100
ALLOWED_DATABASES = {"", "shop"}   # 表名前不写库名，或写 shop
ALLOWED_TABLES = {
    "provinces", "categories", "channels", "products",
    "users", "orders", "order_items", "daily_traffic",
}
BLOCKED_FUNCTIONS = {"SLEEP", "BENCHMARK", "LOAD_FILE"}

# 拒绝类别：测试按类别断言，才能区分"拒绝对了"和"因为别的原因碰巧被拒绝"
RejectCode = Literal[
    "empty",                 # 空字符串或只有空白
    "parse_error",           # 解析失败（语法错误、INTO OUTFILE 等 sqlglot 不认的写法）
    "multi_statement",       # 多条语句
    "not_select",            # 根节点不是 SELECT / UNION（写操作、SHOW、GRANT 等）
    "table_not_allowed",     # 用到白名单以外的库或表
    "function_not_allowed",  # 用到危险函数
    "locking_read",          # SELECT ... FOR UPDATE / LOCK IN SHARE MODE
]


class GuardResult(NamedTuple):
    ok: bool
    sql: str | None              # 改写后的 SQL；拒绝时为 None
    code: RejectCode | None      # 拒绝类别；通过时为 None
    reason: str                  # 给人看的拒绝原因；通过时为空字符串
    limit_rewritten: bool        # 是否补上或压低了 LIMIT。注意：这不等于"结果被截断"，
                                 # 是否真的截断要等执行后看返回行数是否等于上限（由 executor 判断）


def reject(code: RejectCode, reason: str) -> GuardResult:
    """拒绝时统一用它返回，保证 sql 一定是 None。"""
    return GuardResult(False, None, code, reason, False)


def cap_limit(n: int | None) -> int:
    """没写 LIMIT 或超过上限 → 用上限；否则保持原样。"""
    if n is None or n > MAX_LIMIT:
        return MAX_LIMIT
    return n


def check_sql(sql: str) -> GuardResult:
    # 第 1 步：不能是空的
    if not sql.strip():
        return reject("empty", "SQL 为空")

    # 第 2 步：能解析，且只有一条语句（结尾分号会多解析出一个 None，先过滤掉）
    try:
        statements = sqlglot.parse(sql, read="mysql")
    except sqlglot.errors.ParseError:
        return reject("parse_error", "语法错误，无法解析")
    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        return reject("multi_statement", "只能有一条语句")
    tree = statements[0]

    # 第 3 步：最外层必须是查询
    if not isinstance(tree, (exp.Select, exp.Union)):
        return reject("not_select", "只允许查询语句")

    # 第 4 步：整棵树里不能有写操作（多加的一道防线）
    if tree.find(exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter) is not None:
        return reject("not_select", "不允许写操作")

    # 第 5 步：不能加锁读。UNION 的每个分支都是一个 Select，所以遍历整棵树里的 Select
    if any(select.args.get("locks") for select in tree.find_all(exp.Select)):
        return reject("locking_read", "不允许 FOR UPDATE / LOCK IN SHARE MODE 等加锁读")

    # 第 6 步：库名、表名白名单。WITH 定义的临时表也会以 Table 节点出现，要先排除
    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        db, name = table.db.lower(), table.name.lower()
        if not db and not table.catalog and name in cte_names:
            continue
        if table.catalog or db not in ALLOWED_DATABASES or name not in ALLOWED_TABLES:
            return reject("table_not_allowed", f"不允许访问表 {table.sql(dialect='mysql')}")

    # 第 7 步：危险函数。sqlglot 不认识的函数（如 SLEEP）解析成 Anonymous，名字在 .name 里
    for func in tree.find_all(exp.Func):
        name = func.name if isinstance(func, exp.Anonymous) else func.sql_name()
        if name.upper() in BLOCKED_FUNCTIONS:
            return reject("function_not_allowed", f"不允许调用函数 {name.upper()}")

    # 第 8 步：LIMIT 取上限。LIMIT 不是整数常量（理论上 MySQL 不允许）时也按上限处理
    limit_node = tree.args.get("limit")
    value = limit_node.expression if limit_node is not None else None
    current = int(value.this) if isinstance(value, exp.Literal) and value.is_int else None
    new_limit = cap_limit(current)
    rewritten = new_limit != current
    if rewritten:
        tree = tree.limit(new_limit)   # 返回新树；原来的 OFFSET 会保留
    # 输出时去掉所有注释：MySQL 的 /*!50000 ... */ 是"可执行注释"，里面的内容会被真正执行
    return GuardResult(True, tree.sql(dialect="mysql", comments=False), None, "", rewritten)
