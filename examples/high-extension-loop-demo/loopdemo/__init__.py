"""Deterministic traces for fixed and shared affine toy blocks."""

from dataclasses import dataclass


@dataclass(frozen=True)
class TraceResult:
    states: tuple[int, ...]
    effective_depth: int
    unique_parameter_sets: int


@dataclass(frozen=True)
class _AffineBlock:
    multiplier: int
    bias: int

    def __call__(self, state: int) -> int:
        return self.multiplier * state + self.bias


def run_fixed(initial: int = 0) -> TraceResult:
    """Apply three distinct blocks in a fixed order."""
    blocks = (_AffineBlock(1, 2), _AffineBlock(3, 1), _AffineBlock(2, -1))
    states = [initial]
    for block in blocks:
        states.append(block(states[-1]))
    return TraceResult(tuple(states), len(states) - 1, len(set(blocks)))


def run_recurrent(loops: int, initial: int = 0) -> TraceResult:
    """Apply one shared block for the requested positive depth."""
    if isinstance(loops, bool) or not isinstance(loops, int) or loops <= 0:
        raise ValueError("loops must be a positive integer")

    block = _AffineBlock(2, 1)
    states = [initial]
    for _ in range(loops):
        states.append(block(states[-1]))
    return TraceResult(tuple(states), len(states) - 1, 1)
