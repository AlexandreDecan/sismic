import argparse
import os
import re
import sys
from typing import cast

from ..model import (
    ActionStateMixin,
    CompoundState,
    ContractMixin,
    DeepHistoryState,
    FinalState,
    OrthogonalState,
    ShallowHistoryState,
    Statechart,
    Transition,
)
from .yaml import import_from_yaml

__all__ = ["export_to_plantuml"]


class PlantUMLExporter:
    def __init__(
        self,
        statechart: Statechart,
        *,
        based_on: str | None = None,
        statechart_name: bool = True,
        statechart_description: bool = True,
        statechart_preamble: bool = True,
        state_contracts: bool = True,
        state_action: bool = True,
        transition_contracts: bool = True,
        transition_action: bool = True,
    ) -> None:
        self.statechart = statechart
        self.based_on = based_on
        self.statechart_name = statechart_name
        self.statechart_description = statechart_description
        self.statechart_preamble = statechart_preamble
        self.state_contracts = state_contracts
        self.state_action = state_action
        self.transition_contracts = transition_contracts
        self.transition_action = transition_action

        self._based_on_arrows: dict[tuple[str, str], str] = {}
        if self.based_on:
            for line in self.based_on.splitlines():
                matches = re.findall(r"(\[\*\]|[a-zA-Z0-9]+) -([^ ]*)> (\[\*\]|[a-zA-Z0-9]+)", line)
                if matches:
                    self._based_on_arrows[(matches[0][0], matches[0][2])] = f"-{matches[0][1]}>"

        self._output: list[str] = []
        self._indent = 0

    def arrow(self, source, target):
        # source = None --> initial state
        if not self.based_on:
            return "-->"
        else:
            source = "[*]" if source is None else self.state_id(source)
            target = (
                "[*]"
                if isinstance(self.statechart.state_for(target), FinalState)
                else self.state_id(target)
            )
            return self._based_on_arrows.get((source, target), "-->")

    def indent(self):
        self._indent += 2

    def deindent(self):
        self._indent -= 2

    def output(self, text: str, *, wrap: str = "") -> None:
        lines = text.strip().split("\n")

        for line in lines:
            # Special case for __old__
            line = line.replace("__old__", "~__old__")

            self._output.append(
                "{indent}{wrap}{line}{wrap}".format(
                    indent=" " * self._indent,
                    wrap=wrap,
                    line=line,
                ),
            )

    @staticmethod
    def state_id(name: str) -> str:
        return "".join(filter(str.isalnum, name))

    def export_statechart(self):
        if self.statechart_name and self.statechart.name:
            self.output(f"title {self.statechart.name}")

        if self.statechart_description and self.statechart.description:
            self.output("caption {}".format(self.statechart.description.replace("\n", "\\n")))

    def export_preamble(self):
        if self.statechart_preamble and self.statechart.preamble:
            self.output(f"note top of {self.state_id(self.statechart.root)}")  # type: ignore
            self.indent()
            self.output(self.statechart.preamble)
            self.deindent()
            self.output("end note")

    def export_state(self, name: str) -> None:
        state = self.statechart.state_for(name)

        # Special case for final state
        if isinstance(state, FinalState):
            # Find transitions leading to it
            for transition in self.statechart.transitions_to(state.name):
                self.export_transition(transition)
            return

        if isinstance(state, ShallowHistoryState):
            self.output(f'state "H" as {self.state_id(name)} {{')
        elif isinstance(state, DeepHistoryState):
            self.output(f'state "H*" as {self.state_id(name)} {{')
        else:
            self.output(f'state "{name}" as {self.state_id(name)} {{')

        self.indent()

        # Actions
        has_actions = False

        if self.state_action and isinstance(state, ActionStateMixin):
            # On entry, on exit
            if state.on_entry:
                has_actions = True
                self.output(
                    "{} : **entry** / {}".format(
                        self.state_id(name),
                        state.on_entry.strip().replace("\n", "; "),
                    ),
                )
            if state.on_exit:
                has_actions = True
                self.output(
                    "{} : **exit** / {}".format(
                        self.state_id(name),
                        state.on_exit.strip().replace("\n", "; "),
                    ),
                )

            # Internal actions
            transitions = [
                tr for tr in self.statechart.transitions_from(name) if tr.internal and tr.action
            ]
            if len(transitions) > 0:
                for transition in transitions:
                    text = []
                    if transition.priority != Transition.DEFAULT_PRIORITY:
                        text.append(f"{transition.priority}:")
                    if transition.event:
                        text.append(f"**{transition.event}** ")
                    if transition.guard:
                        text.append(f"[{transition.guard}] ")

                    text.append("/ " + cast(str, transition.action).strip().replace("\n", "; "))

                    if self.transition_contracts:
                        for cond in transition.preconditions:
                            text.append(f"\\n ↳ **pre:** {cond}")
                        for cond in transition.invariants:
                            text.append(f"\\n ↳ **inv:** {cond}")
                        for cond in transition.postconditions:
                            text.append(f"\\n ↳ **post:** {cond}")

                    self.output("{} : {}".format(self.state_id(name), "".join(text)))

        # Contracts
        if (
            isinstance(state, ContractMixin)
            and self.state_contracts
            and (state.preconditions or state.invariants or state.postconditions)
        ):
            if has_actions:
                self.output(f"{self.state_id(name)} : ")

            for cond in state.preconditions:
                self.output(f"{self.state_id(name)} : **pre:** {cond}")
            for cond in state.invariants:
                self.output(f"{self.state_id(name)} : **inv:** {cond}")
            for cond in state.postconditions:
                self.output(f"{self.state_id(name)} : **post:** {cond}")

        # Transitions
        if isinstance(state, CompoundState) and state.initial:
            self.output(f"[*] {self.arrow(None, state.initial)} {self.state_id(state.initial)}")

        self.export_transitions(name)

        if isinstance(state, (ShallowHistoryState, DeepHistoryState)):
            self.export_history_memory(state)

        # Nested states
        for i, child in enumerate(self.statechart.children_for(name)):
            if i != 0 and isinstance(state, OrthogonalState):
                self.output("--")
            self.export_state(child)

        self.deindent()
        self.output("}")

    def export_transitions(self, source_name: str) -> None:
        # Transitions (except internal ones)
        transitions = filter(
            lambda t: not t.internal,
            self.statechart.transitions_from(source_name),
        )

        for transition in transitions:
            # Do not treat final states here
            if isinstance(self.statechart.state_for(transition.target), FinalState):
                continue
            self.export_transition(transition)

    def export_transition(self, transition: Transition) -> None:
        target = self.statechart.state_for(transition.target)

        if isinstance(target, FinalState):
            target_name = "[*]"
        else:
            target_name = self.state_id(target.name)

        text = []
        if transition.priority != Transition.DEFAULT_PRIORITY:
            text.append(f"{transition.priority}:")
        if transition.event:
            text.append(transition.event + " ")
        if transition.guard:
            text.append(f"[{transition.guard}] ")
        if transition.action and self.transition_action:
            text.append("/ {}".format(transition.action.replace("\n", "; ")))

        if self.transition_contracts and (
            transition.preconditions or transition.invariants or transition.postconditions
        ):
            text.append("\\n")

            for cond in transition.preconditions:
                text.append(f"**pre:** {cond}\\n")
            for cond in transition.invariants:
                text.append(f"**inv:** {cond}\\n")
            for cond in transition.postconditions:
                text.append(f"**post:** {cond}\\n")

        _format = (
            "{source} {arrow} {target} : {text}" if len(text) > 0 else "{source} {arrow} {target}"
        )
        self.output(
            _format.format(
                source=self.state_id(transition.source),
                arrow=self.arrow(transition.source, transition.target),
                target=target_name,
                text="".join(text),
            ),
        )

    def export_history_memory(self, history_state: ShallowHistoryState | DeepHistoryState):
        if history_state.memory:
            target = self.statechart.state_for(history_state.memory)

            self.output(
                f"{self.state_id(history_state.name)} {self.arrow(history_state, target)} {self.state_id(target.name)}",
            )

    def export(self) -> str:
        self.output("@startuml")

        self.export_statechart()
        self.export_state(self.statechart.root)  # type: ignore
        self.export_preamble()

        self.output("@enduml")

        return "\n".join(self._output)


