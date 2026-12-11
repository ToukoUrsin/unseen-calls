class _Cell:
    def __init__(self, value=None):
        self._value = value
        self._dependents = []


class InputCell(_Cell):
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
        _propagate(self)


class ComputeCell(_Cell):
    def __init__(self, inputs, compute_function):
        super().__init__()
        self._inputs = tuple(inputs)
        self._compute_function = compute_function
        self._callbacks = []
        self._value = self._compute_function([cell.value for cell in self._inputs])
        for cell in self._inputs:
            if self not in cell._dependents:
                cell._dependents.append(self)

    @property
    def value(self):
        return self._value

    def add_callback(self, callback):
        if callback not in self._callbacks:
            self._callbacks.append(callback)

    def remove_callback(self, callback):
        if callback in self._callbacks:
            self._callbacks.remove(callback)


def _propagate(changed_cell):
    affected = set()
    pending = list(changed_cell._dependents)
    while pending:
        cell = pending.pop()
        if cell in affected:
            continue
        affected.add(cell)
        pending.extend(cell._dependents)

    dependency_count = {}
    for cell in affected:
        dependencies = {dependency for dependency in cell._inputs if dependency in affected}
        dependency_count[cell] = len(dependencies)

    ready = [cell for cell in affected if dependency_count[cell] == 0]
    ordered = []
    while ready:
        cell = ready.pop()
        ordered.append(cell)
        for dependent in cell._dependents:
            if dependent in affected:
                dependency_count[dependent] -= 1
                if dependency_count[dependent] == 0:
                    ready.append(dependent)

    if len(ordered) != len(affected):
        raise ValueError("cyclic dependency detected")

    dirty = set(changed_cell._dependents)
    changed = []
    for cell in ordered:
        if cell not in dirty:
            continue
        new_value = cell._compute_function([dependency.value for dependency in cell._inputs])
        if new_value != cell._value:
            cell._value = new_value
            changed.append(cell)
            dirty.update(cell._dependents)

    for cell in changed:
        for callback in tuple(cell._callbacks):
            callback(cell._value)
