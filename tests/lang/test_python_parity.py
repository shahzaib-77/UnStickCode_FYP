"""Differential tests: UnStick programs must print exactly what CPython prints."""

from __future__ import annotations

import builtins
import contextlib
import io

import pytest

from unstickcode.lang import run_source

PROGRAMS = {
    "arithmetic": """
print(7 + 3, 7 - 3, 7 * 3, 7 / 2, 7 // 2, 7 % 3, -7 // 2, -7 % 3, 2 ** 10, 2 ** -1)
print(0.1 + 0.2, 1e3, 3.0 * 2, 10 / 4, abs(-3.5), round(2.675, 2), round(7.5))
print(1 + True, True + True, -2 ** 2, (-2) ** 2, 10 - 2 - 3, 2 ** 3 ** 2)
""",
    "strings": """
s = "Hello, World"
print(s[0], s[-1], s[1:5], s[::-1], s[::2], len(s), s.upper(), s.lower())
print(s.find("World"), s.count("l"), s.replace("World", "UnStick"), s.split(", "))
print("-".join(["a", "b", "c"]), "  pad  ".strip(), "abc".startswith("ab"), "abc".endswith("bc"))
print("42".isdigit(), "abc".isalpha(), "hello world".title(), "hello".capitalize(), "ab" * 3)
print("a" < "b", "apple" < "apricot", "Zebra" < "apple", "x" in "xyz", "q" not in "xyz")
print(str(12) + "!", int("  42 "), float("2.5"), ord("A"), chr(98))
""",
    "lists": """
a = [3, 1, 4, 1, 5, 9, 2, 6]
print(a, len(a), a[2], a[-2], a[1:4], a[:3], a[5:], a[::-1])
a.append(7)
a.insert(0, 10)
print(a, a.pop(), a.pop(0), a.index(4), a.count(1))
a.remove(1)
a.sort()
print(a, sorted([5, 2, 8]), max(a), min(a), sum(a))
b = a
b.append(100)
c = a.copy()
c.append(-1)
print(a, b, c, a == b, a == c)
grid = [[1, 2], [3, 4]]
grid[1][0] = 30
print(grid, grid[0][1], len(grid), [1, 2] + [3], [0] * 4, 4 in a, 99 in a)
nums = []
for i in range(5):
    nums.append(i * i)
print(nums, list(range(2, 10, 3)), list("abc"))
nums.reverse()
print(nums)
nums.extend([7, 8])
nums.clear()
print(nums)
""",
    "control_flow": """
for n in range(1, 16):
    if n % 15 == 0:
        print("FizzBuzz")
    elif n % 3 == 0:
        print("Fizz")
    elif n % 5 == 0:
        print("Buzz")
    else:
        print(n)
i = 0
while True:
    i += 1
    if i == 3:
        continue
    if i > 6:
        break
    print("i", i)
for x in [1, 2, 3]:
    for y in [1, 2, 3]:
        if y == 2:
            break
        print(x, y)
print(1 < 2 < 3, 3 > 2 > 2, 0 <= 5 < 10, not True, True and False, None or "default", 0 or [] or "x")
x = 5
if x > 3 and x < 10: print("in range")
""",
    "functions": """
def fact(n):
    if n <= 1:
        return 1
    return n * fact(n - 1)

def fib(n):
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)

def greet(name):
    print("Hello, " + name)

def swap_first_last(items):
    items[0], items[-1] = items[-1], items[0]

counter = 0
def bump():
    global counter
    counter += 1
    return counter

print(fact(10), fib(15), greet("Sara"))
data = [1, 2, 3]
swap_first_last(data)
print(data, bump(), bump(), counter)

def apply(f, value):
    return f(value)
print(apply(fact, 5), apply(len, "abc"))
""",
    "print_options": """
print("a", "b", "c", sep="-")
print("no newline", end="")
print(" continued")
for i in range(3):
    print(i, end=" ")
print()
print([1, "two", 3.0, True, None], "text", 3.0)
print(type(1), type(1.0), type("s"), type([]), type(None), type(True))
""",
    "parallel_assign": """
a, b = 1, 2
a, b = b, a
print(a, b)
x = y = 7
print(x, y)
t = [5, 4, 3, 2, 1]
for i in range(len(t)):
    for j in range(len(t) - 1 - i):
        if t[j] > t[j + 1]:
            t[j], t[j + 1] = t[j + 1], t[j]
print(t)
""",
    "input_program": """
name = input("Your name: ")
n = int(input("How many? "))
total = 0
for i in range(n):
    total += int(input())
print("Hi", name, "total =", total)
""",
}

INPUTS = {"input_program": ["Ali", "3", "10", "20", "30"]}


def cpython_output(source: str, inputs: list[str]) -> str:
    feed = iter(inputs)
    buffer = io.StringIO()

    def fake_input(prompt=""):
        buffer.write(str(prompt))
        return next(feed)

    with contextlib.redirect_stdout(buffer):
        exec(compile(source, "<program>", "exec"), {"__builtins__": builtins, "input": fake_input})
    return buffer.getvalue()


@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_matches_cpython(name):
    source = PROGRAMS[name]
    inputs = INPUTS.get(name, [])
    result = run_source(source, inputs=inputs)
    assert result.status == "ok", (result.diagnostics, result.error)
    assert result.stdout == cpython_output(source, inputs)
