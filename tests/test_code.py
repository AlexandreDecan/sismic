import functools
import re

import pytest

from sismic import code
from sismic.code.python import FrozenContext
from sismic.exceptions import CodeEvaluationError
from sismic.interpreter import Event, InternalEvent, Interpreter, MetaEvent
from sismic.io import import_from_yaml


def test_dummy_evaluator(mocker):
    interpreter = mocker.MagicMock(name="interpreter")
    evaluator = code.DummyEvaluator(interpreter=interpreter)

    assert evaluator._evaluate_code("blablabla") is True
    assert evaluator._evaluate_code("False") is True
    assert evaluator.context == {}

    assert evaluator._execute_code("blablabla") == []
    assert evaluator.context == {}


def test_frozen_context():
    context = {"a": 1, "b": 2}

    freeze = FrozenContext(context)
    assert len(freeze) == 2
    assert freeze.a == 1
    assert freeze.b == 2

    context["a"] = 2
    assert freeze.a == 1


class TestPythonEvaluator:
    @pytest.fixture
    def evaluator(self, mocker):
        context = {"x": 1, "y": 2, "z": 3}

        interpreter = mocker.MagicMock(name="Interpreter")
        interpreter.time = 0
        interpreter.queue = mocker.MagicMock(return_value=None)
        interpreter.statechart = mocker.MagicMock()
        interpreter.configuration = []

        return code.PythonEvaluator(interpreter, initial_context=context, precompile=False)

    @pytest.fixture
    def interpreter(self, evaluator):
        return evaluator._interpreter

    def test_condition(self, evaluator):
        assert evaluator._evaluate_code("True")
        assert not evaluator._evaluate_code("False")
        assert evaluator._evaluate_code("1 == 1")
        assert evaluator._evaluate_code("x == 1")
        with pytest.raises(CodeEvaluationError):
            evaluator._evaluate_code("a")

    def test_condition_on_event(self, evaluator):
        assert evaluator._evaluate_code(
            "event.data['a'] == 1",
            additional_context={"event": Event("test", a=1)},
        )
        assert evaluator._evaluate_code(
            "event.name == 'test'",
            additional_context={"event": Event("test")},
        )

        assert evaluator._evaluate_code("event", additional_context={"event": Event("a")}) is True
        assert evaluator._evaluate_code("not event", additional_context={"event": None}) is True

    def test_setdefault(self, evaluator):
        evaluator._execute_code("setdefault('x', 2)")
        assert evaluator.context["x"] == 1

        evaluator._execute_code("b = setdefault('a', 0)")
        assert evaluator.context["a"] == 0
        assert evaluator.context["b"] == 0

    def test_execution(self, evaluator):
        evaluator._execute_code("a = 1")
        assert evaluator.context["a"] == 1
        evaluator._execute_code("x = 2")
        assert evaluator.context["x"] == 2

    def test_invalid_condition(self, evaluator):
        with pytest.raises(CodeEvaluationError):
            evaluator._evaluate_code("x.y")

    def test_invalid_action(self, evaluator):
        with pytest.raises(CodeEvaluationError):
            evaluator._execute_code("x = x.y")

    def test_syntax_error_in_condition(self, evaluator):
        with pytest.raises(CodeEvaluationError, match=r"while evaluating 'x > \('"):
            evaluator._evaluate_code("x > (")

    def test_syntax_error_in_action(self, evaluator):
        with pytest.raises(CodeEvaluationError, match="while executing 'x = = 1'"):
            evaluator._execute_code("x = = 1")

    def test_send(self, evaluator):
        events = evaluator._execute_code("send('hello')")
        assert events == [InternalEvent("hello")]

    @pytest.mark.parametrize("function", ["send", "notify"])
    def test_reserved_name_as_event_parameter(self, evaluator, function):
        with pytest.raises(CodeEvaluationError, match="'data' is a reserved name"):
            evaluator._execute_code(f"{function}('hello', data=1)")

    def test_send_with_delay(self, evaluator):
        events = evaluator._execute_code("send('hello', delay=5)")
        event = events[0]
        assert event == Event("hello", delay=5)

    def test_notify(self, evaluator):
        events = evaluator._execute_code("notify('hello', x=1, y='world')")
        assert events == [MetaEvent("hello", x=1, y="world")]

    def test_no_event_raised_by_preamble(self, interpreter, evaluator):
        interpreter.statechart.preamble = "send('test')"
        with pytest.raises(CodeEvaluationError):
            evaluator.execute_statechart(interpreter.statechart)

    def test_add_variable_in_context(self, evaluator):
        evaluator._execute_code("a = 1\nassert a == 1", additional_context=evaluator.context)
        assert evaluator._evaluate_code("a == 1", additional_context={"a": 1})

    @pytest.mark.xfail(
        reason="http://stackoverflow.com/questions/32894942/listcomp-unable-to-access-locals-defined-in-code-called-by-exec-if-nested-in-fun and possibly fixed with https://bugs.python.org/issue3692",
    )
    def test_access_outer_scope(self, evaluator):
        evaluator._execute_code("d = [x for x in range(10) if x != a]", additional_context={"a": 1})


