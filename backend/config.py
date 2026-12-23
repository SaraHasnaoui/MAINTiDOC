from urllib.parse import quote_plus
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration centralisée chargée depuis les variables d'environnement / .env."""

    # ignore permet de tolérer d'anciennes variables présentes dans .env (ex: MINIO_*)
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # PostgreSQL
    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_db: str
    postgres_user: str
    postgres_password: str

    # Qdrant
    qdrant_host: str = "127.0.0.1"
    qdrant_http_port: int = 6333

    # RustFS (stockage objet compatible S3)
    rustfs_endpoint: str = "http://127.0.0.1:9000"
    rustfs_access_key: str
    rustfs_secret_key: str
    rustfs_region: str = "us-east-1"

    # Identité de l'API
    app_name: str = "MaintiDoc API"
    app_version: str = "0.1.0"

    @property
    def database_url(self) -> str:
        """Construit l'URL SQLAlchemy en encodant les caractères spéciaux du mot de passe."""
        pwd = quote_plus(self.postgres_password)
        return (
            f"postgresql+psycopg://{self.postgres_user}:{pwd}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


settings = Settings()
