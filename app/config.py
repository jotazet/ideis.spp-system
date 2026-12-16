from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_env: str = "local"
    app_version: str = "dev"


settings = Settings()
