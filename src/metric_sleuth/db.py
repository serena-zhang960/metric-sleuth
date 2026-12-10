from functools import lru_cache

from pydantic import SecretStr
from sqlalchemy import URL, Engine, create_engine

from metric_sleuth.config import get_agent_settings, get_seed_settings


def _make_engine(host: str, port: int, user: str, password: SecretStr, database: str, **kwargs) -> Engine:
    """按账号建 Engine。各账号只是用户名、密码、库名不同，拼 URL 的逻辑集中在这里。"""
    url = URL.create(
        drivername="mysql+pymysql",
        username=user,
        password=password.get_secret_value(),  # SecretStr 只在这里取出原文
        host=host,
        port=port,
        database=database,
        query={"charset": "utf8mb4"},          # 连接用 utf8mb4，避免中文乱码
    )
    return create_engine(url, **kwargs)


@lru_cache
def get_seed_engine() -> Engine:
    """数据生成脚本用的 Engine：seed_rw 账号，连 shop 库。"""
    s = get_seed_settings()
    return _make_engine(s.mysql_host, s.mysql_port, s.seed_rw_user, s.seed_rw_password, s.seed_rw_database)


@lru_cache
def get_agent_engine() -> Engine:
    """Agent 执行大模型生成的 SQL 用的 Engine：agent_ro 只读账号，连 shop 库。

    pool_pre_ping：从连接池取连接时先检查是否还活着。Agent 是长期运行的服务，
    MySQL 会断开空闲超过 wait_timeout（默认 8 小时）的连接，不检查就会报 "MySQL server has gone away"。
    init_command：每个新建的连接一建立就设置查询超时（只对 SELECT 生效），
    所以连接池里的每个连接都一定带着超时，不依赖调用方记得去设。
    """
    s = get_agent_settings()
    timeout = int(s.agent_query_timeout_ms)
    return _make_engine(s.mysql_host, s.mysql_port, s.agent_ro_user, s.agent_ro_password, s.agent_ro_database,
                        pool_pre_ping=True,
                        connect_args={"init_command": f"SET SESSION max_execution_time = {timeout}"})
