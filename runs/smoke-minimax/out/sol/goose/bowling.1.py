class BowlingGame:
    """Track the rolls and score of a ten-frame bowling game."""

    def __init__(self):
        self._rolls = []
        self._frame = 1
        self._state = "first"
        self._pins_standing = 10
        self._complete = False

    def roll(self, pins):
        """Record a ball rolled during the game."""
        if self._complete:
            raise ValueError("game is already complete")
        if isinstance(pins, bool) or not isinstance(pins, int):
            raise TypeError("pins must be an integer")
        if pins < 0 or pins > 10:
            raise ValueError("a roll cannot knock down fewer than 0 or more than 10 pins")

        if self._frame <= 9:
            self._roll_regular_frame(pins)
        else:
            self._roll_tenth_frame(pins)

    def score(self):
        """Return the final score of a completed game."""
        if not self._complete:
            raise ValueError("game is not complete")

        total = 0
        index = 0

        for _ in range(9):
            if self._rolls[index] == 10:
                total += 10 + self._rolls[index + 1] + self._rolls[index + 2]
                index += 1
            else:
                frame_total = self._rolls[index] + self._rolls[index + 1]
                if frame_total == 10:
                    total += 10 + self._rolls[index + 2]
                else:
                    total += frame_total
                index += 2

        # The tenth frame is simply the total of all of its rolls, including
        # any fill balls.
        total += sum(self._rolls[index:])
        return total

    def _roll_regular_frame(self, pins):
        if self._state == "first":
            self._rolls.append(pins)
            if pins == 10:
                self._advance_frame()
            else:
                self._state = "second"
                self._pins_standing = 10 - pins
            return

        # A regular frame's second roll can only knock down the pins left
        # standing by the first roll.
        if pins > self._pins_standing:
            raise ValueError("two rolls in a frame cannot knock down more than 10 pins")

        self._rolls.append(pins)
        self._advance_frame()

    def _roll_tenth_frame(self, pins):
        if self._state == "first":
            self._rolls.append(pins)
            if pins == 10:
                self._state = "tenth_bonus_first"
            else:
                self._state = "tenth_second"
                self._pins_standing = 10 - pins
            return

        if self._state == "tenth_second":
            if pins > self._pins_standing:
                raise ValueError("two rolls in a frame cannot knock down more than 10 pins")

            self._rolls.append(pins)
            if pins == self._pins_standing:
                self._state = "tenth_spare_bonus"
            else:
                self._complete = True
            return

        if self._state == "tenth_bonus_first":
            self._rolls.append(pins)
            if pins == 10:
                # A strike on the first fill ball resets the pins.
                self._state = "tenth_bonus_second"
            else:
                # Otherwise the second fill ball uses the pins still standing.
                self._state = "tenth_bonus_second_after_non_strike"
                self._pins_standing = 10 - pins
            return

        if self._state == "tenth_bonus_second":
            # The first fill ball was a strike, so fresh pins are standing.
            self._rolls.append(pins)
            self._complete = True
            return

        if self._state == "tenth_bonus_second_after_non_strike":
            if pins > self._pins_standing:
                raise ValueError("second bonus roll cannot knock down more pins than are standing")
            self._rolls.append(pins)
            self._complete = True
            return

        if self._state == "tenth_spare_bonus":
            # A spare earns one fill ball, even if that fill ball is a strike.
            self._rolls.append(pins)
            self._complete = True
            return

        raise ValueError("game is already complete")

    def _advance_frame(self):
        self._frame += 1
        self._state = "first"
        self._pins_standing = 10
