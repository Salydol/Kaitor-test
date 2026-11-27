from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    keitaro_url: str
    keitaro_api_key: str
    keitaro_admin_url: str = ""
    default_domain_id: int
    default_group_id: int
    default_traffic_source_id: int
    database_url: str = f"sqlite:///{BACKEND_DIR / 'kaitor.db'}"
    google_url: str = "https://google.com"


settings = Settings()
