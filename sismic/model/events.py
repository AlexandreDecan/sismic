import warnings
from typing import Any

__all__ = ["Event", "InternalEvent", "MetaEvent"]


class Event:
    """
    An event with a name and (optionally) some data passed as named parameters.

    The list of parameters can be obtained using *dir(event)*. Notice that
    *name* and *data* are reserved names: they cannot be used as parameters
    (a *TypeError* is raised). If a *delay* parameter is provided, then this
    event will be considered as a delayed event (and won't be executed until
    given delay has elapsed).

    When two events are compared, they are considered equal if their names
    and their data are equal.

    :param name: name of the event.
    :param data: additional data passed as named parameters.
    """

    __slots__ = ["data", "name"]

    def __init__(self, name: str, **additional_parameters: Any) -> None:
        if "data" in additional_parameters:
            raise TypeError("'data' is a reserved name and cannot be used as an event parameter")
        self.name = name
        self.data = additional_parameters

    def __eq__(self, other):
        if isinstance(other, Event):
            return self.name == other.name and self.data == other.data
        else:
            return NotImplemented

    def __getattr__(self, attr):
        try:
            return self.data[attr]
        except KeyError:
            raise AttributeError(f"{self} has no attribute {attr}")

    def __getstate__(self):
        # For pickle and implicitly for multiprocessing
        return self.name, self.data

    def __setstate__(self, state):
        # For pickle and implicitly for multiprocessing
        self.name, self.data = state

    def __hash__(self):
        return hash(self.name)

    def __dir__(self):
        return ["name"] + list(self.data.keys())

    def __repr__(self):
        if self.data:
            return "{}({!r}, {})".format(
                self.__class__.__name__,
                self.name,
                ", ".join(f"{k}={v!r}" for k, v in self.data.items()),
            )
        else:
            return f"{self.__class__.__name__}({self.name!r})"


class InternalEvent(Event):
    """
    Subclass of Event that represents an internal event.
    """


class DelayedEvent(Event):
    """
    An event that is delayed.

    Deprecated since 1.4.0, use `Event` with a `delay` parameter instead.
    """

    def __init__(self, name: str, delay: float, **additional_parameters: Any) -> None:
        warnings.warn(
            "DelayedEvent is deprecated since 1.4.0, use Event with a delay parameter instead.",
            DeprecationWarning,
        )
        super().__init__(name, delay=delay, **additional_parameters)


class MetaEvent(Event):
    """
    Subclass of Event that represents a MetaEvent, as used in property statecharts.
    """
