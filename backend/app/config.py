from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://localhost:5432/goalz"
    test_database_url: str = "postgresql+psycopg://localhost:5432/goalz_test"


settings = Settings()
