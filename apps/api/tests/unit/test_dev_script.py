"""Unit tests for cross-platform scripts/dev.py setup, port checks, and doctor."""

import socket
from pathlib import Path

import pytest
from scripts.dev import (
    DEFAULT_PORTS,
    cmd_setup,
    detect_port_conflicts,
    is_port_in_use,
    read_configured_ports,
)


def test_read_configured_ports_reads_env_file_and_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in DEFAULT_PORTS:
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("API_PORT=8123\nWEB_PORT=3123\n", encoding="utf-8")
    ports = read_configured_ports(env_file)
    assert ports["API_PORT"] == 8123
    assert ports["WEB_PORT"] == 3123
    assert ports["POSTGRES_PORT"] == 5432
    assert ports["REDIS_PORT"] == 6379


def test_detect_port_conflicts_catches_active_listener() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(5)
        bound_port = int(srv.getsockname()[1])
        assert is_port_in_use(bound_port) is True
        conflicts = detect_port_conflicts({"API_PORT": bound_port})
        assert conflicts == [("API_PORT", bound_port)]


def test_cmd_setup_fails_cleanly_on_port_conflict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env.example").write_text("API_PORT=8000\n", encoding="utf-8")
    monkeypatch.setattr("scripts.dev.ROOT_DIR", tmp_path)
    monkeypatch.setattr("scripts.dev.detect_port_conflicts", lambda _ports: [("API_PORT", 8000)])
    with pytest.raises(SystemExit) as exc:
        cmd_setup()
    assert exc.value.code == 1
    assert (tmp_path / ".env").exists()
