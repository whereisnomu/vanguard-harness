"""A bounded simulation of changing writing pace across lines."""
import math


class PaceState:
    """Correlate small shape changes across a line without assuming fatigue increases."""
    def __init__(self, amount, rng):
        if not math.isfinite(amount) or not 0 <= amount <= 1:
            raise ValueError("Writing variation must be between 0 and 1")
        self.amount = amount
        self.rng = rng
        self.value = 0.0

    def next_line(self):
        if self.amount:
            self.value = max(-1, min(1, .82*self.value + .32*self.rng.uniform(-1, 1)))

    def at(self, x, phase):
        return self.amount*(.82*self.value + .18*math.sin(phase + x/95))
