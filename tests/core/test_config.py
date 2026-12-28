from app.core.config import Settings


def make_settings(**values: str) -> Settings:
    return Settings(_env_file=None, rag_timeout_seconds=1, **values)


def test_database_url_uses_asyncpg():
    settings = make_settings(database_url="postgresql://user:pw@host:5432/db")

    assert settings.database_url.get_secret_value() == "postgresql+asyncpg://user:pw@host:5432/db"
    assert "pw" not in repr(settings)


def test_allowed_origins_are_split():
    settings = make_settings(
        database_url="postgresql://host/db", allowed_origins="https://a.com, https://b.com/,"
    )

    assert settings.allowed_origins == ["https://a.com", "https://b.com"]
