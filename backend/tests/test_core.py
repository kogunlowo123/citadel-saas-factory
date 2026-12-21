"""Settings validation and token helpers."""

from datetime import timedelta

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.security import create_access_token, decode_token, hash_password, verify_password


def test_development_gets_a_distinct_random_secret_per_process():
    first = Settings(_env_file=None, app_env="development")
    second = Settings(_env_file=None, app_env="development")
    assert len(first.jwt_secret) >= 32
    assert first.jwt_secret != second.jwt_secret
    assert first.jwt_secret != first.secret_key


def test_production_refuses_to_start_without_explicit_secrets():
    with pytest.raises(ValidationError) as raised:
        Settings(_env_file=None, app_env="production")
    assert "JWT_SECRET" in str(raised.value) and "SECRET_KEY" in str(raised.value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", secret_key="a" * 40)


def test_production_starts_with_explicit_secrets():
    configured = Settings(
        _env_file=None, app_env="production", secret_key="a" * 40, jwt_secret="b" * 40
    )
    assert configured.jwt_secret == "b" * 40


def test_password_hash_round_trip():
    hashed = hash_password("s3cret-value")
    assert hashed != "s3cret-value"
    assert verify_password("s3cret-value", hashed)
    assert not verify_password("other", hashed)


def test_token_round_trip_expiry_and_tampering():
    token = create_access_token({"sub": "user-1"})
    assert decode_token(token)["sub"] == "user-1"
    assert decode_token(create_access_token({"sub": "u"}, timedelta(seconds=-5))) is None
    assert decode_token(token[:-2] + "xx") is None
