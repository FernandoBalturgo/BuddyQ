"""
Tools Registry - T:\\BuddyQ\\core\\tools\\__init__.py

Registers the tool set based on the feature toggles in config.py / .env.
A tool whose ENABLE_* flag is off is never instantiated, so its keywords
never match and its code path (network, screen capture, file writes) never
runs. Order matters: faster / more specific tools first, slowest last.

Heavy / optional dependencies (mss + Pillow for the vision tool) are imported
lazily, only when the corresponding toggle is on, so a vision-off install does
not need them at all.
"""

import config

from .datetime_tool import DateTimeTool
from .calculator_tool import CalculatorTool
from .timer_tool import TimerTool
from .notes_tool import NotesTool
from .weather_tool import WeatherTool
from .system_tool import SystemTool
from .web_search import WebSearchTool


def _build_tools():
    tools = []
    # In Discord mode the input is untrusted (anyone in the voice channel), and
    # the system / screen tools act on the HOST machine — disable them there.
    discord_mode = getattr(config, "DISCORD_ENABLED", False)
    if discord_mode:
        print("[CONFIG] Discord mode: system + vision tools disabled "
              "(untrusted input / host control).", flush=True)

    if config.ENABLE_DATETIME:
        tools.append(DateTimeTool())   # instant — no network
    if config.ENABLE_TIMER:
        tools.append(TimerTool())      # instant — no network (before calculator — "timer" must not match calc)
    if config.ENABLE_CALCULATOR:
        tools.append(CalculatorTool()) # instant — no network
    if config.ENABLE_NOTES:
        tools.append(NotesTool())      # instant — local file
    if config.ENABLE_WEATHER:
        tools.append(WeatherTool())    # fast — dedicated API, no scraping
    if config.ENABLE_SYSTEM and not discord_mode:
        tools.append(SystemTool())     # instant — OS calls
    if config.ENABLE_VISION and not discord_mode:
        try:
            from .screen_tool import ScreenTool  # imports mss + Pillow
            tools.append(ScreenTool())           # screenshot + vision model — slower
        except Exception as e:
            print(f"[CONFIG] WARNING: ENABLE_VISION is on but the screen tool could "
                  f"not load ({e}). Install mss + Pillow. Vision disabled.", flush=True)
    if config.ENABLE_WEB_SEARCH:
        tools.append(WebSearchTool())  # slowest — always last
    return tools


TOOLS = _build_tools()


def get_all_tools():
    return TOOLS


def find_tool(user_text: str):
    """
    Returns the first matching tool for the user's speech, or None.
    Order matters: faster/more specific tools earlier, slower ones later.
    """
    text_lower = user_text.lower()
    for tool in TOOLS:
        for kw in tool.keywords:
            if kw in text_lower:
                return tool
    return None