from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# parents[2]：metric_sleuth → src → 项目根
ROOT_DIR = Path(__file__).resolve().parents[2]


class MySQLSettings(BaseSettings):
    """公共配置：所有程序共用的 MySQL 地址和读取方式。"""

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",  # .env 里其他程序的密码和 root 密码都不读
    )

    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306


class SeedSettings(MySQLSettings):
    """数据生成脚本：对 shop 库增删改查。"""

    seed_rw_user: str = "seed_rw"
    seed_rw_password: SecretStr
    seed_rw_database: str = "shop"


class AgentSettings(MySQLSettings):
    """Agent：对 shop 库只读，执行大模型生成的 SQL。"""

    agent_ro_user: str = "agent_ro"
    agent_ro_password: SecretStr
    agent_ro_database: str = "shop"


class AppSettings(MySQLSettings):
    """后端程序：读写 sleuth 库，存会话、任务等。"""

    app_rw_user: str = "app_rw"
    app_rw_password: SecretStr
    app_rw_database: str = "sleuth"


@lru_cache
def get_seed_settings() -> SeedSettings:
    return SeedSettings()


@lru_cache
def get_agent_settings() -> AgentSettings:
    return AgentSettings()


@lru_cache
def get_app_settings() -> AppSettings:
    return AppSettings()
