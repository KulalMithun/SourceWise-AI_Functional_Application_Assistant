"""Unit tests for DB pool sizing, NullPool toggle, and session cleanup on exceptions."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.core.config import Settings
from app.db.session import create_engine_from_settings, get_db_session
from sqlalchemy.pool import NullPool


def test_postgres_pool_defaults_and_null_pool_toggle() -> None:
    cfg = Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql+asyncpg://user:pass@localhost:5432/db",
    )
    assert cfg.db_pool_size == 5
    assert cfg.db_max_overflow == 5
    assert cfg.db_pool_recycle == 300
    assert cfg.db_use_null_pool is False

    with patch("app.db.session.create_async_engine") as mock_create:
        create_engine_from_settings(cfg)
        _, kwargs = mock_create.call_args
        assert kwargs["pool_size"] == 5
        assert kwargs["max_overflow"] == 5
        assert kwargs["pool_recycle"] == 300
        assert kwargs["pool_timeout"] == 30
        assert kwargs["pool_pre_ping"] is True
        assert "poolclass" not in kwargs

    null_cfg = Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql+asyncpg://user:pass@localhost:5432/db",
        db_use_null_pool=True,
    )
    with patch("app.db.session.create_async_engine") as mock_create:
        create_engine_from_settings(null_cfg)
        _, kwargs = mock_create.call_args
        assert kwargs["poolclass"] is NullPool
        assert "pool_size" not in kwargs


@pytest.mark.asyncio
async def test_get_db_session_rolls_back_and_closes_on_exception() -> None:
    mock_session = AsyncMock()
    mock_cm = MagicMock()
    mock_cm.__aenter__ = AsyncMock(return_value=mock_session)
    mock_cm.__aexit__ = AsyncMock(return_value=False)
    mock_factory = MagicMock(return_value=mock_cm)

    with patch("app.db.session.get_session_factory", return_value=mock_factory):
        gen = get_db_session()
        yielded = await gen.__anext__()
        assert yielded is mock_session
        with pytest.raises(RuntimeError, match="boom"):
            await gen.athrow(RuntimeError("boom"))

    mock_session.rollback.assert_awaited_once()
    mock_session.close.assert_awaited_once()
