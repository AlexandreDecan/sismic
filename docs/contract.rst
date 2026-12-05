Design by Contract for statecharts
==================================

About Design by Contract
------------------------

Design by Contract (DbC) was introduced by Bertrand Meyer and popularised through his object-oriented Eiffel programming language.
Several other programming languages also provide support for DbC.
The main idea is that the specification of a software component (e.g., a method, function or class) is
extended with a so-called *contract* that needs to be respected when using this component.
Typically, the contract is expressed in terms of preconditions, postconditions and invariants.

    Design by contract (DbC), also known as contract programming, programming by contract and
    design-by-contract programming, is an approach for designing software. It prescribes that
    software designers should define formal, precise and verifiable interface specifications for
    software components, which extend the ordinary definition of abstract data types with
    **preconditions, postconditions and invariants**. These specifications are referred to as
    "contracts", in accordance with a conceptual metaphor with the conditions and obligations
    of business contracts.
    --- `Wikipedia <https://en.wikipedia.org/wiki/Design_by_contract>`__


DbC for statechart models
-------------------------

While DbC has gained some amount of acceptance at the programming level,
there is hardly any support for it at the modeling level.

Sismic aims to change this, by integrating support for Design by Contract for statecharts.
The basic idea is that contracts can be defined on statechart components (states or transitions),
by specifying preconditions, postconditions, and invariants on them.
At runtime, Sismic will verify the conditions specified by the contracts.
If a condition is not satisfied, a :py:exc:`~sismic.exceptions.ContractError` will be raised.
More specifically, one of the following 3 error types will be raised: :py:exc:`~sismic.exceptions.PreconditionError`,
:py:exc:`~sismic.exceptions.PostconditionError`, or :py:exc:`~sismic.exceptions.InvariantError`.

A state or transition may declare preconditions, invariants, and postconditions.
Each condition of the same kind is checked in the order it appears.

With the default :py:class:`~sismic.code.PythonEvaluator`, every condition
can use ``time``, ``event``, ``active()``, ``received()``, and ``sent()``.
Invariants and postconditions can also use ``__old__``, ``after()``, and ``idle()``.

.. list-table::
   :header-rows: 1

   * - Condition
     - When it is checked
     - What ``__old__.x`` refers to
   * - State precondition (``before``)
     - After the incoming transition action, before the state's *on entry* action.
     - Unavailable.
   * - State invariant (``always``)
     - At the end of each call to ``execute_once()`` while the state is active.
     - The value at state entry, before *on entry*.
   * - State postcondition (``after``)
     - After the state's *on exit* action, before the outgoing transition action.
     - The value at state entry, before *on entry*.
   * - Transition precondition (``before``)
     - Before the transition action, after the exited states' postconditions.
     - Unavailable.
   * - Transition invariant (``always``)
     - Before and after the transition action.
     - The value captured before the transition action.
   * - Transition postcondition (``after``)
     - After the transition action, before the entered states' preconditions.
     - The value captured before the transition action.

For state conditions, ``__old__`` holds the same snapshot until the state is
entered again. For transition conditions, the interpreter takes a new snapshot
each time the transition runs.

During a micro step, ``received(name)`` tests that micro step's event.
For end-of-macro-step state invariants, it tests the macro step's event.
In either case it returns false when there is no event. ``sent(name)``
sees events from completed micro steps in the current macro step. Actions in
the current micro step publish their events after its contract checks.

A call to ``execute_once()`` that makes no progress still checks active state
invariants, with ``event`` set to ``None``. This includes the final such call
made by ``execute()`` when it runs until idle. To express a condition on an
event, use an implication such as ``not received('e') or x > 0``.


Defining contracts in YAML
--------------------------

Contracts can easily be added to the YAML definition of a statechart (see :ref:`yaml_statecharts`) through the use of the *contract* property.
Preconditions, postconditions, and invariants are defined as nested items of the *contract* property.
The name of these optional contractual conditions is respectively *before* (for preconditions), *after* (for postconditions),
and *always* (for invariants):

.. code:: yaml

    contract:
     - before: ...
     - after: ...
     - always: ...

Obviously, more than one condition of each type can be specified:

.. code:: yaml

    contract:
     - before: ...
     - before: ...
     - before: ...
     - after: ...

A condition is an expression that will be evaluated by an :py:class:`~sismic.code.Evaluator`
instance (see :doc:`code`).

.. code:: yaml

    contract:
     - before: x > 0
     - before: y > 0
     - after: x + y == 0
     - always: x + y >= 0

Here is an example of a contract defined at state level:

.. code:: yaml

    statechart:
      name: example
      root state:
        name: root
        contract:
         - always: x >= 0
         - always: not active('other state') or x > 0

Use ``__old__`` to compare the current value with its snapshot. This state
invariant lets ``d`` stay the same on entry, then requires it to stay at or
above its entry value while the state is active:

.. code:: yaml

    contract:
      - always: d >= __old__.d

This transition postcondition limits how much the action can increase ``x``:

.. code:: yaml

    contract:
      - after: (x - __old__.x) < d

See the documentation of :py:class:`~sismic.code.PythonEvaluator` for more information.


Executing statecharts containing contracts
------------------------------------------

The execution of a statechart that contains contracts does not essentially differ
from the execution of a statechart that does not.
The only difference is that conditions of each contract are checked
at runtime (as explained above) and may raise a subclass of :py:exc:`~sismic.exceptions.ContractError`.

.. testcode::

    from sismic.interpreter import Interpreter, Event
    from sismic.io import import_from_yaml

    statechart = import_from_yaml(filepath='examples/elevator/elevator_contract.yaml')

    # Make the run fails
    statechart.state_for('movingUp').preconditions[0] = 'current > destination'

    interpreter = Interpreter(statechart)
    interpreter.queue('floorSelected', floor=4)
    interpreter.execute()


Here we manually changed one of the preconditions such that it failed at runtime.
The exception displays some relevant information to help debug:

.. testoutput::
    :options: +ELLIPSIS

    Traceback (most recent call last):
     ...
    sismic.exceptions.PreconditionError: PreconditionError
    Object: BasicState('movingUp')
    Assertion: current > destination
    Configuration: ['active', 'floorListener', 'movingElevator', 'floorSelecting', 'moving']
    Step: MicroStep(transition=Transition('doorsClosed', 'movingUp', event=None), entered_states=['moving', 'movingUp'], exited_states=['doorsClosed'])
    Context:
     - current = 0
     - destination = 4
     - doors_open = False




If you do not want the execution to be interrupted by such exceptions, you can set the ``ignore_contract``
parameter to ``True`` when constructing an ``Interpreter``.
This way, no contract checking will be done during the execution.
