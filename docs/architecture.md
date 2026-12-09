# UnStickCode architecture and module contracts

This document is the single source of truth for how the parts of UnStickCode fit
together. Each section lists the public API that other parts may rely on.
Internal helpers may change freely; the APIs below may only change together with
this document.

```
src/unstickcode/
  __init__.py, __main__.py, app.py   entry point: python -m unstickcode
  paths.py                           user data, bundled assets, model folders
  lang/        compiler + virtual machine + debugger      (owner: engine)
  curriculum/  modules, lessons, exercises, quizzes, grader (owner: curriculum)
  storage/     SQLite progress store                      (owner: curriculum)
  tutor/       mistake classifier, hint ranking, LLM port (owner: tutor)
  voice/       offline speech-to-text, text-to-speech, intents (owner: voice)
  ui/          PySide6 desktop IDE                        (owners: ui-shell, ui-visualizer, ui-learn)
tools/         dataset generation, training, evaluation, asset download
data/          versioned tutoring dataset + evaluation outputs
packaging/     PyInstaller spec, Inno Setup installer, icons
tests/         pytest suites mirroring the package layout
docs/          language spec, architecture, user guide, reports
```

Runtime dependencies: PySide6, NumPy, Markdown, Vosk, sounddevice, pyttsx3
(Windows SAPI fallback). Training additionally uses PyTorch (CPU). Everything
runs offline; no hosted API is required.

---

## 1. Language engine – `unstickcode.lang`

Language reference: [language-spec.md](language-spec.md).

Pipeline: `lexer → parser (AST) → semantic checks → bytecode compiler → VM`.

```python
from unstickcode.lang import (
    compile_source, CompileResult, Program,
    run_source, RunResult, Limits,
    Interpreter, CallResult,
    DebugSession,
    Diagnostic, RuntimeErrorInfo, TraceEntry,          # lang/errors.py
    Snapshot, FrameView, VarView, ValueView, HeapObject, Access,  # lang/snapshot.py
    highlight_line, HighlightToken,
    KEYWORDS, BUILTIN_FUNCTIONS, LIST_METHODS, STRING_METHODS,
)
```

### Compiling

`compile_source(source: str) -> CompileResult`

* `ok: bool` – no errors
* `program: Program | None`
* `diagnostics: list[Diagnostic]` – errors then warnings, sorted by line
* `errors`, `warnings` – filtered views

`Diagnostic(severity, code, message, line, col, end_line, end_col, hint)`;
`severity` is `"error" | "warning" | "info"`, lines are 1-based, columns 0-based.
`kind` property gives the student-facing name (`SyntaxError`, `IndentationError`,
`NameError`, `TypeError`, `Warning`).

Stable diagnostic codes:

| Code | Meaning |
|---|---|
| `syntax.missing_colon` | `if x > 3` without `:` |
| `syntax.unclosed_bracket` / `syntax.unmatched_bracket` | `(`/`[` never closed, or stray `)`/`]` |
| `syntax.unterminated_string` | missing closing quote |
| `syntax.invalid_character` | e.g. smart quotes `“` or `$` |
| `syntax.assign_in_condition` | `if x = 5:` |
| `syntax.invalid_target` | `5 = x`, `f() = 3` |
| `syntax.missing_expression` | `x = ` or `print(1 +)` |
| `syntax.keyword_as_name` | `for = 3` |
| `syntax.elseif` | `else if` |
| `syntax.print_statement` | `print "hi"` |
| `syntax.increment_operator` | `x++` |
| `syntax.unsupported_feature` | `class`, `import`, `try`, `{}`, `lambda`, f-strings, … |
| `syntax.unexpected_token` | anything else |
| `indent.unexpected` / `indent.expected` / `indent.mismatch` | indentation problems |
| `semantic.undefined_name` | a name never defined anywhere (with suggestion) |
| `semantic.wrong_arg_count` | call to a user function with the wrong number of args |
| `semantic.unknown_method` | a method name that no UnStick type has (`items.push(x)`) |
| `semantic.return_outside_function`, `semantic.break_outside_loop`, `semantic.continue_outside_loop` | |
| `semantic.duplicate_parameter`, `semantic.global_misuse` | |
| `warn.shadow_builtin`, `warn.unreachable_code`, `warn.infinite_loop`, `warn.useless_comparison`, `warn.function_not_called`, `warn.unused_value`, `warn.no_return_value` | warnings |

### Running headless

