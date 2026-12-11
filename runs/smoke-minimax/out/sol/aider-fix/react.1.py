class InputCell:
    def __init__(self, initial_value):
        self._value = initial_value
        self._callbacks = []
        self._dependents = []

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, new_value):
        if new_value == self._value:
            return

        self._value = new_value
        self._propagate()

    def add_callback(self, callback):
        if callback not in self._callbacks:
            self._callbacks.append(callback)

    def remove_callback(self, callback):
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _add_dependent(self, dependent):
        if dependent not in self._dependents:
            self._dependents.append(dependent)

    def _remove_dependent(self, dependent):
        if dependent in self._dependents:
            self._dependents.remove(dependent)

    def _propagate(self):
        for dependent in list(self._dependents):
            dependent._update()


class ComputeCell:
    def __init__(self, inputs, compute_function):
        self._inputs = list(inputs)
        self._compute_function = compute_function
        self._value = self._compute_function([cell.value for cell in self._inputs])
        self._callbacks = []
        self._dependents = []

        for input_cell in self._inputs:
            input_cell._add_dependent(self)

    @property
    def value(self):
        return self._value

    def add_callback(self, callback):
        if callback not in self._callbacks:
            self._callbacks.append(callback)

    def remove_callback(self, callback):
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _add_dependent(self, dependent):
        if dependent not in self._dependents:
            self._dependents.append(dependent)

    def _remove_dependent(self, dependent):
        if dependent in self._dependents:
            self._dependents.remove(dependent)

    def _update(self):
        new_value = self._compute_function(
            [cell.value for cell in self._inputs]
        )

        if new_value == self._value:
            return

        self._value = new_value

        for dependent in list(self._dependents):
            dependent._update()

        for callback in list(self._callbacks):
            callback(self._value)
