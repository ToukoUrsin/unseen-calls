class BowlingGame:
    def __init__(self):
        self._frames = []
        self._current_frame = []
        self._finished = False

    def roll(self, pins):
        if isinstance(pins, bool) or not isinstance(pins, int) or not 0 <= pins <= 10:
            raise ValueError("pins must be an integer between 0 and 10")

        if self._finished:
            raise IndexError("cannot roll after the game is complete")

        if len(self._frames) < 9:
            self._roll_normal_frame(pins)
        else:
            self._roll_tenth_frame(pins)

    def _roll_normal_frame(self, pins):
        if not self._current_frame:
            self._current_frame.append(pins)
            if pins == 10:
                self._frames.append(self._current_frame)
                self._current_frame = []
            return

        if self._current_frame[0] + pins > 10:
            raise ValueError("the rolls in a frame cannot exceed 10 pins")

        self._current_frame.append(pins)
        self._frames.append(self._current_frame)
        self._current_frame = []

    def _roll_tenth_frame(self, pins):
        if not self._current_frame:
            self._current_frame.append(pins)
            return

        if len(self._current_frame) == 1:
            if self._current_frame[0] == 10:
                self._current_frame.append(pins)
                return

            if self._current_frame[0] + pins > 10:
                raise ValueError("the rolls in the tenth frame cannot exceed 10 pins")

            self._current_frame.append(pins)
            if sum(self._current_frame) < 10:
                self._finish_game()
            return

        if self._current_frame[0] == 10:
            if self._current_frame[1] != 10 and self._current_frame[1] + pins > 10:
                raise ValueError("invalid fill balls")
            self._current_frame.append(pins)
            self._finish_game()
            return

        if sum(self._current_frame) == 10:
            self._current_frame.append(pins)
            self._finish_game()
            return

        raise IndexError("cannot roll after the game is complete")

    def _finish_game(self):
        self._frames.append(self._current_frame)
        self._current_frame = []
        self._finished = True

    def score(self):
        if not self._finished:
            raise IndexError("the game is not complete")

        rolls = [pin for frame in self._frames for pin in frame]
        total = 0
        roll_index = 0

        for frame in self._frames[:9]:
            if len(frame) == 1:
                total += 10 + rolls[roll_index + 1] + rolls[roll_index + 2]
            else:
                total += sum(frame)
                if sum(frame) == 10:
                    total += rolls[roll_index + 2]
            roll_index += len(frame)

        total += sum(self._frames[9])
        return total