```python
run_source(source: str, inputs: list[str] | None = None, limits: Limits | None = None) -> RunResult

@dataclass
class Limits:
    max_steps: int = 10_000_000       # VM instructions (about 2 s)
    max_depth: int = 1000             # call frames
    max_output_chars: int = 200_000
    max_collection_len: int = 1_000_000
    max_int_digits: int = 4000

@dataclass
class RunResult:
    status: str            # "ok" | "compile_error" | "runtime_error" | "limit_exceeded" | "input_exhausted" | "stopped"
    stdout: str            # everything the console shows: print() output and input() prompts
    printed: str           # only print() output (input prompts excluded) – used by the grader
    diagnostics: list[Diagnostic]
    error: RuntimeErrorInfo | None     # None for "ok" and "compile_error"
    steps: int                         # instructions executed
    statements: int                    # statements executed
    max_depth: int                     # deepest call depth reached (0 = only top level)
    line_counts: dict[int, int]        # how many times each line started executing
    inputs_consumed: int
    elapsed_ms: float
    globals: dict[str, object]         # final module variables as Python values (lists -> list)
    ok: bool  (property)
```

`inputs` feeds `input()` one line at a time. If the program asks for more input
than provided, status is `"input_exhausted"` and `error.kind == "InputError"`.

`RuntimeErrorInfo(kind, message, line, col, end_col, detail, hint, traceback)` –
`kind` is a Python-style name (`NameError`, `TypeError`, `IndexError`,
`ZeroDivisionError`, `ValueError`, `RecursionError`, `AttributeError`,
`UnboundLocalError`) or a guard (`StepLimitError`, `OutputLimitError`,
`MemoryLimitError`, `InputError`, `StoppedError`). `detail` is a stable tag, e.g.
`concat_str_int`, `unsupported_operand`, `compare_mismatch`, `not_callable`,
`not_subscriptable`, `index_not_int`, `index_out_of_range`, `arg_count`,
`bad_conversion`, `unknown_method`, `undefined_name`, `unbound_local`,
`division_by_zero`, `max_depth`, `max_steps`, `max_output`, `too_large`,
`no_more_input`, `stopped`.

### Interpreter (stateful; used by the grader and the console REPL)

```python
interp = Interpreter(limits: Limits | None = None)
interp.run(source: str, inputs: list[str] | None = None) -> RunResult   # keeps module globals
interp.call(function_name: str, args: list, inputs=None) -> CallResult  # args are Python values
interp.evaluate(expression: str, inputs=None) -> CallResult             # e.g. "add(2, 3)" or "nums"

@dataclass
class CallResult:
    status: str           # same values as RunResult.status
    value: object         # Python value (UnStick lists become Python lists)
    value_repr: str       # UnStick repr, e.g. "[1, 2]" or "'hi'"
    stdout: str           # output produced during this call (prompts included)
    printed: str          # print() output only
    error: RuntimeErrorInfo | None
    diagnostics: list[Diagnostic]
    steps: int
```

### Debugging and visualization

```python
session = DebugSession(source: str, *, inputs=None, limits=None,
                       breakpoints: Iterable[int] = (), record_history: bool = True,
                       max_history: int = 5000)
session.compile_result -> CompileResult   # check .ok before using the session
session.status -> str   # "ready" | "running" | "paused" | "waiting_input" | "finished" | "error" | "stopped" | "compile_error"

# commands: choose how far to run, then call advance() until status != "running"
session.run(stop_at_breakpoints: bool = True)
session.step_into(); session.step_over(); session.step_out()
session.run_to_line(line: int)
session.pause()                       # stop at the next statement
session.advance(budget: int = 20_000) -> str   # runs at most `budget` instructions, returns status
session.set_breakpoints(lines: Iterable[int])
session.provide_input(text: str)      # when status == "waiting_input"; then advance() again
session.input_prompt -> str | None
session.stop()

# output
session.stdout -> str                 # full program output so far (prompts included, typed input excluded)
session.drain_output() -> str         # new output since the previous call

# state
session.current -> Snapshot | None    # live position (None until started)
session.history -> list[Snapshot]     # every statement boundary while record_history=True
session.error -> RuntimeErrorInfo | None
session.result() -> RunResult         # summary once finished / error / stopped
session.steps, session.statements

# time travel over recorded history (read-only)
session.view -> Snapshot | None       # snapshot currently shown
session.view_index -> int
session.is_live -> bool               # view is the live position
session.step_back() -> Snapshot | None
session.go_to(index: int) -> Snapshot | None
session.go_live() -> Snapshot | None
```

