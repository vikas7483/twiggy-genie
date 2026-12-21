from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./twiggy.db"
    jwt_secret: str = "twiggy-genie-super-secret-change-in-prod"
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 24
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    mcp_server_url: str = "http://127.0.0.1:8000/mcp"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()