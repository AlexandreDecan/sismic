import math

import pytest

from sismic.exceptions import InvariantError, PostconditionError, PreconditionError
from sismic.interpreter import Interpreter
from sismic.io import import_from_yaml
from sismic.model import StateMixin, Transition


def test_no_error(elevator):
    elevator.queue("floorSelected", floor=4)
    elevator.execute()

    assert not elevator.final


def test_state_precondition(elevator):
    elevator.statechart.state_for("movingUp").preconditions.append("False")
    elevator.queue("floorSelected", floor=4)

    with pytest.raises(PreconditionError) as e:
        elevator.execute()

    assert isinstance(e.value.obj, StateMixin)


def test_state_postcondition(elevator):
    elevator.statechart.state_for("movingUp").postconditions.append("False")
    elevator.queue("floorSelected", floor=4)

    with pytest.raises(PostconditionError) as e:
        elevator.execute()

    assert isinstance(e.value.obj, StateMixin)


def test_state_invariant(elevator):
    elevator.statechart.state_for("movingUp").invariants.append("False")
    elevator.queue("floorSelected", floor=4)

    with pytest.raises(InvariantError) as e:
        elevator.execute()

    assert isinstance(e.value.obj, StateMixin)


def test_transition_precondition(elevator):
    transitions = elevator.statechart.transitions_from("floorSelecting")
    transitions[0].preconditions.append("False")
    elevator.queue("floorSelected", floor=4)

    with pytest.raises(PreconditionError) as e:
        elevator.execute()

    assert isinstance(e.value.obj, Transition)


def test_transition_postcondition(elevator):
    transitions = elevator.statechart.transitions_from("floorSelecting")
    transitions[0].postconditions.append("False")
    elevator.queue("floorSelected", floor=4)

    with pytest.raises(PostconditionError) as e:
        elevator.execute()

    assert isinstance(e.value.obj, Transition)


def test_do_not_raise(elevator):
    elevator = Interpreter(elevator.statechart, ignore_contract=True)
    transitions = elevator.statechart.transitions_from("floorSelecting")
    transitions[0].postconditions.append("False")

    elevator.queue("floorSelected", floor=4).execute()


@pytest.mark.parametrize("source", ["preamble", "initial_context"])
@pytest.mark.parametrize(
    "kind,condition",
    [
        ("after", "x < 4"),
        ("after", "x < __old__.x and __old__.math is math"),
        ("always", "x >= 0"),
    ],
)
def test_contracts_with_module_in_context(source, kind, condition):
    # https://github.com/AlexandreDecan/sismic/issues/172
    preamble = "import math\n    x = 4" if source == "preamble" else "x = 4"
    statechart = import_from_yaml(f"""
statechart:
  name: module in context
  preamble: |
    {preamble}
  root state:
    name: root
    initial: s1
    states:
      - name: s1
        transitions:
          - event: go
            target: s2
            action: x = math.sqrt(x)
            contract:
              - {kind}: {condition}
      - name: s2
""")
    context = {"math": math} if source == "initial_context" else {}
    interpreter = Interpreter(statechart, initial_context=context)
    interpreter.execute()
    interpreter.queue("go").execute()

    assert interpreter.context["x"] == 2.0


def test_postcondition_still_fails_with_module_in_context():
    statechart = import_from_yaml("""
statechart:
  name: failing postcondition with module
  preamble: |
    import math
    x = 4
  root state:
    name: root
    initial: s1
    states:
      - name: s1
        transitions:
          - event: go
            target: s2
            action: x = math.sqrt(x)
            contract:
              - after: x > __old__.x
      - name: s2
""")
    interpreter = Interpreter(statechart)
    interpreter.execute()
    with pytest.raises(PostconditionError):
        interpreter.queue("go").execute()
