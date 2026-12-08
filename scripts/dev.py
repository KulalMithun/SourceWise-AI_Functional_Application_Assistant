"""Cross-platform development task runner for macOS, Linux, and Windows."""

from __future__ import annotations

import argparse
import ctypes
import os
import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any, ClassVar

ROOT_DIR = Path(__file__).resolve().parents[1]
API_DIR = ROOT_DIR / "apps" / "api"
WEB_DIR = ROOT_DIR / "apps" / "web"

DEFAULT_PORTS: dict[str, int] = {
    "POSTGRES_PORT": 5432,
    "REDIS_PORT": 6379,
    "API_PORT": 8000,
    "WEB_PORT": 3000,
    "MAILPIT_SMTP_PORT": 1025,
    "MAILPIT_UI_PORT": 8025,
}


def _find_python_executable() -> str:
    candidates = [
        API_DIR / ".venv" / "Scripts" / "python.exe",
        API_DIR / ".venv" / "bin" / "python",
    ]
    for cand in candidates:
        if cand.exists():
            return str(cand)
    return sys.executable


def _find_bin(tool_name: str) -> str:
    if tool_name == "npm" and os.name == "nt":
        found = shutil.which("npm.cmd") or shutil.which("npm")
    else:
        found = shutil.which(tool_name)
    if found:
        return found
    for suffix in ("", ".exe"):
        venv_tool = (
            API_DIR / ".venv" / ("Scripts" if os.name == "nt" else "bin") / f"{tool_name}{suffix}"
        )
        if venv_tool.exists():
            return str(venv_tool)
    return tool_name


def _run(
    args: list[str],
    *,
    cwd: Path = ROOT_DIR,
    extra_env: dict[str, str] | None = None,
    check: bool = True,
) -> int:
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(args, cwd=cwd, env=env, check=False)  # noqa: S603
    if check and proc.returncode != 0:
        raise SystemExit(proc.returncode)
    return proc.returncode


