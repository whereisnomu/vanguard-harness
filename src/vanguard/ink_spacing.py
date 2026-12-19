"""Bounded placement of neighboring ink forms within a word."""


def position_offsets(contacts, connections, size, pairs=None):
    """Minimize join gaps with small independent shifts from the original layout."""
    count = len(contacts)
    if (len(connections) != max(0, count-1) or size <= 0
            or pairs is not None and len(pairs) != len(connections)):
        raise ValueError("Invalid word spacing input")
    if not count:
        return []
    targets = []
    for i, connect in enumerate(connections):
        tail, head = contacts[i][1], contacts[i+1][0]
        if not connect or not tail or not head:
            targets.append(None)
            continue
        dx, dy = head[0]-tail[0], head[1]-tail[1]
        if not -size*.10 < dx < size*.42 or abs(dy) >= size*.25:
            targets.append(None)
        else:
            targets.append((size*.045-dx, -dy))

    def solve(axis, limit):
        shifts = [0.0]*count
        # The first form anchors the word. A penalty keeps spacing close to the source.
        for _ in range(16):
            for i in range(1, count):
                wanted = []
                if targets[i-1] is not None:
                    wanted.append(shifts[i-1]+targets[i-1][axis])
                if i < count-1 and targets[i] is not None:
                    wanted.append(shifts[i+1]-targets[i][axis])
                if wanted:
                    shifts[i] = max(-limit, min(limit, sum(wanted)/(len(wanted)+.7)))
        return shifts

    offsets = [list(p) for p in zip(solve(0, size*.06), solve(1, size*.035), strict=True)]
    if pairs:
        for i, pair in enumerate(pairs):
            tail, head = contacts[i][1], contacts[i+1][0]
            if pair not in ("ля", "аз") or not connections[i] or not tail or not head:
                continue
            # Keep the entry of я or з close to the previous stroke.
            dx = head[0]+offsets[i+1][0] - tail[0]-offsets[i][0] - size*.045
            dy = head[1]+offsets[i+1][1] - tail[1]-offsets[i][1]
            for axis, delta, limit in ((0, dx, size*.07), (1, dy, size*.08)):
                correction = max(-limit, min(limit, delta*.42))
                offsets[i][axis] += correction
                offsets[i+1][axis] -= correction
    return [tuple(p) for p in offsets]
