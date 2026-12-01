"""
Tests for the app-launch and clipboard safety configs.

Covers the three app-launch modes (blocked / whitelist / shell) and the four
clipboard modes (blocked / read / write / full), plus config validation of
unknown mode values.

Both core/config.py and core/tools/system_tool.py are loaded directly from
their file paths with a stubbed ``core.tools.base`` package, so the tests do
not import the whole tools registry (which pulls in mss / PIL / openai / etc.).

Nothing is ever really launched or copied: os.startfile, subprocess.Popen,
webbrowser.open and the clipboard helpers are replaced with recorders.
"""

import importlib.util
import os
import sys
import types
import webbrowser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "core" / "config.py"
SYSTEM_PATH = ROOT / "core" / "tools" / "system_tool.py"


# ── module loading helpers ────────────────────────────────────────────────────

def _load_config():
    spec = importlib.util.spec_from_file_location("config", CONFIG_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["config"] = mod
    spec.loader.exec_module(mod)
    return mod


def _install_base_stubs():
    for name in ("core", "core.tools"):
        if name not in sys.modules:
            pkg = types.ModuleType(name)
            pkg.__path__ = []
            sys.modules[name] = pkg
    if "core.tools.base" not in sys.modules:
        base = types.ModuleType("core.tools.base")
        base.BaseTool = type("BaseTool", (), {})
        sys.modules["core.tools.base"] = base


def _load_system_tool(config_mod):
    _install_base_stubs()
    sys.modules["config"] = config_mod
    spec = importlib.util.spec_from_file_location(
        "core.tools.system_tool", SYSTEM_PATH
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["core.tools.system_tool"] = mod
    spec.loader.exec_module(mod)
    return mod


class LaunchRecorder:
    """Records os.startfile / subprocess.Popen / webbrowser.open calls."""

    def __init__(self, raise_startfile=False):
        self.calls = []
        self.web = []
        self.raise_startfile = raise_startfile

    def startfile(self, path):
        self.calls.append(("startfile", path))
        if self.raise_startfile:
            raise OSError("simulated: no such file")

    def popen(self, *args, **kwargs):
        self.calls.append(("popen", args, kwargs))
        return types.SimpleNamespace(pid=0)

    def web_open(self, url, *a, **k):
        self.web.append(url)
        return True


def _build(monkeypatch, app_mode=None, clipboard_mode=None, actions_mode=None,
           raise_startfile=False):
    """Load a fresh config + system_tool with the given modes and wire recorders."""
    if app_mode is None:
        monkeypatch.delenv("SYSTEM_APP_MODE", raising=False)
    else:
        monkeypatch.setenv("SYSTEM_APP_MODE", app_mode)
    if clipboard_mode is None:
        monkeypatch.delenv("CLIPBOARD_MODE", raising=False)
    else:
        monkeypatch.setenv("CLIPBOARD_MODE", clipboard_mode)
    if actions_mode is None:
        monkeypatch.delenv("SYSTEM_ACTIONS_MODE", raising=False)
    else:
        monkeypatch.setenv("SYSTEM_ACTIONS_MODE", actions_mode)

    cfg = _load_config()
    mod = _load_system_tool(cfg)

    rec = LaunchRecorder(raise_startfile=raise_startfile)
    monkeypatch.setattr(mod.os, "startfile", rec.startfile)
    monkeypatch.setattr(mod.subprocess, "Popen", rec.popen)
    monkeypatch.setattr(webbrowser, "open", rec.web_open)
    return cfg, mod, rec


# ── 1. App launching: blocked (default) ───────────────────────────────────────

class TestAppBlocked:
    def test_default_mode_is_blocked(self, monkeypatch):
        cfg, _, _ = _build(monkeypatch)
        assert cfg.SYSTEM_APP_MODE == "blocked"

    def test_open_app_refused_and_nothing_launched(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, app_mode="blocked")
        result = mod._open_app("notepad")
        assert "disabled" in result.lower()
        assert rec.calls == []

    def test_run_refuses_app(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, app_mode="blocked")
        result = mod.SystemTool().run("open notepad")
        assert "disabled" in result.lower()
        assert rec.calls == []

    def test_run_refuses_url(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, app_mode="blocked")
        result = mod.SystemTool().run("open youtube.com")
        assert "disabled" in result.lower()
        assert rec.calls == []
        assert rec.web == []


# ── 2. App launching: whitelist ───────────────────────────────────────────────

class TestAppWhitelist:
    def test_known_app_launches_via_startfile(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, app_mode="whitelist")
        result = mod.SystemTool().run("open notepad")
        assert result == "Opening notepad."
        assert rec.calls == [("startfile", "notepad.exe")]

    def test_unknown_app_refused(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, app_mode="whitelist")
        result = mod.SystemTool().run("open evil & calc")
        assert "whitelist" in result.lower()
        assert rec.calls == []

    def test_injection_payload_never_launched(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, app_mode="whitelist")
        mod._open_app("x & calc")
        mod._open_app("foo | whoami")
        assert rec.calls == []

    def test_no_shell_fallback_when_startfile_fails(self, monkeypatch):
        # startfile raises -> whitelist must NOT fall back to a shell.
        _, mod, rec = _build(
            monkeypatch, app_mode="whitelist", raise_startfile=True
        )
        result = mod._open_app("notepad")
        assert "could not open" in result.lower()
        assert all(c[0] != "popen" for c in rec.calls)

    def test_url_still_opens_in_browser(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, app_mode="whitelist")
        result = mod.SystemTool().run("open youtube.com")
        assert "youtube.com" in result
        assert rec.web == ["https://youtube.com"]


# ── 3. App launching: shell (opt-in, dangerous) ───────────────────────────────

class TestAppShell:
    def test_known_app_launches_via_startfile(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, app_mode="shell")
        result = mod.SystemTool().run("open notepad")
        assert result == "Opening notepad."
        assert rec.calls == [("startfile", "notepad.exe")]

    def test_raw_fallback_uses_shell_true(self, monkeypatch):
        # startfile fails on the raw value -> shell fallback must use shell=True.
        _, mod, rec = _build(
            monkeypatch, app_mode="shell", raise_startfile=True
        )
        result = mod._open_app("x & calc")
        assert result == "Opening x & calc."
        popen_calls = [c for c in rec.calls if c[0] == "popen"]
        assert len(popen_calls) == 1
        _, args, kwargs = popen_calls[0]
        assert args[0] == ["start", "", "x & calc"]
        assert kwargs.get("shell") is True

    def test_shell_used_only_after_startfile_fails(self, monkeypatch):
        _, mod, rec = _build(
            monkeypatch, app_mode="shell", raise_startfile=True
        )
        mod._open_app("x & calc")
        kinds = [c[0] for c in rec.calls]
        assert kinds == ["startfile", "popen"]

    def test_url_still_opens_in_browser(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, app_mode="shell")
        mod.SystemTool().run("open youtube.com")
        assert rec.web == ["https://youtube.com"]


# ── 4. Clipboard safety ───────────────────────────────────────────────────────

class _ClipRecorder:
    def __init__(self):
        self.reads = 0
        self.writes = []

    def get(self):
        self.reads += 1
        return "READ"

    def set(self, text):
        self.writes.append(text)
        return "WRITE"


def _build_clip(monkeypatch, mode):
    cfg, mod, _ = _build(monkeypatch, clipboard_mode=mode)
    cr = _ClipRecorder()
    monkeypatch.setattr(mod, "_get_clipboard", cr.get)
    monkeypatch.setattr(mod, "_set_clipboard", cr.set)
    tool = mod.SystemTool()
    tool.last_response = "hello"
    return mod, tool, cr


class TestClipboardBlocked:
    def test_default_mode_is_blocked(self, monkeypatch):
        cfg, _, _ = _build(monkeypatch)
        assert cfg.CLIPBOARD_MODE == "blocked"

    def test_read_and_write_refused(self, monkeypatch):
        _, tool, cr = _build_clip(monkeypatch, "blocked")
        assert "disabled" in tool.run("whats in my clipboard").lower()
        assert "disabled" in tool.run("copy that").lower()
        assert cr.reads == 0
        assert cr.writes == []


class TestClipboardRead:
    def test_read_allowed_write_refused(self, monkeypatch):
        _, tool, cr = _build_clip(monkeypatch, "read")
        assert tool.run("whats in my clipboard") == "READ"
        assert "disabled" in tool.run("copy that").lower()
        assert cr.reads == 1
        assert cr.writes == []


class TestClipboardWrite:
    def test_write_allowed_read_refused(self, monkeypatch):
        _, tool, cr = _build_clip(monkeypatch, "write")
        assert tool.run("copy that") == "WRITE"
        assert "disabled" in tool.run("whats in my clipboard").lower()
        assert cr.reads == 0
        assert cr.writes == ["hello"]


class TestClipboardFull:
    def test_read_and_write_allowed(self, monkeypatch):
        _, tool, cr = _build_clip(monkeypatch, "full")
        assert tool.run("whats in my clipboard") == "READ"
        assert tool.run("copy that") == "WRITE"
        assert cr.reads == 1
        assert cr.writes == ["hello"]


# ── 5. System actions (power / screen) ────────────────────────────────────────

class TestSystemActionsBlocked:
    def test_default_mode_is_blocked(self, monkeypatch):
        cfg, _, _ = _build(monkeypatch)
        assert cfg.SYSTEM_ACTIONS_MODE == "blocked"

    def test_shutdown_denied(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, actions_mode="blocked")
        assert "disabled" in mod.SystemTool().run("shut down").lower()
        assert rec.calls == []

    def test_lock_denied(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, actions_mode="blocked")
        assert "disabled" in mod.SystemTool().run("lock the screen").lower()
        assert rec.calls == []

    def test_sleep_denied(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, actions_mode="blocked")
        assert "disabled" in mod.SystemTool().run("go to sleep").lower()
        assert rec.calls == []


class TestSystemActionsSafe:
    def test_shutdown_denied(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, actions_mode="safe")
        assert "disabled" in mod.SystemTool().run("shut down").lower()
        assert rec.calls == []

    def test_restart_denied(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, actions_mode="safe")
        assert "disabled" in mod.SystemTool().run("restart").lower()
        assert rec.calls == []

    def test_lock_allowed(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, actions_mode="safe")
        assert mod.SystemTool().run("lock the screen") == "Screen locked."
        assert rec.calls and rec.calls[0][0] == "popen"

    def test_sleep_allowed(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, actions_mode="safe")
        assert mod.SystemTool().run("go to sleep") == "Going to sleep."
        assert rec.calls and rec.calls[0][0] == "popen"

    def test_cancel_shutdown_allowed(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, actions_mode="safe")
        assert mod.SystemTool().run("cancel shutdown") == "Shutdown cancelled."
        assert rec.calls and rec.calls[0][1][0] == "shutdown /a"


class TestSystemActionsFull:
    def test_shutdown_allowed(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, actions_mode="full")
        result = mod.SystemTool().run("shut down")
        assert "Shutting down" in result
        assert rec.calls and rec.calls[0][1][0] == "shutdown /s /t 30"
        assert rec.calls[0][2].get("shell") is True

    def test_restart_allowed(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, actions_mode="full")
        result = mod.SystemTool().run("restart")
        assert "Restarting" in result
        assert rec.calls and rec.calls[0][1][0] == "shutdown /r /t 30"


# ── 6. URL branch: only real http(s):// schemes are used verbatim ─────────────

class TestUrlScheme:
    def test_bare_http_filename_not_executed_as_file(self, monkeypatch):
        # "httpcalc.lnk" must NOT reach os.startfile; it becomes an https URL.
        _, mod, rec = _build(monkeypatch, app_mode="whitelist")
        mod.SystemTool().run("open httpcalc.lnk")
        assert all(c[0] != "startfile" for c in rec.calls)
        assert rec.web == ["https://httpcalc.lnk"]

    def test_http_url_used_verbatim(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, app_mode="whitelist")
        mod.SystemTool().run("open http://example.com")
        assert rec.web == ["http://example.com"]

    def test_https_url_used_verbatim(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, app_mode="whitelist")
        mod.SystemTool().run("open https://example.com")
        assert rec.web == ["https://example.com"]

    def test_bare_domain_gets_https_prefix(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, app_mode="whitelist")
        mod.SystemTool().run("open youtube.com")
        assert rec.web == ["https://youtube.com"]

    def test_www_host_gets_https_prefix(self, monkeypatch):
        _, mod, rec = _build(monkeypatch, app_mode="whitelist")
        mod.SystemTool().run("open www.example.com")
        assert rec.web == ["https://www.example.com"]

    def test_shell_mode_also_neutralizes_http_filename(self, monkeypatch):
        # Even in the opt-in shell mode, the URL branch must not exec http*.lnk.
        _, mod, rec = _build(monkeypatch, app_mode="shell")
        mod.SystemTool().run("open httpcalc.lnk")
        assert all(c[0] != "startfile" for c in rec.calls)
        assert rec.web == ["https://httpcalc.lnk"]


# ── 7. Config validation of unknown modes ─────────────────────────────────────

class TestConfigValidation:
    def test_invalid_app_mode_falls_back_to_blocked(self, monkeypatch):
        cfg, _, _ = _build(monkeypatch, app_mode="bogus")
        assert cfg.SYSTEM_APP_MODE == "blocked"

    def test_invalid_clipboard_mode_falls_back_to_blocked(self, monkeypatch):
        cfg, _, _ = _build(monkeypatch, clipboard_mode="bogus")
        assert cfg.CLIPBOARD_MODE == "blocked"

    def test_invalid_actions_mode_falls_back_to_blocked(self, monkeypatch):
        cfg, _, _ = _build(monkeypatch, actions_mode="bogus")
        assert cfg.SYSTEM_ACTIONS_MODE == "blocked"

    def test_valid_modes_are_preserved(self, monkeypatch):
        cfg, _, _ = _build(monkeypatch, app_mode="whitelist", clipboard_mode="full")
        assert cfg.SYSTEM_APP_MODE == "whitelist"
        assert cfg.CLIPBOARD_MODE == "full"