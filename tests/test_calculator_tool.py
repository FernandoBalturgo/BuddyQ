"""
Tests for core/tools/calculator_tool.py

Focus:
  * The AST-based _safe_eval still computes correct results for valid math.
  * Denial-of-service payloads (huge exponents, oversized input) are rejected
    quickly instead of exhausting CPU/memory.
  * Non-math / unsafe constructs (imports, attribute access, names, etc.) are
    rejected — there is no eval() sandbox to escape.
  * CalculatorTool.run() surfaces errors as strings and never raises.

The module is loaded directly from its file path with a stubbed
``core.tools.base`` package so the test does not import the whole tools
registry (which pulls in config / PIL / openai / etc.).
"""

import importlib.util
import sys
import time
import types
import unittest
from pathlib import Path

MODULE_PATH = (
    Path(__file__).resolve().parent.parent / "core" / "tools" / "calculator_tool.py"
)


def _load_calculator_module():
    for name in ("core", "core.tools"):
        if name not in sys.modules:
            pkg = types.ModuleType(name)
            pkg.__path__ = []
            sys.modules[name] = pkg
    if "core.tools.base" not in sys.modules:
        base = types.ModuleType("core.tools.base")
        base.BaseTool = type("BaseTool", (), {})
        sys.modules["core.tools.base"] = base

    spec = importlib.util.spec_from_file_location(
        "core.tools.calculator_tool", MODULE_PATH
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["core.tools.calculator_tool"] = module
    spec.loader.exec_module(module)
    return module


calc = _load_calculator_module()
_safe_eval = calc._safe_eval


class TestSafeEvalValid(unittest.TestCase):
    def test_basic_arithmetic(self):
        self.assertEqual(_safe_eval("2+3"), 5.0)
        self.assertEqual(_safe_eval("10-4"), 6.0)
        self.assertEqual(_safe_eval("6*7"), 42.0)
        self.assertEqual(_safe_eval("9/2"), 4.5)
        self.assertEqual(_safe_eval("7//2"), 3.0)
        self.assertEqual(_safe_eval("7%3"), 1.0)

    def test_operator_precedence(self):
        self.assertEqual(_safe_eval("2+3*4"), 14.0)
        self.assertEqual(_safe_eval("(2+3)*4"), 20.0)

    def test_unary_operators(self):
        self.assertEqual(_safe_eval("-5+3"), -2.0)
        self.assertEqual(_safe_eval("+5"), 5.0)
        self.assertEqual(_safe_eval("--5"), 5.0)

    def test_functions(self):
        self.assertEqual(_safe_eval("sqrt(144)"), 12.0)
        self.assertEqual(_safe_eval("abs(-3)"), 3.0)
        self.assertEqual(_safe_eval("min(3,7)"), 3.0)
        self.assertEqual(_safe_eval("max(3,7)"), 7.0)
        self.assertEqual(_safe_eval("floor(3.9)"), 3.0)
        self.assertEqual(_safe_eval("ceil(3.1)"), 4.0)
        self.assertAlmostEqual(_safe_eval("round(3.14159,2)"), 3.14)
        self.assertAlmostEqual(_safe_eval("log10(1000)"), 3.0)
        self.assertAlmostEqual(_safe_eval("log(e)"), 1.0)

    def test_constants(self):
        self.assertAlmostEqual(_safe_eval("pi"), 3.141592653589793)
        self.assertAlmostEqual(_safe_eval("e"), 2.718281828459045)

    def test_pow(self):
        self.assertEqual(_safe_eval("2**10"), 1024.0)
        self.assertEqual(_safe_eval("pow(2,10)"), 1024.0)

    def test_nested_expression(self):
        self.assertEqual(_safe_eval("sqrt(3**2 + 4**2)"), 5.0)

    def test_returns_float(self):
        self.assertIsInstance(_safe_eval("2+2"), float)


class TestSafeEvalDoS(unittest.TestCase):
    """Every payload must raise ValueError and return in well under a second."""

    def _assert_blocked_fast(self, expr):
        start = time.perf_counter()
        with self.assertRaises(ValueError):
            _safe_eval(expr)
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 1.0, f"{expr!r} took {elapsed:.3f}s")

    def test_tower_of_powers(self):
        self._assert_blocked_fast("9**9**9")
        self._assert_blocked_fast("2**2**2**2**2")

    def test_exponent_over_limit(self):
        self._assert_blocked_fast("2**1001")
        self._assert_blocked_fast("10**100000")

    def test_overflow_result(self):
        # 10**309 exceeds float range -> non-finite result is rejected.
        self._assert_blocked_fast("10**309")

    def test_oversized_expression(self):
        self._assert_blocked_fast("1+" * 500 + "1")
        self._assert_blocked_fast("9" * 300)

    def test_exponent_at_limit_is_allowed(self):
        # 2**1000 is finite as a float and at the exponent boundary.
        self.assertAlmostEqual(_safe_eval("2**1000"), 2.0 ** 1000)


class TestSafeEvalRejectsUnsafe(unittest.TestCase):
    def _assert_rejected(self, expr):
        with self.assertRaises(ValueError):
            _safe_eval(expr)

    def test_import_attempt(self):
        self._assert_rejected('__import__("os")')
        self._assert_rejected("os.system('ls')")

    def test_attribute_access(self):
        self._assert_rejected("(1).real")
        self._assert_rejected("pi.real")

    def test_unknown_name(self):
        self._assert_rejected("foo + 1")
        self._assert_rejected("x")

    def test_disallowed_nodes(self):
        self._assert_rejected("1 < 2")          # comparison
        self._assert_rejected("1 if 1 else 2")  # ternary
        self._assert_rejected("[1,2,3]")        # list literal
        self._assert_rejected("'abc'")          # string constant
        self._assert_rejected("lambda: 1")      # lambda

    def test_division_by_zero(self):
        self._assert_rejected("1/0")
        self._assert_rejected("1%0")

    def test_keyword_arguments_rejected(self):
        self._assert_rejected("round(3.14159, ndigits=2)")

    def test_syntax_error(self):
        self._assert_rejected("2 +")
        self._assert_rejected("")


class TestCalculatorToolRun(unittest.TestCase):
    def setUp(self):
        self.tool = calc.CalculatorTool()

    def test_arithmetic_query(self):
        out = self.tool.run("what is 2 plus 3")
        self.assertIn("5", out)

    def test_percentage_query(self):
        out = self.tool.run("what is 15 percent of 80")
        self.assertIn("12", out)

    def test_unit_conversion_query(self):
        out = self.tool.run("convert 5 miles to km")
        self.assertIn("8.04672", out)

    def test_dos_query_returns_error_string(self):
        # Must not raise or hang; returns a Calculation error string.
        out = self.tool.run("9**9**9")
        self.assertIsInstance(out, str)
        self.assertIn("error", out.lower())

    def test_unparseable_query(self):
        out = self.tool.run("what is the meaning of life")
        self.assertIsInstance(out, str)
        self.assertTrue(out)


if __name__ == "__main__":
    unittest.main()