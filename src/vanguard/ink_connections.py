"""Estimate cursive connections from annotated word images."""

from collections import defaultdict


def boundary_observations(text, occupied):
    """Approximate joins from the ink projection near each character boundary."""
    if len(text) < 3 or not occupied:
        return []
    pitch = len(occupied)/len(text)
    result = []
    for i in range(1, len(text)):
        window = occupied[round((i-.38)*pitch):round((i+.38)*pitch)]
        result.append((text[i-1:i+1].lower(), bool(window) and all(window)))
    return result


class ConnectionModel:
    """Shrink sparse pair counts toward neighboring-letter and global rates."""
    def __init__(self, style=None):
        style = style or {}
        self.counts = style.get("pair_counts")
        if self.counts is None:
            self.counts = {k: (v, 1) for k, v in style.get("pairs", {}).items()}
        yes = sum(v[0] for v in self.counts.values())
        n = sum(v[1] for v in self.counts.values())
        self.global_rate = yes/n if n else 1-style.get("breaks", .3)
        self.left = defaultdict(lambda: [0, 0])
        self.right = defaultdict(lambda: [0, 0])
        for pair, (joined, count) in self.counts.items():
            if len(pair) == 2:
                for table, char in ((self.left, pair[0]), (self.right, pair[1])):
                    table[char][0] += joined
                    table[char][1] += count

    def probability(self, pair):
        if len(pair) != 2:
            raise ValueError("Expected a letter pair")
        def marginal(table, char):
            yes, n = table.get(char, (0, 0))
            return (yes+5*self.global_rate)/(n+5)
        prior = (marginal(self.left, pair[0])+marginal(self.right, pair[1]))/2
        yes, n = self.counts.get(pair, (0, 0))
        return (yes+20*prior)/(n+20)
