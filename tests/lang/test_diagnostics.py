from __future__ import annotations

import pytest

from unstickcode.lang import Limits, compile_source, run_source

COMPILE_ERRORS = [
    ("x = 5\nif x > 3\n    print(x)\n", "syntax.missing_colon", 2),
    ("x = 5\nif x = 3:\n    print(x)\n", "syntax.assign_in_condition", 2),
    ("x = 1\nif x:\n    pass\nelse if x:\n    pass\n", "syntax.elseif", 4),
    ("print('hi'\nx = 5\n", "syntax.unclosed_bracket", 1),
    ("print('hi')\n)\n", "syntax.unmatched_bracket", 2),
    ("print([1, 2)\n", "syntax.unmatched_bracket", 1),
    ("print('hi)\n", "syntax.unterminated_string", 1),
    ("print(\u201chi\u201d)\n", "syntax.invalid_character", 1),
    ("for i in range(3):\nprint(i)\n", "indent.expected", 2),
    ("x = 1\n    y = 2\n", "indent.unexpected", 2),
    ("if True:\n        x = 1\n    y = 2\n", "indent.mismatch", 3),
    ("count = 0\nprint(cuont)\n", "semantic.undefined_name", 2),
    ("def add(a, b):\n    return a + b\nprint(add(1, 2, 3))\n", "semantic.wrong_arg_count", 3),
    ("print(len(1, 2))\n", "semantic.wrong_arg_count", 1),
    ("print 'hello'\n", "syntax.print_statement", 1),
    ("x = 1\nx++\n", "syntax.increment_operator", 2),
    ("x = 1\nprint(f'{x}')\n", "syntax.unsupported_feature", 2),
    ("return 5\n", "semantic.return_outside_function", 1),
    ("break\n", "semantic.break_outside_loop", 1),
    ("a = [1]\na.push(2)\n", "semantic.unknown_method", 2),
    ("d = {}\n", "syntax.unsupported_feature", 1),
    ("import math\n", "syntax.unsupported_feature", 1),
    ("5 = x\n", "syntax.invalid_target", 1),
    ("for = 3\n", "syntax.keyword_as_name", 1),
    ("x = \n", "syntax.missing_expression", 1),
    ("print(1 +)\n", "syntax.missing_expression", 1),
    ("def f(a, a):\n    return a\n", "semantic.duplicate_parameter", 1),
    ("def f(a=1):\n    return a\n", "syntax.unsupported_feature", 1),
    ("def outer():\n    def inner():\n        pass\n", "syntax.unsupported_feature", 2),
    ("x = 2y\n", "syntax.unexpected_token", 1),
    ("a, b = 1, 2, 3\n", "syntax.invalid_target", 1),
]


@pytest.mark.parametrize("source,code,line", COMPILE_ERRORS)
def test_compile_errors(source, code, line):
    result = compile_source(source)
    assert not result.ok
    first = result.errors[0]
    assert first.code == code, first
    assert first.line == line
    assert first.message


WARNINGS = [
    ("i = 0\nwhile i < 10:\n    print(i)\n", "warn.infinite_loop"),
    ("while True:\n    print(1)\n", "warn.infinite_loop"),
    ("sum = 0\nfor i in range(3):\n    sum += i\nprint(sum([1]))\n", "warn.shadow_builtin"),
    ("def avg(a, b):\n    print((a + b) / 2)\nx = avg(1, 2)\n", "warn.no_return_value"),
    ("def f():\n    return 1\n    print('never')\n", "warn.unreachable_code"),
    ("x = 1\nx == 2\n", "warn.useless_comparison"),
    ("def greet():\n    print('hi')\ngreet\n", "warn.function_not_called"),
    ("x = 1\nx + 1\n", "warn.unused_value"),
]


@pytest.mark.parametrize("source,code", WARNINGS)
def test_warnings(source, code):
    result = compile_source(source)
    assert result.ok
    assert code in {d.code for d in result.warnings}