While the view is in the past, `step_into()/step_over()/step_out()` move the view
forward through history; once it reaches the live position they execute code
again. `run()` from the past jumps to the live position first.

Snapshots (`lang/snapshot.py`) are immutable plain data: frames bottom→top
with variables in definition order, `changed` flags, heap lists, list `accesses`
(read/write/iter with the source text of the index, e.g. `j+1`), the event
(`start`, `line`, `call`, `return`, `exception`, `finished`), the `line` about to
run and the `prev_line` that just ran.

### Highlighting and completion helpers

`highlight_line(text: str) -> list[HighlightToken(start, length, kind)]` – tolerant
single-line tokenizer for the editor. `kind` ∈ `keyword, builtin, function,
string, number, constant, comment, operator, bracket, name, error`.
`KEYWORDS`, `BUILTIN_FUNCTIONS`, `LIST_METHODS`, `STRING_METHODS` are tuples of
names for autocompletion.

---

## 2. Curriculum – `unstickcode.curriculum`

Content lives in `src/unstickcode/curriculum/content/`:

```
course.json                         {"modules": ["m1-expressions", ...]}
modules/<module-id>/module.json     {id, number, title, summary, lessons: [...], exercises: [...], quiz}
modules/<module-id>/lessons/<lesson-id>.md
modules/<module-id>/exercises/<exercise-id>.json
modules/<module-id>/quiz.json
```

Six modules: 1 Expressions & variables, 2 Conditions, 3 Loops, 4 Functions &
recursion, 5 Lists, 6 Debugging. About 30 exercises in total (5 per module).

```python
from unstickcode.curriculum import (load_course, Course, Module, Lesson, CodeExample,
    Exercise, TestCase, Hint, Quiz, QuizQuestion, grade_exercise, GradeResult, TestResult)

course = load_course()               # bundled content, cached
course.modules: list[Module]
course.module(id) / course.lesson(id) / course.exercise(id) / course.quiz(id)
course.all_exercises() -> list[Exercise]

Module(id, number, title, summary, lessons: list[Lesson], exercises: list[Exercise], quiz: Quiz | None)
Lesson(id, module_id, title, minutes, markdown, examples: list[CodeExample])
CodeExample(id, title, code)          # fenced ```usc blocks in lessons; runnable / visualizable
Exercise(id, module_id, title, difficulty, concepts, description_md, starter_code, solution,
         tests: list[TestCase], hints: list[Hint], expected_mistakes: list[str])
TestCase(id, kind, description, inputs, expected_output, call, expected_value, hidden)
         # kind "io": feed inputs, compare normalized stdout with expected_output
         # kind "call": run the program, then evaluate `call` (e.g. "add(2, 3)") and compare
         #              with expected_value; optional expected_output checks printed text
Hint(id, level, text, categories)     # level 1 = nudge, 2 = specific, 3 = almost there (never the full answer)
Quiz(id, module_id, title, questions: list[QuizQuestion])
QuizQuestion(id, kind, prompt, code, options, answer_index, explanation)   # kind "mcq" | "predict_output"

grade_exercise(exercise, source, limits=None) -> GradeResult
GradeResult(passed, compiled, diagnostics, results: list[TestResult], passed_count, total_count,
            first_failure: TestResult | None, runtime_error: RuntimeErrorInfo | None, hit_limit)
TestResult(test, passed, status, expected, actual, stdout, error, steps)
           # status "pass" | "fail" | "error" | "limit" | "compile_error"
```

Output comparison uses `printed` (so students may word their `input()` prompts
freely) and ignores trailing whitespace on each line and trailing blank lines.

## 3. Progress storage – `unstickcode.storage`

```python
from unstickcode.storage import ProgressStore, Attempt
store = ProgressStore(path: Path | None = None)   # default paths.db_path(); ":memory:" for tests
store.record_attempt(exercise_id, code, passed, tests_passed, tests_total,
                     error_kind=None, mistake_category=None, confidence=None) -> int
