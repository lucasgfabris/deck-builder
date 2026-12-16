from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+psycopg://deckbuilder:deckbuilder@localhost:5432/deckbuilder"
    data_dir: Path = Path("data")
    rulesets_dir: Path = Path("config/rulesets")
    ontology_dir: Path = Path("config/ontology")
    archetypes_dir: Path = Path("config/archetypes")
    embedding_model: str = "intfloat/multilingual-e5-base"


@lru_cache
def get_settings() -> Settings:
    return Settings()