def test_no_false_infinite_loop_warning():
    sources = [
        "i = 0\nwhile i < 10:\n    i += 1\n",
        "stack = [1, 2]\nwhile len(stack) > 0:\n    stack.pop()\n",
        "items = [1, 2]\nwhile items:\n    items.pop()\n",
        "n = 5\nwhile n > 0:\n    n = n - 1\n",
        "while True:\n    x = input()\n    if x == 'q':\n        break\n",
    ]
    for source in sources:
        result = compile_source(source)
        assert result.ok
        assert "warn.infinite_loop" not in {d.code for d in result.warnings}, source


RUNTIME_ERRORS = [
    ("age = input()\nprint(age + 1)\n", ["5"], "TypeError", "concat_str_int", 2),
    ("a = [1, 2, 3]\nfor i in range(len(a) + 1):\n    print(a[i])\n", [], "IndexError", "index_out_of_range", 3),
    ("x = 0\nprint(10 / x)\n", [], "ZeroDivisionError", "division_by_zero", 2),
    ("def f(n):\n    return f(n - 1)\nf(3)\n", [], "RecursionError", "max_depth", 2),
    ("x = int('4.5')\n", [], "ValueError", "bad_conversion", 1),
    ("count = 0\ndef inc():\n    count = count + 1\ninc()\n", [], "UnboundLocalError", "unbound_local", 3),
    ("a = [3, 1]\na = a.sort()\na.append(1)\n", [], "AttributeError", "none_value", 3),
    ("print(x)\nx = 5\n", [], "NameError", "undefined_name", 1),
    ("a = input()\nb = input()\n", ["1"], "InputError", "no_more_input", 2),
    ("s = 'abc'\ns[0] = 'x'\n", [], "TypeError", "immutable_str", 2),
    ("for x in 5:\n    pass\n", [], "TypeError", "not_iterable", 1),
    ("x = 5\nx(3)\n", [], "TypeError", "not_callable", 2),
    ("print('3' < 4)\n", [], "TypeError", "compare_mismatch", 1),
    ("items = []\nitems.pop()\n", [], "IndexError", "empty_sequence", 2),
    ("x = 2 ** 100000\n", [], "MemoryLimitError", "too_large", 1),
]


@pytest.mark.parametrize("source,inputs,kind,detail,line", RUNTIME_ERRORS)
def test_runtime_errors(source, inputs, kind, detail, line):
    result = run_source(source, inputs=inputs)
    assert result.error is not None, result
    assert result.error.kind == kind
    assert result.error.detail == detail
    assert result.error.line == line
    assert result.error.message


def test_step_limit_stops_infinite_loop():
    result = run_source("i = 0\nwhile i < 10:\n    print(i)\n", limits=Limits(max_steps=10_000))
    assert result.status == "limit_exceeded"
    assert result.error.kind in ("StepLimitError", "OutputLimitError")


def test_output_limit():
    result = run_source("while True:\n    print('x' * 100)\n", limits=Limits(max_output_chars=1000))
    assert result.status == "limit_exceeded"
    assert result.error.kind == "OutputLimitError"
    assert len(result.stdout) == 1000


def test_error_traceback_and_columns():
    source = "def f(items):\n    return items[5]\nf([1, 2])\n"
    result = run_source(source)
    err = result.error
    assert [t.function for t in err.traceback] == ["<module>", "f"]
    assert err.line == 2
    assert source.splitlines()[1][err.col:err.end_col] == "items[5]"


def test_printed_excludes_prompts_and_counts():
    result = run_source("x = input('Number: ')\nprint(int(x) * 2)\n", inputs=["21"])
    assert result.stdout == "Number: 42\n"
    assert result.printed == "42\n"
    assert result.inputs_consumed == 1
    assert result.globals == {"x": "21"}
    assert result.line_counts == {1: 1, 2: 1}
