"""A minimal reactive system.

Input cells hold values that can be set directly. Compute cells derive their
value from other cells and are recalculated automatically whenever one of
their dependencies changes. Callbacks registered on a cell are invoked with
the new value whenever that value changes.
"""


class Cell:
    """Common behaviour shared by input and compute cells."""

    def __init__(self, value):
        self._value = value
        self._callbacks = []
        self._dependents = []

    @property
    def value(self):
        return self._value

    def add_callback(self, callback):
        """Register ``callback`` to be called when this cell's value changes."""
        self._callbacks.append(callback)

    def remove_callback(self, callback):
        """Remove a previously registered callback, if it is still registered."""
        for index, registered in enumerate(self._callbacks):
            if registered == callback:
                del self._callbacks[index]
                return

    def _notify(self):
        """Call every registered callback with the current value."""
        for callback in list(self._callbacks):
            callback(self._value)


class InputCell(Cell):
    """A cell whose value can be set directly."""

    def __init__(self, initial_value):
        super().__init__(initial_value)

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, new_value):
        if new_value == self._value:
            return

        self._value = new_value
        self._propagate()
        self._notify()

    def _propagate(self):
        """Recompute every affected cell and notify the ones that changed."""
        affected = self._affected_cells()
        changed = []

        for cell in self._in_dependency_order(affected):
            new_value = cell.compute_function([inp.value for inp in cell.inputs])
            if new_value != cell._value:
                cell._value = new_value
                changed.append(cell)

        for cell in changed:
            cell._notify()

    def _affected_cells(self):
        """Return every compute cell that (transitively) depends on this cell."""
        affected = set()
        stack = list(self._dependents)

        while stack:
            cell = stack.pop()
            if cell in affected:
                continue
            affected.add(cell)
            stack.extend(cell._dependents)

        return affected

    def _in_dependency_order(self, affected):
        """Order affected cells so dependencies are computed before dependents."""
        depths = {}

        def depth(cell):
            if cell in depths:
                return depths[cell]

            depths[cell] = 0  # guard against dependency cycles
            result = 0
            for inp in cell.inputs:
                if inp in affected:
                    result = max(result, depth(inp) + 1)
            depths[cell] = result
            return result

        return sorted(affected, key=lambda cell: (depth(cell), id(cell)))


class ComputeCell(Cell):
    """A cell whose value is computed from the values of other cells."""

    def __init__(self, inputs, compute_function):
        self.inputs = list(inputs)
        self.compute_function = compute_function
        super().__init__(compute_function([inp.value for inp in self.inputs]))

        for inp in self.inputs:
            inp._dependents.append(self)

    @property
    def value(self):
        return self._value
