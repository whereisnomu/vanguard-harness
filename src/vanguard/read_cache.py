"""Deduplicate file windows already visible in the current worker context."""

import hashlib
from collections import OrderedDict


class ReadCache:
    def __init__(self, capacity=128):
        self.entries = OrderedDict()
        self.capacity = capacity

    def key(self, path, args, window):
        start, count, column = args.get("start_line", 1), args.get("line_count", 120), args.get("start_column", 1)
        if type(start) is not int or type(count) is not int or start < 1 or not 1 <= count <= 400:
            raise ValueError("Use start_line >= 1 and line_count 1..400")
        if type(column) is not int or column < 1:
            raise ValueError("start_column must be >= 1")
        with path.open("rb") as stream:
            data = stream.read(2 * 1024 * 1024 + 1)
        if len(data) > 2 * 1024 * 1024:
            raise ValueError("File exceeds 2 MiB; supply a relevant excerpt")
        return (window, str(path), start, count, column, hashlib.sha256(data).hexdigest())

    def lookup(self, key):
        return self.entries.get(key)

    def remember(self, key, call_id):
        self.entries[key] = call_id
        self.entries.move_to_end(key)
        while len(self.entries) > self.capacity:
            self.entries.popitem(last=False)