store.attempts(exercise_id, limit=20) -> list[Attempt]          # newest first
store.exercise_status(exercise_id) -> "not_started" | "attempted" | "passed"
store.save_draft(exercise_id, code); store.load_draft(exercise_id) -> str | None
store.mark_lesson_complete(lesson_id); store.is_lesson_complete(lesson_id) -> bool
store.record_quiz(quiz_id, score, total); store.best_quiz_score(quiz_id) -> tuple[int, int] | None
store.record_hint(exercise_id, hint_id, level); store.hints_used(exercise_id) -> list[str]
store.mistake_profile() -> dict[str, int]                        # category -> count
store.summary() -> dict      # totals for the progress dashboard
store.get_setting(key, default=None); store.set_setting(key, value)
```

## 4. Tutor – `unstickcode.tutor`

Mistake categories (ids are stable; labels are shown to students):

| id | label |
|---|---|
| `syntax_structure` | Syntax structure (colons, brackets, quotes) |
| `indentation` | Indentation |
| `undefined_name` | Name not defined / typo |
| `type_conversion` | Mixing text and numbers |
| `off_by_one` | Off-by-one boundary |
| `index_out_of_range` | List index out of range |
| `infinite_loop` | Loop never stops |
| `missing_return` | Function does not return the result |
| `wrong_condition` | Wrong condition or comparison |
| `recursion_base_case` | Recursion base case |
| `accumulator_init` | Accumulator / counter setup |
| `output_format` | Output format differs |

```python
from unstickcode.tutor import TutorService, TutorContext, Diagnosis, HintSuggestion, CATEGORIES

ctx = TutorContext(source: str, exercise: Exercise | None = None,
                   compile_result: CompileResult | None = None,
                   run_result: RunResult | None = None, grade: GradeResult | None = None,
                   attempts: list[Attempt] = [], hints_shown: list[str] = [],
                   cursor_line: int | None = None, snapshot: Snapshot | None = None)
tutor = TutorService()            # loads the trained NumPy weights shipped in tutor/assets/
tutor.diagnose(ctx) -> Diagnosis
    Diagnosis(category, label, confidence, low_confidence: bool, probabilities: dict[str, float],
              summary: str, explanation_md: str, evidence: list[str], line: int | None)
tutor.rank_hints(ctx, diagnosis=None, k=3) -> list[HintSuggestion]
    HintSuggestion(id, level, text, score, source)   # source "exercise" | "category" | "general"
tutor.next_hint(ctx) -> HintSuggestion | None        # progressive, never repeats a shown hint
tutor.explain_error(ctx) -> str                      # markdown, beginner friendly
tutor.explain_line(ctx, line: int) -> str            # what this line does (rule-based, from the AST)
tutor.llm -> LLMBackend | None                        # optional local LLM (Ollama / OpenAI-compatible), off by default
```

Low-confidence predictions (below the calibrated threshold) return general
guidance instead of a specific diagnosis.

## 5. Voice tutor – `unstickcode.voice`

```python
from unstickcode.voice import (VoiceTutor, VoiceContext, VoiceResponse, IntentMatcher, IntentMatch,
                               create_stt, create_tts, PushToTalkRecorder, SpeechStatus)

recorder = PushToTalkRecorder(samplerate=16000); recorder.start(); pcm: bytes = recorder.stop()
stt = create_stt() -> SpeechToText | None          # Vosk; None if no model is installed
stt.transcribe(pcm: bytes, samplerate: int = 16000) -> str
tts = create_tts(engine="auto") -> TextToSpeech     # Piper voice -> Windows SAPI -> silent
tts.speak(text); tts.stop(); tts.is_speaking() -> bool
IntentMatcher().match(text) -> IntentMatch(intent, confidence, slots)
VoiceTutor(tutor_service, course).respond(match, ctx: VoiceContext) -> VoiceResponse(text, speak, action, payload)
voice.status() -> SpeechStatus(stt_ready, tts_engine, missing_assets: list[str])
```

The UI talks to one Qt-free facade that runs slow work on background threads and
reports back through callbacks (the UI marshals them to the GUI thread):

```python
from unstickcode.voice import VoiceService
voice = VoiceService(tutor_service=None, course=None, tts_engine="auto", tts_voice=None)
voice.status() -> SpeechStatus
voice.start_listening(level_cb: Callable[[float], None] | None = None)   # push-to-talk pressed
voice.stop_listening(ctx: VoiceContext, on_result: Callable[[str, VoiceResponse], None],
                     on_error: Callable[[str], None])                    # released: STT -> intent -> response
