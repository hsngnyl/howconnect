from pathlib import Path
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    APP_NAME: str = "Bağlantı Haritası — Sosyal Köprü Platformu"
    API_V1_PREFIX: str = "/api/v1"
    SECRET_KEY: str = "local-mvp-super-secret-key-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 gün
    DATABASE_URL: str = f"sqlite:///{Path.home() / 'howconnect.db'}"
    CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # E-posta (SMTP) Ayarları — Canlıda info@howconnect.com üzerinden gönderim
    MAIL_FROM: str = "info@howconnect.com"
    MAIL_FROM_NAME: str = "HowConnect"
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_USE_TLS: bool = True

    class Config:
        env_file = ".env"


settings = Settings()
