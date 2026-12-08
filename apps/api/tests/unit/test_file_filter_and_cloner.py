"""Unit tests for repository file filtering, path traversal checks, and safe fixture cloning."""

from pathlib import Path

import pytest
from app.core.config import Settings
from app.core.exceptions import AppError
from app.ingestion.cloner import clone_repository_safely, safe_resolve_child
from app.ingestion.file_filter import filter_repository_files


def test_safe_resolve_child_blocks_traversal(tmp_path: Path) -> None:
    with pytest.raises(AppError, match="traversal"):
        safe_resolve_child(tmp_path, "../../etc/passwd")


def test_file_filter_skips_noise_binaries_and_secrets(
    tmp_path: Path, test_settings: Settings
) -> None:
    (tmp_path / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "node_modules" / "pkg" / "index.js").write_text("console.log(1)")
    (tmp_path / ".env").write_text("SECRET=123")
    (tmp_path / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00")
    (tmp_path / "src" / "orders").mkdir(parents=True)
    (tmp_path / "src" / "orders" / "service.py").write_text(
        'API_KEY = "sk-ant-api03-1234567890abcdefghij"\ndef create():\n    return True\n'
    )

    summary = filter_repository_files(tmp_path, test_settings)
    paths = [f.relative_path for f in summary.files]
    assert paths == ["src/orders/service.py"]
    assert summary.files[0].module_name == "Sales Orders"
    assert "sk-ant-api03" not in summary.files[0].content
    assert summary.files[0].redacted_secret_count >= 1


def test_clone_fixture_repository_cleans_up_temp_dir(test_settings: Settings) -> None:
    cloned_root: Path | None = None
    with clone_repository_safely(
        repo_url="fixture://erp_sample",
        branch="main",
        token=None,
        settings=test_settings,
    ) as ws:
        cloned_root = ws.root_dir
        assert len(ws.commit_sha) == 40
        assert all(ch in "0123456789abcdef" for ch in ws.commit_sha)
        assert ws.commit_sha != "fixture0001"
        assert ws.is_empty is False
        assert (cloned_root / "backend" / "sales" / "order_service.py").exists()

    assert cloned_root is not None
    assert not cloned_root.exists()
