"""
Tests for core/tools/web_search.py — HTTP layer + DDG parsing.

Focus:
  * _ddg_search parses DuckDuckGo's HTML result markup into structured
    results (title / snippet / url / credible).
  * _ddg_search returns [] on a blocked / empty response (anomaly page or
    transport failure) instead of raising.
  * _http_get prefers curl_cffi (browser TLS impersonation) and returns the
    body on success.
  * _http_get transparently falls back to urllib when curl_cffi is missing
    or raises, and returns None when every path fails.

No test performs a real network call: the HTTP layer is mocked with canned
HTML / fake response objects. The module is loaded directly from its file
path with stubbed ``core.tools.base`` and ``config`` so importing it does
not pull in the whole tools registry (openai / PIL / etc.).
"""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

MODULE_PATH = (
    Path(__file__).resolve().parent.parent / "core" / "tools" / "web_search.py"
)


def _load_web_search_module():
    for name in ("core", "core.tools"):
        if name not in sys.modules:
            pkg = types.ModuleType(name)
            pkg.__path__ = []
            sys.modules[name] = pkg
    if "core.tools.base" not in sys.modules:
        base = types.ModuleType("core.tools.base")
        base.BaseTool = type("BaseTool", (), {})
        sys.modules["core.tools.base"] = base
    if "config" not in sys.modules:
        cfg = types.ModuleType("config")
        cfg.LANGUAGE_NAME = "English"
        sys.modules["config"] = cfg

    spec = importlib.util.spec_from_file_location(
        "core.tools.web_search", MODULE_PATH
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["core.tools.web_search"] = module
    spec.loader.exec_module(module)
    return module


ws = _load_web_search_module()


# ── Canned DuckDuckGo HTML (one credible + one non-credible result) ───────────

DDG_HTML = """
<div class="result results_links">
  <a class="result__a" href="https://coinmarketcap.com/currencies/bitcoin/">Bitcoin price</a>
  <a class="result__snippet" href="#">The live Bitcoin price today is $60,566.52 USD with a 24-hour trading volume.</a>
</div>
<div class="result results_links">
  <a class="result__a" href="https://random-blog.xyz/post">Random blog</a>
  <a class="result__snippet" href="#">Bitcoin is a decentralized digital currency without a central bank.</a>
</div>
"""

# Real DDG wraps result hrefs in a /l/?uddg= redirect. The existing parser
# keeps that wrapper (it only prepends https://), so such results are not
# flagged credible — this test documents that actual behaviour.
DDG_WRAPPED_HREF_HTML = (
    '<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2F'
    'coinmarketcap.com%2Fbitcoin%2F&amp;rut=abc">Wrapped</a>'
    '<a class="result__snippet" href="#">Wrapped snippet text here.</a>'
)

# Anomaly / challenge page: no result__snippet at all.
DDG_BLOCKED_HTML = "<html><body><h1>Anomaly</h1><p>challenge</p></body></html>"


class _FakeCurlResponse:
    def __init__(self, text, status_code=200):
        self.text = text
        self.status_code = status_code


class _FakeUrllibResponse:
    """Mimics the object returned by urllib.request.urlopen (context manager)."""

    def __init__(self, body_bytes):
        self._body = body_bytes

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, *args):
        return self._body


class TestDdgSearchParsing(unittest.TestCase):
    def test_parses_results(self):
        with mock.patch.object(ws, "_http_get", return_value=DDG_HTML):
            results = ws._ddg_search("bitcoin price")

        self.assertEqual(len(results), 2)
        first = results[0]
        self.assertIn("Bitcoin", first["title"])
        self.assertIn("$60,566.52", first["snippet"])
        # direct https href is kept as-is
        self.assertEqual(first["url"], "https://coinmarketcap.com/currencies/bitcoin/")
        self.assertTrue(first["credible"])
        # non-credible domain is flagged False
        self.assertFalse(results[1]["credible"])

    def test_wrapped_href_is_kept_and_not_credible(self):
        with mock.patch.object(ws, "_http_get", return_value=DDG_WRAPPED_HREF_HTML):
            results = ws._ddg_search("bitcoin")
        # scheme-relative wrapper gets https:// prepended, uddg= not unwrapped
        self.assertTrue(results[0]["url"].startswith("https://duckduckgo.com/l/?uddg="))
        self.assertFalse(results[0]["credible"])

    def test_strips_html_tags_from_snippet(self):
        html = (
            '<a class="result__a" href="https://x.com">T</a>'
            '<a class="result__snippet" href="#">Hello <b>bold</b> world</a>'
        )
        with mock.patch.object(ws, "_http_get", return_value=html):
            results = ws._ddg_search("q")
        self.assertEqual(results[0]["snippet"], "Hello bold world")

    def test_blocked_page_returns_empty(self):
        with mock.patch.object(ws, "_http_get", return_value=DDG_BLOCKED_HTML):
            results = ws._ddg_search("bitcoin price")
        self.assertEqual(results, [])

    def test_transport_failure_returns_empty(self):
        with mock.patch.object(ws, "_http_get", return_value=None):
            results = ws._ddg_search("bitcoin price")
        self.assertEqual(results, [])


