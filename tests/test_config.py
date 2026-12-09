import pytest
from pydantic import ValidationError

from app.core.config import Settings


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://one.example, https://two.example", ["https://one.example", "https://two.example"]),
        ('["https://one.example", "https://two.example"]', ["https://one.example", "https://two.example"]),
    ],
)
def test_allowed_origins_accepts_csv_and_json(monkeypatch, raw, expected):
    monkeypatch.setenv("ALLOWED_ORIGINS", raw)
    assert Settings(_env_file=None).allowed_origins == expected


def test_production_rejects_default_secret_and_sqlite():
    with pytest.raises(ValidationError):
        Settings(app_env="production", secret_key="development-only", database_url="sqlite:///unsafe.db")


def test_production_accepts_strong_secret_and_postgres():
    configured = Settings(
        app_env="production",
        secret_key="a-strong-production-secret-key-with-entropy-123456",
        database_url="postgresql+psycopg://user:pass@db/app",
    )
    assert configured.is_production