def _parse_env_file(env_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_path.exists():
        return values
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip().strip('"').strip("'")
    return values


def read_configured_ports(env_path: Path = ROOT_DIR / ".env") -> dict[str, int]:
    """Read host ports from .env or fall back to defaults."""
    env_map = _parse_env_file(env_path)
    resolved: dict[str, int] = {}
    for key, default_port in DEFAULT_PORTS.items():
        raw = os.environ.get(key) or env_map.get(key)
        try:
            resolved[key] = int(raw) if raw else default_port
        except ValueError:
            resolved[key] = default_port
    return resolved


def is_port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    """Return True if a TCP service is already listening on host:port (IPv4 or IPv6)."""
    targets: list[tuple[socket.AddressFamily, str]] = [(socket.AF_INET, host)]
    if host == "127.0.0.1":
        targets.append((socket.AF_INET6, "::1"))
    for family, addr in targets:
        try:
            with socket.socket(family, socket.SOCK_STREAM) as sock:
                sock.settimeout(0.3)
                if sock.connect_ex((addr, port)) == 0:
                    return True
        except OSError:
            continue
    return False


def detect_port_conflicts(ports: dict[str, int]) -> list[tuple[str, int]]:
    """Return list of (env_var, port) pairs that are already bound locally."""
    return [(key, port) for key, port in ports.items() if is_port_in_use(port)]


def _free_memory_mb() -> int | None:
    try:
        if os.name == "nt":

            class _MemStatus(ctypes.Structure):
                _fields_: ClassVar[list[tuple[str, Any]]] = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MemStatus()
            stat.dwLength = ctypes.sizeof(_MemStatus)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))  # type: ignore[attr-defined]
            return int(stat.ullAvailPhys // (1024 * 1024))
        meminfo = Path("/proc/meminfo")
        if meminfo.exists():
            for line in meminfo.read_text(encoding="utf-8").splitlines():
                if line.startswith("MemAvailable:"):
                    kb = int(line.split()[1])
                    return kb // 1024
        if hasattr(os, "sysconf"):
            pages = os.sysconf("SC_AVPHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            return int((pages * page_size) // (1024 * 1024))
    except Exception:
        return None
    return None


def cmd_setup() -> None:
    """Initialize .env from .env.example if absent and check port conflicts."""
    env_file = ROOT_DIR / ".env"
    example_file = ROOT_DIR / ".env.example"
    if not env_file.exists():
        shutil.copy2(example_file, env_file)
        print("Created .env from .env.example.")
    else:
        print(".env already exists; keeping existing values.")

    ports = read_configured_ports(env_file)
    conflicts = detect_port_conflicts(ports)
    if conflicts:
        print("Port conflict detected:")
        for var_name, port in conflicts:
            print(f"  - Port {port} ({var_name}) is already in use.")
        print("Stop the conflicting process or change the port value in .env, then re-run setup.")
        raise SystemExit(1)
    print("Setup complete. Configured ports are available:", ports)


def cmd_doctor() -> None:
    """Verify Docker, Compose, ports, disk space, memory, and .env configuration."""
    issues = 0
    print(f"SourceWise Doctor ({platform.system()} {platform.machine()})")

    docker_bin = shutil.which("docker")
    if not docker_bin:
        print("[FAIL] Docker CLI not found in PATH. Install Docker Desktop or Docker Engine.")
        issues += 1
    else:
        info_rc = subprocess.run(  # noqa: S603
            [docker_bin, "info"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        ).returncode
        if info_rc == 0:
            print("[OK]   Docker daemon is reachable.")
        else:
            print(
                "[FAIL] Docker daemon is not running. Start Docker Desktop or the docker service."
            )
            issues += 1

        comp_rc = subprocess.run(  # noqa: S603
            [docker_bin, "compose", "version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        ).returncode
        if comp_rc == 0:
            print("[OK]   Docker Compose v2 is available.")
        else:
            print("[FAIL] Docker Compose v2 plugin not available.")
            issues += 1

    env_path = ROOT_DIR / ".env"
    if env_path.exists():
        print("[OK]   .env file found.")
    else:
        print("[WARN] .env missing. Run: python scripts/dev.py setup")
        issues += 1

    ports = read_configured_ports(env_path)
    conflicts = detect_port_conflicts(ports)
    if conflicts:
        for var_name, port in conflicts:
            print(f"[WARN] Port {port} ({var_name}) is currently in use.")
    else:
        print(f"[OK]   Configured host ports are free: {list(ports.values())}")

    usage = shutil.disk_usage(ROOT_DIR)
    free_gb = usage.free / (1024**3)
    if free_gb < 5.0:
        print(f"[FAIL] Low free disk space ({free_gb:.1f} GB). At least 5 GB is required.")
        issues += 1
    else:
        print(f"[OK]   Free disk space: {free_gb:.1f} GB.")

    free_ram_mb = _free_memory_mb()
    if free_ram_mb is None:
        print("[INFO] Free memory metric unavailable on this platform.")
    elif free_ram_mb < 1500:
        print(f"[WARN] Low available memory ({free_ram_mb} MB). 2 GB+ free RAM is recommended.")
    else:
        print(f"[OK]   Available memory: {free_ram_mb} MB.")

    if issues > 0:
        raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Cross-platform SourceWise task runner.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in (
        "setup",
        "up",
        "down",
        "migrate",
        "seed",
        "test",
        "lint",
        "diagnostics",
        "doctor",
    ):
        sub.add_parser(name)
    logs_p = sub.add_parser("logs")
    logs_p.add_argument("service", nargs="?", default=None)
    eval_p = sub.add_parser("eval")
    eval_p.add_argument("--mode", choices=["smoke", "full"], default="smoke")

    args = parser.parse_args()
    py = _find_python_executable()
    docker = _find_bin("docker")
    npm = _find_bin("npm")
    ruff = _find_bin("ruff")
    mypy = _find_bin("mypy")
    pytest_bin = _find_bin("pytest")

    if args.command == "setup":
        cmd_setup()
    elif args.command == "doctor":
        cmd_doctor()
    elif args.command == "up":
        _run([docker, "compose", "up", "--build", "-d"])
    elif args.command == "down":
        _run([docker, "compose", "down"])
    elif args.command == "logs":
        cmd = [docker, "compose", "logs", "--tail=200"]
        if args.service:
            cmd.append(args.service)
        _run(cmd)
    elif args.command == "migrate":
        _run([_find_bin("alembic"), "upgrade", "head"], cwd=API_DIR)
    elif args.command == "seed":
        _run([py, "-m", "app.db.seed"], cwd=API_DIR)
    elif args.command == "lint":
        _run([py, str(ROOT_DIR / "scripts" / "check_style.py")])
        _run([py, str(ROOT_DIR / "scripts" / "print_versions.py"), "--check"])
        _run([ruff, "check", "."], cwd=API_DIR)
        _run([ruff, "format", "--check", "."], cwd=API_DIR)
        _run([mypy, "app"], cwd=API_DIR)
        _run([npm, "run", "lint"], cwd=WEB_DIR)
        _run([npm, "run", "format:check"], cwd=WEB_DIR)
        _run([npm, "run", "typecheck"], cwd=WEB_DIR)
    elif args.command == "test":
        _run([pytest_bin, "-v"], cwd=API_DIR)
        _run([npm, "run", "test"], cwd=WEB_DIR)
    elif args.command == "eval":
        _run(
            [py, "-m", "eval.run_eval", "--mode", args.mode],
            cwd=API_DIR,
            extra_env={"PYTHONPATH": str(ROOT_DIR)},
        )
    elif args.command == "diagnostics":
        _run([py, str(ROOT_DIR / "scripts" / "diagnostics.py")])


if __name__ == "__main__":
    main()