def test_syntax_error_in_guard_is_reported_as_code_evaluation_error():
    statechart = import_from_yaml(
        """
        statechart:
          name: syntax error in a guard
          root state:
            name: root
            initial: s1
            states:
              - name: s1
                transitions:
                  - event: go
                    guard: x > (
                    target: s2
              - name: s2
        """
    )
    # Without precompilation, the syntax error is reported when the guard is evaluated
    evaluator_klass = functools.partial(code.PythonEvaluator, precompile=False)
    interpreter = Interpreter(statechart, evaluator_klass=evaluator_klass)
    interpreter.queue("go")
    with pytest.raises(CodeEvaluationError, match=r"while evaluating 'x > \('"):
        interpreter.execute()


PRECOMPILATION_STATECHART = """
    statechart:
      name: precompilation
      preamble: {preamble}
      root state:
        name: root
        initial: s1
        states:
          - name: s1
            on entry: {on_entry}
            on exit: {on_exit}
            contract:
              - always: {invariant}
            transitions:
              - event: go
                guard: {guard}
                target: s2
                action: {action}
          - name: s2
    """
VALID_CODE = {
    "preamble": "x = 0",
    "on_entry": "x = 1",
    "on_exit": "x = 2",
    "invariant": "x >= 0",
    "guard": "x > 0",
    "action": "x = 3",
}


class TestPrecompilation:
    def statechart(self, **faulty_code):
        return import_from_yaml(PRECOMPILATION_STATECHART.format(**{**VALID_CODE, **faulty_code}))

    @pytest.mark.parametrize(
        "field, faulty_code",
        [
            ("preamble", "x = = 0"),
            ("on_entry", "x = = 1"),
            ("on_exit", "x = = 2"),
            ("invariant", "x >= ("),
            ("guard", "x > ("),
            ("action", "x = = 3"),
        ],
    )
    def test_syntax_errors_are_reported_when_the_interpreter_is_created(self, field, faulty_code):
        statechart = self.statechart(**{field: faulty_code})
        with pytest.raises(
            CodeEvaluationError, match=re.escape(f"while compiling '{faulty_code}'")
        ):
            Interpreter(statechart)

    def test_all_code_is_compiled_when_the_interpreter_is_created(self):
        interpreter = Interpreter(self.statechart())
        compiled_code = interpreter._evaluator._compiled_code
        assert set(compiled_code["eval"]) == {"x >= 0", "x > 0"}
        assert set(compiled_code["exec"]) == {"x = 0", "x = 1", "x = 2", "x = 3"}

    def test_same_code_as_condition_and_as_action_is_compiled_in_both_modes(self):
        interpreter = Interpreter(self.statechart(guard="x", action="x"))
        compiled_code = interpreter._evaluator._compiled_code
        assert "x" in compiled_code["eval"] and "x" in compiled_code["exec"]
