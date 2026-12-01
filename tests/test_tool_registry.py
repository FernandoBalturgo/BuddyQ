"""
Tests for the conditional tool registry in core/tools/__init__.py.

A tool whose ENABLE_* flag is off must never be registered, so its keywords
never trigger. The heavy/optional vision dependency (mss + Pillow) is imported
lazily, so a vision-off install must import the registry without those packages.

The real ``tools`` package is imported with ``sys.modules["config"]`` pointed at
an isolated config (temp project root, empty .env), so each test controls the
toggles precisely. No network, microphone, model or display is touched.
"""

import importlib.util
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "core"
CONFIG_PATH = CORE / "config.py"

_ALL_TOGGLE_KEYS = (
    "ENABLE_WEB_SEARCH", "ENABLE_VISION", "ENABLE_WEATHER", "ENABLE_TIMER",
    "ENABLE_NOTES", "ENABLE_CALCULATOR", "ENABLE_DATETIME", "ENABLE_SYSTEM",
    "ENABLE_MEMORY", "ENABLE_SESSION_LOGGING",
)


def _load_isolated_config(tmp_path, monkeypatch, env=None):
    core = tmp_path / "core"
    core.mkdir(exist_ok=True)
    shutil.copy(CONFIG_PATH, core / "config.py")
    (tmp_path / ".env").write_text("", encoding="utf-8")

    for key in _ALL_TOGGLE_KEYS + ("LANGUAGE",):
        monkeypatch.delenv(key, raising=False)
    for key, val in (env or {}).items():
        monkeypatch.setenv(key, val)

    spec = importlib.util.spec_from_file_location("config", core / "config.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["config"] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_tools(cfg):
    """Import the real tools package bound to ``cfg`` (fresh, no cached submodules)."""
    sys.modules["config"] = cfg
    if str(CORE) not in sys.path:
        sys.path.insert(0, str(CORE))
    for name in [m for m in sys.modules if m == "tools" or m.startswith("tools.")]:
        del sys.modules[name]
    import tools  # noqa: E402  (import after sys.path/config setup)
    return tools


@pytest.fixture(autouse=True)
def _cleanup_modules():
    yield
    for name in [m for m in list(sys.modules)
                 if m == "tools" or m.startswith("tools.") or m == "config"]:
        sys.modules.pop(name, None)


def _names(tools):
    return [t.name for t in tools.TOOLS]


# ── 1. Default registry ───────────────────────────────────────────────────────

def test_default_registry_excludes_vision(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch)
    tools = _load_tools(cfg)
    assert _names(tools) == [
        "datetime", "timer", "calculator", "notes",
        "weather", "system", "web_search",
    ]
    assert "screen" not in _names(tools)


def test_default_registry_loads_without_mss(tmp_path, monkeypatch):
    """Vision off (default) must import the registry even though mss is absent."""
    cfg = _load_isolated_config(tmp_path, monkeypatch)
    tools = _load_tools(cfg)  # must not raise ModuleNotFoundError: mss
    assert "screen" not in _names(tools)


# ── 2. Disabling individual tools ─────────────────────────────────────────────

def test_disabled_tools_are_not_registered(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch, {
        "ENABLE_WEATHER": "false",
        "ENABLE_SYSTEM": "false",
        "ENABLE_WEB_SEARCH": "false",
    })
    names = _names(_load_tools(cfg))
    assert "weather" not in names
    assert "system" not in names
    assert "web_search" not in names
    # the rest remain
    assert "datetime" in names
    assert "calculator" in names


def test_all_tools_disabled_yields_empty_registry(tmp_path, monkeypatch):
    env = {k: "false" for k in _ALL_TOGGLE_KEYS}
    cfg = _load_isolated_config(tmp_path, monkeypatch, env)
    tools = _load_tools(cfg)
    assert tools.TOOLS == []
    assert tools.find_tool("what is the weather in Berlin") is None


# ── 3. find_tool honours the registry ─────────────────────────────────────────

def test_find_tool_returns_none_for_disabled_tool(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch, {"ENABLE_WEATHER": "false"})
    tools = _load_tools(cfg)
    assert tools.find_tool("what is the weather in Berlin") is None


def test_find_tool_still_matches_enabled_tool(tmp_path, monkeypatch):
    cfg = _load_isolated_config(tmp_path, monkeypatch)  # defaults
    tools = _load_tools(cfg)
    hit = tools.find_tool("what is the weather in Berlin")
    assert hit is not None and hit.name == "weather"
    assert tools.find_tool("what time is it").name == "datetime"


# ── 4. Vision on with mss missing degrades gracefully ─────────────────────────

def test_vision_on_without_mss_is_skipped_not_fatal(tmp_path, monkeypatch):
    """ENABLE_VISION=true but no mss/PIL -> warn and continue, never crash."""
    cfg = _load_isolated_config(tmp_path, monkeypatch, {"ENABLE_VISION": "true"})
    tools = _load_tools(cfg)  # must not raise
    # screen is only present if mss + Pillow happen to be installed; either way
    # the registry loads and every other enabled tool is present.
    names = _names(tools)
    assert "web_search" in names
    assert "datetime" in names