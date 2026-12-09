# Software requirements specification

**Project:** UnStickCode – An Offline Desktop IDE for Guided Programming Learning
**Programme:** BS Software Engineering, batch 2023–2027
**Team:** Shaeel Shahid, Muhammad Shahzaib Wajid, Muhammad Amjad Aziz Shah
**Supervisor:** Naseer Ahmad

## 1. Purpose and scope

Beginner programmers often cannot tell *why* their code fails: error messages
and final outputs rarely show where the logic went wrong, so students guess or
copy solutions. UnStickCode is a Windows desktop learning environment that runs
entirely offline and helps students find and fix their own mistakes. It
combines:

* a custom compiler and virtual machine for UnStick, a documented
  Python-inspired teaching language ([language-spec.md](language-spec.md));
* a code editor and a visual debugger that shows variables, lists and call
  frames step by step;
* six structured modules with about 30 reviewed exercises, automatic tests,
  quizzes and locally stored progress;
* a small neural model, trained by the team, that classifies beginner
  mistakes and ranks reviewed hints, with low-confidence fallback;
* an offline push-to-talk English voice tutor with a bounded set of intents.

Full Python compatibility, cross-file imports, a hardened security sandbox and
unrestricted spoken conversation are out of scope.

## 2. Stakeholders

| Stakeholder | Needs |
|---|---|
| Beginner students | Understand errors, see program state, practise with feedback, learn at their own pace without internet. |
| Instructors / content reviewers | Reviewed lessons and hints, exercises with reliable tests, no answer leakage. |
| FYP team | Feasible scope on available Windows hardware, measurable evaluation. |
| Supervisor / examiners | Clear architecture, honest evaluation, documented limitations and licences. |

## 3. Functional requirements

| ID | Requirement | Implemented in |
|---|---|---|
| FR-1 | Compile UnStick source (variables, numbers, strings, arithmetic, comparisons, conditions, `for`/`while`, functions, recursion, lists, basic I/O) through lexer → parser → AST → semantic checks → bytecode. | `lang/lexer.py`, `parser.py`, `semantic.py`, `compiler.py` |
| FR-2 | Report syntax, indentation and semantic errors with line/column, a beginner-friendly message and a hint. | `lang/errors.py`, `parser.py`, `semantic.py` |
| FR-3 | Execute bytecode on a stack-based VM with step, recursion, output and memory limits and a Stop control. | `lang/vm.py`, `lang/limits.py` |
| FR-4 | Report runtime errors (type, index, name, division, recursion, conversion…) with location, traceback and hint. | `lang/vm.py`, `lang/builtins.py` |
| FR-5 | Debugger: breakpoints, step into/over/out, continue, run to cursor, step back through history, input while debugging. | `lang/debugger.py`, `ui/run_controller.py` |
| FR-6 | Visualize variables, call frames (including recursion), list contents with read/write highlighting, and output so far. | `ui/visualizer/` |
| FR-7 | Editor with tabs, project folder save/load, syntax highlighting, error markers, input/output console. | `ui/editor/`, `ui/panels/`, `ui/main_window.py` |
| FR-8 | Six learning modules with lessons, runnable examples and quizzes. | `curriculum/content/`, `ui/learn/` |
| FR-9 | About 30 exercises with visible and hidden test cases graded automatically. | `curriculum/grader.py`, `ui/learn/` |
| FR-10 | Store progress, attempts, drafts, quiz scores and hint usage locally (SQLite). | `storage/` |
| FR-11 | Classify the student's mistake into predefined categories using code features, failed tests, execution information and attempt history; fall back to general guidance when confidence is low. | `tutor/` |
| FR-12 | Rank reviewed candidate hints and reveal them progressively without exposing solutions. | `tutor/service.py` |
| FR-13 | Offline voice tutor: push-to-talk speech recognition, bounded intents (explain error, hint, explain concept/line, variable value, read lesson, quiz, answer, repeat, run, stop, help), spoken responses and short understanding checks. | `voice/` |
| FR-14 | Optional local LLM explanations behind a modular tutor interface (off by default). | `tutor/llm.py` |
| FR-15 | Packaged Windows installer and portable build; one-time download of speech assets where required. | `packaging/`, `tools/fetch_assets.py` |

## 4. Non-functional requirements

| ID | Requirement | Target |
|---|---|---|
| NFR-1 | Offline operation | All core features work with no network connection. |
| NFR-2 | Responsiveness | UI stays responsive while programs run (execution is sliced on a timer); Stop reacts within 100 ms. |
| NFR-3 | Execution guards | Default 10 M instructions, 1,000 frames, 200 k output characters, 1 M list items. |
| NFR-4 | Tutor latency | Diagnosis + hint ranking under 50 ms on a typical laptop. |
| NFR-5 | Voice latency | Transcription of a 3 s utterance under 2 s on a typical laptop. |
| NFR-6 | Footprint | Runs on Windows 10/11 x64 with 4 GB RAM; no GPU required. |
| NFR-7 | Usability | Consistent, accessible UI; dark and light themes; keyboard shortcuts for run/debug. |
| NFR-8 | Privacy | Student data stays on the computer in the user's AppData folder. |
| NFR-9 | Maintainability | Modules communicate through documented contracts ([architecture.md](architecture.md)); automated tests per module. |
| NFR-10 | Licensing | Third-party components and models are listed with licences before distribution. |

## 5. Acceptance criteria

1. Every curriculum reference solution passes all of its tests; every starter program fails at least one.
2. UnStick programs within the supported subset print exactly what CPython prints (differential tests).
3. The debugger stops on every statement when stepping, skips function bodies on step over, and shows return values.
4. The tutor model beats the rule-based baseline on macro-F1 on the held-out test split, and hints never reveal a solution line.
5. The packaged application starts, runs a program, grades an exercise and passes its self-test on Windows.
