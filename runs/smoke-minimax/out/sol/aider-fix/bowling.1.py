class BowlingGame:
    def __init__(self):
        self.rolls = []

    def roll(self, pins):
        if not isinstance(pins, int) or isinstance(pins, bool):
            raise ValueError("pins must be an integer")
        if pins < 0 or pins > 10:
            raise ValueError("a roll must knock down between 0 and 10 pins")

        if self._game_complete():
            raise ValueError("cannot roll after the game is complete")

        if len(self.rolls) < 18:
            self._roll_regular_frame(pins)
        else:
            self._roll_tenth_frame(pins)

        self.rolls.append(pins)

    def score(self):
        if not self._game_complete():
            raise ValueError("cannot score an incomplete game")

        total = 0
        roll_index = 0

        for _ in range(10):
            if self.rolls[roll_index] == 10:
                total += 10 + self.rolls[roll_index + 1] + self.rolls[roll_index + 2]
                roll_index += 1
            elif self.rolls[roll_index] + self.rolls[roll_index + 1] == 10:
                total += 10 + self.rolls[roll_index + 2]
                roll_index += 2
            else:
                total += self.rolls[roll_index] + self.rolls[roll_index + 1]
                roll_index += 2

        return total

    def _roll_regular_frame(self, pins):
        if len(self.rolls) % 2 == 0:
            return

        if self.rolls[-1] + pins > 10:
            raise ValueError("a frame cannot knock down more than 10 pins")

    def _roll_tenth_frame(self, pins):
        tenth_frame_rolls = self.rolls[18:]

        if len(tenth_frame_rolls) == 0:
            return

        if tenth_frame_rolls[0] == 10:
            if len(tenth_frame_rolls) == 1:
                return
            if tenth_frame_rolls[1] != 10 and tenth_frame_rolls[1] + pins > 10:
                raise ValueError("invalid fill balls after a strike")
            return

        if len(tenth_frame_rolls) == 1:
            if tenth_frame_rolls[0] + pins > 10:
                raise ValueError("a frame cannot knock down more than 10 pins")
            return

        if tenth_frame_rolls[0] + tenth_frame_rolls[1] == 10:
            return

        raise ValueError("cannot roll after an open tenth frame")

    def _game_complete(self):
        if len(self.rolls) < 20:
            return False

        tenth_frame_rolls = self.rolls[18:]
        if tenth_frame_rolls[0] == 10:
            return len(tenth_frame_rolls) == 3
        if tenth_frame_rolls[0] + tenth_frame_rolls[1] == 10:
            return len(tenth_frame_rolls) == 3
        return len(tenth_frame_rolls) == 2
