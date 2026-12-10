from functools import lru_cache
from pathlib import Path
from typing import Literal, NamedTuple, Self

from pydantic import SecretStr, model_validator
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
    agent_query_timeout_ms: int = 5000  # 单条查询最长执行时间，超时由 MySQL 中止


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


class LLMTarget(NamedTuple):
    """当前选定的大模型服务：地址、模型名、Key。"""

    base_url: str
    model: str
    api_key: SecretStr


class LLMSettings(BaseSettings):
    """大模型配置：两家都用 OpenAI 兼容接口，llm_provider 决定用哪一家。"""

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",  # .env 里数据库的密码不读
    )

    llm_provider: Literal["deepseek", "qwen"] = "deepseek"  # 用哪一家
    deepseek_api_key: SecretStr | None = None  # 两把钥匙都允许为空，只需配当前用的那一家
    qwen_api_key: SecretStr | None = None
    deepseek_base_url: str = "https://api.deepseek.com"  # 地址和模型名不是密钥，写成默认值
    qwen_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"  # 使用前以官方文档为准
    deepseek_model: str = "deepseek-chat"
    qwen_model: str = "qwen-plus"

    def current(self) -> LLMTarget:
        """根据 llm_provider，取出当前这一家的地址、模型名和 Key。"""
        if self.llm_provider == "deepseek":
            return LLMTarget(self.deepseek_base_url, self.deepseek_model, self.deepseek_api_key)
        return LLMTarget(self.qwen_base_url, self.qwen_model, self.qwen_api_key)

    @model_validator(mode="after")
    def check_key(self) -> Self:
        """选了哪一家，就必须配了那一家的 Key：在创建配置时就报错，而不是等到请求时收到 401。"""
        if self.current().api_key is None:
            raise ValueError(
                f"LLM_PROVIDER={self.llm_provider}，但没有配置对应的 API Key"
                f"（DEEPSEEK_API_KEY 或 QWEN_API_KEY）"
            )
        return self


@lru_cache
def get_llm_settings() -> LLMSettings:
    return LLMSettings()