class TestHttpGetCurlCffi(unittest.TestCase):
    def test_uses_curl_cffi_when_available(self):
        fake = _FakeCurlResponse("<html>ok</html>", 200)
        with mock.patch.object(ws, "_HAS_CURL_CFFI", True), \
             mock.patch.object(ws, "_curl_requests") as creq, \
             mock.patch.object(ws.urllib.request, "urlopen") as urlopen:
            creq.get.return_value = fake
            body = ws._http_get("https://example.com", 8)

        self.assertEqual(body, "<html>ok</html>")
        creq.get.assert_called_once()
        # impersonation must be requested
        _, kwargs = creq.get.call_args
        self.assertEqual(kwargs.get("impersonate"), ws._IMPERSONATE)
        # urllib must NOT be touched when curl_cffi succeeds
        urlopen.assert_not_called()

    def test_falls_back_to_urllib_when_curl_raises(self):
        with mock.patch.object(ws, "_HAS_CURL_CFFI", True), \
             mock.patch.object(ws, "_curl_requests") as creq, \
             mock.patch.object(ws.urllib.request, "urlopen") as urlopen:
            creq.get.side_effect = RuntimeError("boom")
            urlopen.return_value = _FakeUrllibResponse(b"<html>fallback</html>")
            body = ws._http_get("https://example.com", 8)

        self.assertEqual(body, "<html>fallback</html>")
        urlopen.assert_called_once()

    def test_falls_back_to_urllib_when_curl_missing(self):
        with mock.patch.object(ws, "_HAS_CURL_CFFI", False), \
             mock.patch.object(ws.urllib.request, "urlopen") as urlopen:
            urlopen.return_value = _FakeUrllibResponse(b"<html>urllib</html>")
            body = ws._http_get("https://example.com", 8)

        self.assertEqual(body, "<html>urllib</html>")
        urlopen.assert_called_once()

    def test_returns_none_when_everything_fails(self):
        with mock.patch.object(ws, "_HAS_CURL_CFFI", True), \
             mock.patch.object(ws, "_curl_requests") as creq, \
             mock.patch.object(ws.urllib.request, "urlopen") as urlopen:
            creq.get.side_effect = RuntimeError("boom")
            urlopen.side_effect = OSError("down")
            body = ws._http_get("https://example.com", 8)

        self.assertIsNone(body)

    def test_non_200_from_curl_falls_through(self):
        with mock.patch.object(ws, "_HAS_CURL_CFFI", True), \
             mock.patch.object(ws, "_curl_requests") as creq, \
             mock.patch.object(ws.urllib.request, "urlopen") as urlopen:
            creq.get.return_value = _FakeCurlResponse("", 429)
            urlopen.return_value = _FakeUrllibResponse(b"<html>ok</html>")
            body = ws._http_get("https://example.com", 8)

        self.assertEqual(body, "<html>ok</html>")
        urlopen.assert_called_once()


class TestCredible(unittest.TestCase):
    def test_credible_domain(self):
        self.assertTrue(ws._is_credible("https://www.reuters.com/bitcoin"))
        self.assertTrue(ws._is_credible("https://coinmarketcap.com/x"))

    def test_non_credible_domain(self):
        self.assertFalse(ws._is_credible("https://random-blog.xyz/post"))
        self.assertFalse(ws._is_credible("not a url"))

    def test_leading_w_domain_not_stripped(self):
        # Regression: lstrip("www.") stripped any leading w/. chars, turning
        # washingtonpost.com into ashingtonpost.com (non-credible). removeprefix
        # only removes a literal "www." prefix.
        self.assertTrue(ws._is_credible("https://www.washingtonpost.com/news"))
        self.assertTrue(ws._is_credible("https://washingtonpost.com/news"))


class TestSnippetsUseful(unittest.TestCase):
    def test_empty_is_not_useful(self):
        self.assertFalse(ws._snippets_are_useful([]))

    def test_enough_long_snippets(self):
        results = [
            {"snippet": " ".join(["word"] * 9), "credible": False}
            for _ in range(ws.MIN_GOOD_SNIPPETS)
        ]
        self.assertTrue(ws._snippets_are_useful(results))

    def test_two_credible_snippets(self):
        results = [
            {"snippet": " ".join(["word"] * 6), "credible": True}
            for _ in range(2)
        ]
        self.assertTrue(ws._snippets_are_useful(results))


if __name__ == "__main__":
    unittest.main()