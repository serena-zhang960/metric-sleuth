from functools import lru_cache

from sqlalchemy import URL, Engine, create_engine

from metric_sleuth.config import get_seed_settings


@lru_cache
def get_seed_engine() -> Engine:
    """数据生成脚本用的 Engine：seed_rw 账号，连 shop 库。"""
    s = get_seed_settings()
    url = URL.create(
        drivername="mysql+pymysql",
        username=s.seed_rw_user,
        password=s.seed_rw_password.get_secret_value(),  # SecretStr 要取出原文
        host=s.mysql_host,
        port=s.mysql_port,
        database=s.seed_rw_database,
        query={"charset": "utf8mb4"},  # 连接用 utf8mb4，避免中文乱码
    )
    return create_engine(url)