def export_to_plantuml(
    statechart: Statechart,
    filepath: str | bytes | os.PathLike | None = None,
    *,
    based_on: str | None = None,
    based_on_filepath: str | bytes | os.PathLike | None = None,
    statechart_name: bool = True,
    statechart_description: bool = False,
    statechart_preamble: bool = False,
    state_contracts: bool = False,
    state_action: bool = True,
    transition_contracts: bool = False,
    transition_action: bool = True,
) -> str:
    """
    Export given statechart to plantUML (see http://plantuml/plantuml).
    If a filepath is provided, also save the output to this file.

    Due to the way statecharts are representing, and due to the presence of features that are
    specific to Sismic,the resulting statechart representation does not include all the
    informations.
    For example, final states and history states won't have name, actions and contracts.

    If a previously exported representation for the statechart is provided, either as text
    (based_on parameter) or as a filepath (based_on_filepath parameter), it will attempt to reuse
    the modifications made to the transitions (their direction and length).

    :param statechart: statechart to export
    :param filepath: save output to given filepath, if provided
    :param based_on: existing representation of the statechart in PlantUML
    :param based_on_filepath: filepath to an existing representation of the statechart in PlantUML
    :param statechart_name: include the name of the statechart
    :param statechart_description: include the description of the statechart
    :param statechart_preamble: include the preamble of the statechart
    :param state_contracts: include state contracts
    :param state_action: include state actions (on entry, on exit and internal transitions)
    :param transition_contracts: include transition contracts
    :param transition_action: include actions on transition
    :return: textual representation using plantuml
    """

    if based_on and based_on_filepath:
        raise TypeError(
            "Parameters based_on and based_on_filepath cannot both be provided at the same time.",
        )
    if based_on_filepath:
        with open(based_on_filepath, "r") as f:
            based_on = f.read()

    exporter = PlantUMLExporter(
        statechart,
        based_on=based_on,
        statechart_name=statechart_name,
        statechart_description=statechart_description,
        statechart_preamble=statechart_preamble,
        state_contracts=state_contracts,
        state_action=state_action,
        transition_contracts=transition_contracts,
        transition_action=transition_action,
    )

    output = exporter.export()

    if filepath:
        with open(filepath, "w") as f:
            f.write(output)

    return output


