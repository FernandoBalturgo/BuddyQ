"""
Tests for the ENABLE_SESSION_LOGGING toggle in core/session.py.

When disabled, importing session must not create a sessions/ directory and the
log_* helpers must be no-ops. When enabled (default), a timestamped session
folder is created and the transcript is written to transcript.json.

session.py is imported fresh with ``sys.modules["config"]`` pointed at an
isolated config whose BASE_DIR is a temp directory, so any files land under
tmp_path and never pollute the repo's sessions/.
"""

import importlib.util
import os
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "core"
CONFIG_PATH = CORE / "config.py"


def _load_isolated_config(tmp_path, monkeypatch, env=None):
    core = tmp_path / "core"
    core.mkdir(exist_ok=True)
    shutil.copy(CONFIG_PATH, core / "config.py")
    (tmp_path / ".env").write_text("", encoding="utf-8")

    monkeypatch.delenv("ENABLE_SESSION_LOGGING", raising=False)
    monkeypatch.delenv("LANGUAGE", raising=False)
    for key, val in (env or {}).items():
        monkeypatch.setenv(key, val)

    spec = importlib.util.spec_from_file_location("config", core / "config.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["config"] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_session(cfg):
    """Import a fresh session module bound to ``cfg``."""
    sys.modules["config"] = cfg
    if str(CORE) not in sys.path:
        sys.path.insert(0, str(CORE))
    sys.modules.pop("session", None)
    import session  # noqa: E402
    return session


@pytest.fixture(autouse=True)
def _cleanup_modules():
    yield
    for name in ("session", "config"):
        sys.modules.pop(name, None)


# ── 1. Disabled ───────────────────────────────────────────────────────────────

def test_disabled_creates_no_session_dir(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch, {
        "ENABLE_SESSION_LOGGING": "false",
    })
    session = _load_session(cfg)

    assert session.get_session_dir() == ""
    # logging is a no-op and must not create anything
    session.log_user("hello")
    session.log_assistant("hi there")

    sessions_dir = tmp_path / "sessions"
    assert not sessions_dir.exists() or not any(sessions_dir.iterdir())
    assert session.get_transcript() == []


# ── 2. Enabled (default) ──────────────────────────────────────────────────────

def test_enabled_creates_session_dir(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch)  # default ON
    session = _load_session(cfg)

    sess_dir = session.get_session_dir()
    assert sess_dir, "a session directory path must be reported"
    assert os.path.isdir(sess_dir)
    assert sess_dir.startswith(str(tmp_path))


def test_enabled_writes_transcript(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch)
    session = _load_session(cfg)
    sess_dir = session.get_session_dir()

    session.log_user("what is the weather")
    session.log_assistant("it is sunny")

    transcript = session.get_transcript()
    assert [t["role"] for t in transcript] == ["user", "assistant"]
    assert transcript[0]["text"] == "what is the weather"

    on_disk = Path(sess_dir) / "transcript.json"
    assert on_disk.exists()
    assert (Path(sess_dir) / "latest.txt").exists()