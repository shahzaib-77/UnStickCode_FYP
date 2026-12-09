from __future__ import annotations

from unstickcode.lang import DebugSession, Interpreter


def drive(session: DebugSession) -> str:
    while session.advance(1000) == "running":
        pass
    return session.status


PROGRAM = """def square(n):
    result = n * n
    return result

total = 0
for i in range(3):
    total += square(i)
print(total)
"""


def lines_of(session: DebugSession, command: str, limit: int = 100) -> list[tuple[str, int]]:
    seen = []
    for _ in range(limit):
        getattr(session, command)()
        status = drive(session)
        snap = session.current
        seen.append((snap.event, snap.line))
        if status != "paused":
            break
    return seen


def test_step_into_visits_function_body_and_return_events():
    session = DebugSession(PROGRAM)
    seen = lines_of(session, "step_into")
    assert seen[0] == ("line", 1)
    assert ("call", 2) in seen
    assert ("return", 3) in seen
    assert seen[-1][0] == "finished"
    assert session.stdout == "5\n"


def test_step_over_skips_function_body():
    session = DebugSession(PROGRAM)
    seen = lines_of(session, "step_over")
    assert all(line not in (2, 3) for _event, line in seen)
    assert [line for event, line in seen if event == "line"] == [1, 5, 6, 7, 6, 7, 6, 7, 6, 8]


def test_step_out_returns_to_caller():
    session = DebugSession(PROGRAM, breakpoints=[2])
    session.run()
    assert drive(session) == "paused"
    assert session.current.line == 2
    assert session.current.event == "call"
    session.step_out()
    drive(session)
    assert session.current.event == "return"
    assert session.current.top.return_value.text == "0"
    session.step_out()
    drive(session)
    assert session.current.event == "line"
    assert session.current.line == 6
    assert len(session.current.frames) == 1


def test_breakpoints_and_continue():
    session = DebugSession(PROGRAM, breakpoints=[7])
    hits = 0
    session.run()
    while drive(session) == "paused":
        hits += 1
        assert session.current.line == 7
        session.continue_()
    assert hits == 3
    assert session.status == "finished"


def test_plain_run_ignores_breakpoints():
    session = DebugSession(PROGRAM, breakpoints=[7], record_history=False)
    session.run(stop_at_breakpoints=False)
    assert drive(session) == "finished"
    assert session.result().status == "ok"


def test_snapshot_contents_and_changes():
    source = "a = [1, 2, 3]\nb = a\ni = 1\na[i] = a[i + 1] * 10\nx = a[0]\n"
    session = DebugSession(source)
    snaps = []
    for _ in range(10):
        session.step_into()
        if drive(session) != "paused":
            snaps.append(session.current)
            break
        snaps.append(session.current)
    after_store = next(s for s in snaps if s.line == 5)
    frame = after_store.top
    names = [v.name for v in frame.variables]
    assert names == ["a", "b", "i"]
    a_ref = frame.variables[0].value.ref
    assert frame.variables[1].value.ref == a_ref  # aliasing is visible
    assert [item.text for item in after_store.heap[a_ref].items] == ["1", "30", "3"]
    modes = {(acc.index, acc.mode, acc.label) for acc in after_store.accesses}
    assert (2, "read", "i + 1") in modes
    assert (1, "write", "i") in modes
    final = snaps[-1]
    assert final.event == "finished"
    assert [v.name for v in final.top.variables if v.changed] == ["x"]


def test_input_waits_and_resumes():
    session = DebugSession("name = input('Name: ')\nprint('Hi ' + name)\n")
    session.run()
    assert drive(session) == "waiting_input"
    assert session.input_prompt == "Name: "
    assert session.drain_output() == "Name: "
    session.provide_input("Sara")
    assert drive(session) == "finished"
    assert session.drain_output() == "Hi Sara\n"


def test_input_while_stepping_keeps_step_mode():
    session = DebugSession("x = input()\ny = 2\n")
    session.step_into()
    drive(session)
    session.step_into()
    assert drive(session) == "waiting_input"
    session.provide_input("7")
    assert drive(session) == "paused"
    assert session.current.line == 2


def test_time_travel():
    session = DebugSession("a = 1\nb = 2\nc = 3\n")
    for _ in range(4):
        session.step_into()
        drive(session)
    assert session.current.event == "finished"
    count = len(session.history)
    assert session.is_live
    back = session.step_back()
    assert back.line == 3 and not session.is_live
    session.step_back()
    assert session.view.line == 2
    session.step_into()  # moves forward through history without executing
    assert session.view.line == 3
    assert len(session.history) == count
    assert session.go_to(0).line == 1
    session.go_live()
    assert session.is_live


def test_error_snapshot_and_stop():
    session = DebugSession("x = [1]\nprint(x[3])\n")
    session.run()
    assert drive(session) == "error"
    snap = session.current
    assert snap.event == "exception"
    assert snap.error.kind == "IndexError"
    looping = DebugSession("while True:\n    pass\n")
    looping.run()
    looping.advance(500)
    looping.stop()
    assert looping.status == "stopped"
    assert looping.result().status == "stopped"


def test_compile_error_session():
    session = DebugSession("if x\n")
    assert session.status == "compile_error"
    assert session.compile_result.errors


def test_recursion_frames():
    source = "def fact(n):\n    if n <= 1:\n        return 1\n    return n * fact(n - 1)\nprint(fact(4))\n"
    session = DebugSession(source, breakpoints=[3])
    session.run()
    drive(session)
    frames = session.current.frames
    assert [f.name for f in frames] == ["<module>", "fact", "fact", "fact", "fact"]
    assert [f.args_text for f in frames[1:]] == ["n=4", "n=3", "n=2", "n=1"]
    assert frames[1].line == 4


def test_interpreter_evaluate_and_call():
    interp = Interpreter()
    result = interp.run("def add(a, b):\n    return a + b\nitems = [1, 2]\n")
    assert result.ok
    value = interp.evaluate("add(2, 3)")
    assert value.ok and value.value == 5 and value.value_repr == "5"
    assert interp.evaluate("items + [3]").value == [1, 2, 3]
    called = interp.call("add", [[1], [2]])
    assert called.value == [1, 2]
    missing = interp.evaluate("nope(1)")
    assert missing.status == "compile_error"
    printed = Interpreter()
    printed.run("def show(x):\n    print('value', x)\n")
    out = printed.evaluate("show(4)")
    assert out.printed == "value 4\n" and out.value is None