def cli(args=None) -> int:
    parser = argparse.ArgumentParser(
        prog="sismic-plantuml",
        description="Command-line utility to export Sismic statecharts to plantUML.\n"
        "See sismic.io.export_to_plantuml for more informations.",
    )

    parser.add_argument(
        "statechart",
        metavar="statechart",
        type=str,
        help="A YAML file describing a statechart",
    )
    parser.add_argument(
        "--based-on",
        metavar="based",
        type=str,
        default=None,
        help="A previously exported PlantUML representation for this statechart.",
    )

    parser.add_argument(
        "--show-description",
        dest="statechart_description",
        action="store_true",
        default=False,
        help="Show statechart description",
    )
    parser.add_argument(
        "--show-preamble",
        dest="statechart_preamble",
        action="store_true",
        default=False,
        help="Show statechart preamble",
    )
    parser.add_argument(
        "--show-state-contracts",
        dest="state_contracts",
        action="store_true",
        default=False,
        help="Show state contracts",
    )
    parser.add_argument(
        "--show-transition-contracts",
        dest="transition_contracts",
        action="store_true",
        default=False,
        help="Show transition contracts",
    )
    parser.add_argument(
        "--hide-state-action",
        dest="state_action",
        action="store_false",
        default=True,
        help="Hide state action",
    )
    parser.add_argument(
        "--hide-name",
        dest="statechart_name",
        action="store_false",
        default=True,
        help="Hide statechart name",
    )
    parser.add_argument(
        "--hide-transition-action",
        dest="transition_action",
        action="store_false",
        default=True,
        help="Hide transition action",
    )

    args, _parameters = parser.parse_known_args(args)

    statechart = import_from_yaml(filepath=args.statechart)

    if args.based_on:
        with open(args.based_on, "r") as f:
            args.based_on = f.read()

    exporter = PlantUMLExporter(
        statechart,
        based_on=args.based_on,
        statechart_name=args.statechart_name,
        statechart_description=args.statechart_description,
        statechart_preamble=args.statechart_preamble,
        state_contracts=args.state_contracts,
        state_action=args.state_action,
        transition_contracts=args.transition_contracts,
        transition_action=args.transition_action,
    )

    print(exporter.export())
    return 0


if __name__ == "__main__":
    sys.exit(cli())