voice.ask_text(text: str, ctx: VoiceContext) -> VoiceResponse            # typed question, same pipeline
voice.speak(text: str); voice.stop_speaking(); voice.is_speaking() -> bool
voice.download_assets(on_progress: Callable[[str, float], None], on_done: Callable[[bool, str], None])
```

Intents (bounded set): `explain_error`, `give_hint`, `explain_concept`,
`explain_line`, `variable_value`, `read_lesson`, `quiz_me`, `answer`, `repeat`,
`run_code`, `stop_speaking`, `help`. Responses are contextual templates filled
from `VoiceContext` (current lesson, exercise, diagnosis, snapshot, cursor
line). `VoiceResponse.action` asks the UI to do something (`run_code`,
`show_hint`, `open_lesson`, `highlight_line`).

## 6. Desktop UI – `unstickcode.ui`

Entry: `unstickcode.app:main()` → `unstickcode.ui.app.run_app(argv)`.

Layout (VS Code / JetBrains-like): activity bar (left) → side bar (Explorer,
Learn) → editor tabs (centre) → right tool window (Visualizer, Tutor) → bottom
tool window (Console, Problems, Tests) → status bar. Toolbar: Run, Debug,
Step Over, Step Into, Step Out, Step Back, Continue, Stop, speed slider.

Shared building blocks (owner: ui-shell):

* `ui/theme/palette.py` – colour + typography tokens (`current_palette()`).
* `ui/theme/style.py` – `apply_theme(app, palette)` builds the global QSS.
  Widgets opt into variants with dynamic properties:
  `button.setProperty("variant", "primary" | "ghost" | "danger" | "subtle")`,
  `label.setProperty("role", "title" | "heading" | "muted" | "caption" | "badge")`,
  `frame.setProperty("card", True)`.
* `ui/theme/icons.py` – `icon(name, color=None, size=18) -> QIcon` from the bundled
  SVG set in `ui/assets/icons/` (Lucide, ISC licence).
* `ui/theme/fonts.py` – loads bundled Inter + JetBrains Mono; `ui_font(size)`, `code_font(size)`.
* `ui/settings.py` – `AppSettings` (typed wrapper over QSettings).
* `ui/signals.py` – `ThemeBus` singleton with `themeChanged(Palette)` signal.

Panels contributed by other owners (constructed by `MainWindow`):

| Class | Owner | Contract |
|---|---|---|
| `ui.visualizer.VisualizerPanel(QWidget)` | ui-visualizer | `set_snapshot(snapshot: Snapshot | None, stdout: str = "")`, `set_history(count: int, index: int)`, `clear()`; signals `historyIndexRequested(int)`, `frameSelected(int)`, `lineHovered(int)` |
| `ui.learn.LearnSidebar(QWidget)` | ui-learn | ctor `(course, store)`; `refresh()`; signals `openLesson(str)`, `openExercise(str)`, `openQuiz(str)`, `openProgress()` |
| `ui.learn.LessonView(QWidget)` | ui-learn | ctor `(lesson, course, store)`; signals `tryExample(str code, str title)`, `visualizeExample(str code, str title)`, `openExercise(str)`, `completed(str)` |
| `ui.learn.ExerciseBrief(QWidget)` | ui-learn | ctor `(exercise, store)`; shown above the editor of an exercise tab; signals `checkRequested()`, `resetRequested()`, `hintRequested()` |
| `ui.learn.TestsPanel(QWidget)` | ui-learn | `show_grade(grade: GradeResult)`, `clear()`; signal `debugTestRequested(object test_case)` |
| `ui.learn.QuizView(QWidget)` | ui-learn | ctor `(quiz, store)`; signal `finished(str quiz_id, int score, int total)` |
| `ui.learn.ProgressView(QWidget)` | ui-learn | ctor `(course, store)`; `refresh()`; signal `openExercise(str)` |
| `ui.tutor.TutorPanel(QWidget)` | ui-learn | ctor `(tutor_service, voice, course, store)`; `set_context_provider(fn -> TutorContext)`, `on_grade(grade)`, `on_run_finished(result)`, `on_compile_errors(diags)`; signal `actionRequested(str action, dict payload)` |
| `ui.tutor.VoiceSettingsPage(QWidget)` | ui-learn | page inside the Settings dialog; `load(settings)`, `save(settings)` |

---

## 7. Packaging

* `packaging/unstickcode.spec` – PyInstaller one-folder build of `UnStickCode.exe`.
* `packaging/installer.iss` – Inno Setup installer (`UnStickCode-Setup-<version>.exe`).
* `tools/fetch_assets.py` – downloads the Vosk English model and the Piper
  voice/runtime into `models/` (git-ignored) before packaging.
* `.github/workflows/ci.yml` – tests on Ubuntu and Windows.
* `.github/workflows/windows-build.yml` – builds the installer and a portable
  zip, uploads them as artifacts, and attaches them to GitHub Releases for tags.
* `UnStickCode.exe --selftest` – headless smoke test used by CI.
