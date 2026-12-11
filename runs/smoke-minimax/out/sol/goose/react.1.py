"""A small reactive cell system.

Input cells hold values that can be changed by the user.  Compute cells hold
values derived from other cells and are recalculated when one of their
dependencies changes.
"""


def _values_differ(old_value, new_value):
    """Return whether two cell values should be considered different."""
    return old_value != new_value


class InputCell:
    """A cell whose value can be set explicitly."""

    def __init__(self, initial_value):
        self._value = initial_value
        # Cells that depend on this input.
        self._dependents = []

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, new_value):
        if not _values_differ(self._value, new_value):
            return

        self._value = new_value
        _update_dependents(self)


class ComputeCell:
    """A cell whose value is calculated from the values of its inputs."""

    def __init__(self, inputs, compute_function):
        self._inputs = list(inputs)
        self._compute_function = compute_function
        self._dependents = []
        self._callbacks = []
        self._value = self._calculate()

        # Registering after the initial calculation means that constructing a
        # cell does not look like a change to any existing cell.
        for input_cell in self._inputs:
            input_cell._dependents.append(self)

    @property
    def value(self):
        return self._value

    def _calculate(self):
        return self._compute_function([input_cell.value for input_cell in self._inputs])

    def _recalculate(self):
        self._value = self._calculate()

    def add_callback(self, callback):
        """Register a callback to be called when this cell changes."""
        if callback not in self._callbacks:
            self._callbacks.append(callback)

    def remove_callback(self, callback):
        """Remove a previously registered callback, if it is present."""
        self._callbacks = [
            registered_callback
            for registered_callback in self._callbacks
            if registered_callback != callback
        ]


def _affected_cells(source):
    """Find all compute cells affected by a change to *source*."""
    affected = set()
    pending = list(source._dependents)

    while pending:
        cell = pending.pop()
        if cell in affected:
            continue
        affected.add(cell)
        pending.extend(cell._dependents)

    return affected


def _topological_order(affected):
    """Order affected cells so dependencies are recalculated first."""
    indegree = {cell: 0 for cell in affected}
    outgoing = {cell: [] for cell in affected}

    for cell in affected:
        for input_cell in cell._inputs:
            if input_cell in affected:
                indegree[cell] += 1
                outgoing[input_cell].append(cell)

    ready = [cell for cell, count in indegree.items() if count == 0]
    order = []

    while ready:
        cell = ready.pop()
        order.append(cell)

        for dependent in outgoing[cell]:
            indegree[dependent] -= 1
            if indegree[dependent] == 0:
                ready.append(dependent)

    if len(order) != len(affected):
        raise RuntimeError("cyclic dependency between compute cells")

    return order


def _update_dependents(source):
    """Recalculate affected cells and notify callbacks after stabilization."""
    affected = _affected_cells(source)
    if not affected:
        return

    order = _topological_order(affected)
    old_values = {cell: cell.value for cell in affected}

    for cell in order:
        cell._recalculate()

    # Callbacks are deliberately deferred until every affected cell has been
    # recalculated.  Thus a callback observes the new stable state, and a
    # cell whose dependencies changed more than once is reported only once.
    for cell in order:
        if _values_differ(old_values[cell], cell.value):
            new_value = cell.value
            for callback in list(cell._callbacks):
                callback(new_value)
