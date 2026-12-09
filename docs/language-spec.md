# UnStickCode language specification (v1)

UnStick is the small, Python-inspired teaching language that UnStickCode compiles
and runs with its own compiler and virtual machine. Programs look like Python, so
what students learn transfers directly, but the language is deliberately smaller
and its error messages are written for beginners. Full Python compatibility is
**not** a goal.

Source files use the extension `.usc` and are UTF-8 text. One file is compiled
at a time; there are no imports.

## 1. Lexical structure

| Element | Rules |
|---|---|
| Comments | `#` to end of line. |
| Identifiers | `[A-Za-z_][A-Za-z0-9_]*`, case-sensitive. |
| Integers | Decimal digits, e.g. `0`, `42`. Leading zeros are not allowed except `0`. |
| Floats | `3.14`, `.5`, `2.`, `1e3`, `2.5e-4`. |
| Strings | `'...'` or `"..."` on a single line. Escapes: `\n`, `\t`, `\\`, `\'`, `\"`. No triple quotes, no f-strings. |
| Indentation | Blocks are indented with spaces. A tab counts as 4 spaces. Indentation must be consistent inside a block. |
| Line joining | A newline inside `()` or `[]` does not end the statement. |

### Keywords

`and break continue def elif else False for global if in None not or pass return True while`

The following Python words are **reserved** and produce a friendly
"not supported in UnStick" error: `class import from try except finally with
lambda yield async await del assert raise is nonlocal as`.

## 2. Values and types

| Type | Examples | Notes |
|---|---|---|
| `int` | `0`, `-7`, `10**20` | Arbitrary size, capped by the memory guard (about 4000 digits). |
| `float` | `3.5`, `1e-3` | IEEE double, printed like Python (`0.1 + 0.2` → `0.30000000000000004`). |
| `str` | `'hi'`, `"it's"` | Immutable. Indexing and slicing return new strings. |
| `bool` | `True`, `False` | |
| `None` | `None` | Returned by functions without `return`. |
| `list` | `[1, 2, 3]`, `[]` | Mutable, heterogeneous. Shown as boxes in the visualizer. |
| `range` | `range(5)` | Lazy integer sequence used by `for`. |
| `function` | `def f(): ...` | User functions are values and can be passed around. |

Truthiness follows Python: `0`, `0.0`, `''`, `[]`, `None`, `False` and empty
ranges are false; everything else is true.

## 3. Expressions

Precedence from lowest to highest:

1. `or`
2. `and`
3. `not`
4. Comparisons `<  <=  >  >=  ==  !=  in  not in` (chainable: `0 <= i < n`)
5. `+  -`
6. `*  /  //  %`
7. Unary `+  -`
8. `**` (right-associative; `-2 ** 2` is `-4`)
9. Calls `f(x)`, indexing `a[i]`, slicing `a[i:j]` / `a[i:j:k]`, method calls `a.append(x)`

Semantics follow Python:

* `/` always produces a float, `//` floors, `%` takes the sign of the divisor.
* `+` adds numbers, concatenates two strings or two lists. Mixing `str` with a
  number raises a `TypeError` that explains `str()` / `int()`.
* `*` multiplies numbers or repeats a string/list by an int.
* `==`/`!=` compare any values; ordering comparisons need two numbers, two
  strings or two lists.
* `and`/`or` short-circuit and return one of their operands.
* Negative indexes count from the end. Out-of-range indexing raises `IndexError`.

## 4. Statements

```
x = expression            # assignment (creates or updates a variable)
a[i] = expression         # list element assignment
x, y = y, x               # parallel assignment (same number of names and values)
x += 1                    # also -=, *=, /=, //=, %=  (works on a[i] too)
expression                # e.g. a function call
if cond:                  # elif / else optional
while cond:
for name in iterable:     # iterable: list, str, range
def name(p1, p2):         # positional parameters only
return [expression]
break / continue / pass
global name1, name2       # inside a function: assign to module variables
```

A block is either an indented suite on the following lines or a single simple
statement on the same line after the colon (`if x: print(x)`).

### Scoping

Like Python: a name that is assigned anywhere inside a function (including
parameters and `for` targets) is **local** to that function, unless declared
with `global`. Reading a local before it is assigned raises
`UnboundLocalError`. Functions can read module-level variables and call
functions defined anywhere in the file.

## 5. Built-in functions

| Function | Behaviour |
|---|---|
| `print(*values, sep=' ', end='\n')` | Writes values (str() form) to the output. `sep`/`end` are the only keyword arguments in UnStick. |
| `input(prompt='')` | Prints the prompt and returns one line of input as a `str`. |
| `len(x)` | Length of a str, list or range. |
| `int(x)`, `float(x)`, `str(x)`, `bool(x)` | Conversions. `int('4.5')` raises `ValueError` with advice. |
| `abs(x)`, `round(x[, n])` | Numbers. |
| `min(...)`, `max(...)` | Either several arguments or one list/str/range. |
| `sum(list)` | Sum of numbers in a list or range. |
| `range(stop)`, `range(start, stop[, step])` | Integer ranges. |
| `list(iterable)`, `sorted(iterable)` | New lists. |
| `type(x)` | Returns the type, printed as `<class 'int'>`. |
| `chr(n)`, `ord(c)` | Character codes. |

### Methods

* **list**: `append(x)`, `extend(other)`, `insert(i, x)`, `pop([i])`,
  `remove(x)`, `index(x)`, `count(x)`, `reverse()`, `sort()`, `clear()`, `copy()`
* **str**: `upper()`, `lower()`, `strip()`, `lstrip()`, `rstrip()`, `split([sep])`,
  `join(list)`, `replace(old, new)`, `find(sub)`, `count(sub)`, `startswith(s)`,
  `endswith(s)`, `isdigit()`, `isalpha()`, `isupper()`, `islower()`, `isspace()`,
  `capitalize()`, `title()`

## 6. Execution guards

Programs run inside the UnStick virtual machine, never as native code. Every
run is limited by:

| Guard | Default | Error |
|---|---|---|
| Instructions executed | 10,000,000 (about 2 seconds) | `StepLimitError` – "probably an infinite loop" |
| Call depth (recursion) | 1,000 frames | `RecursionError` – "missing or unreachable base case?" |
| Output size | 200,000 characters | `OutputLimitError` |
| List / string length | 1,000,000 items | `MemoryLimitError` |
| Integer size | ~4,000 digits | `MemoryLimitError` |

The Stop button cancels a run at any time. The guards protect the IDE; they are
not a security sandbox.

## 7. Compile-time checks

Before running, the compiler reports:

* syntax and indentation errors with targeted messages (missing colon,
  unclosed bracket, `=` used instead of `==`, `else if`, `x++`, unsupported
  Python features, …);
* names that are never defined anywhere (with "did you mean" suggestions);
* calls to user functions with the wrong number of arguments;
* `return` outside a function, `break`/`continue` outside a loop.

Warnings (the program still runs): a variable that hides a built-in function
that is also called, code after `return`/`break`, `while True` without `break`,
a comparison used as a statement (`x == 1` alone), and a function name used
without calling it.

## 8. Differences from Python (summary)

No tuples, dictionaries, sets, classes, modules, exceptions, generators,
comprehensions, default/keyword arguments for user functions, string
formatting or `is`. Parallel assignment exists only in the explicit
`a, b = x, y` form. Everything that is supported behaves like Python 3.
