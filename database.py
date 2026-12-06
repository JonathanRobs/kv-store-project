"""An array-indexed key-value database with an append-only operation log."""

import json
import math
import os
import time
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Entry:
    """One indexed record, including its type and optional expiration."""

    key: str
    kind: str
    value: object
    expires: float | None = None


class ArrayIndex:
    """Linear search over an array; no built-in dictionary or map is used."""

    def __init__(self):
        self.entries = []

    def position(self, key):
        for i, entry in enumerate(self.entries):
            if entry.key == key:
                return i
        return -1

    def get(self, key):
        i = self.position(key)
        if i < 0:
            return None
        entry = self.entries[i]
        if entry.expires is not None and entry.expires <= time.time():
            self.entries.pop(i)
            return None
        return entry

    def put(self, entry):
        i = self.position(entry.key)
        if i < 0:
            self.entries.append(entry)
        else:
            self.entries[i] = entry

    def delete(self, key):
        i = self.position(key)
        if i >= 0:
            self.entries.pop(i)

    def keys(self):
        return sorted(entry.key for entry in self.entries.copy()
                      if self.get(entry.key) is not None)

    def apply(self, operations):
        """Replay resolved mutations rather than time-dependent commands."""
        for op in operations:
            if op[0] == "put":
                self.put(Entry(*deepcopy(op[1:])))
            elif op[0] == "delete":
                self.delete(op[1])
            elif op[0] == "clear":
                self.entries.clear()
            else:
                raise ValueError("Invalid log operation")


class AppendLog:
    """One newline-terminated JSON array per committed batch of writes."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.touch(exist_ok=True)

    def replay(self, index):
        with self.path.open("r+b") as file:
            while True:
                offset = file.tell()
                line = file.readline()
                if not line:
                    break
                if not line.endswith(b"\n"):
                    # Discard an incomplete final batch left by a crash.
                    file.truncate(offset)
                    file.flush()
                    os.fsync(file.fileno())
                    break
                index.apply(json.loads(line))

    def append(self, operations):
        if not operations:
            return
        record = (json.dumps(operations, ensure_ascii=True) + "\n").encode("utf-8")
        with self.path.open("ab") as file:
            file.write(record)
            file.flush()
            os.fsync(file.fileno())


class Database:
    """Database engine, including transaction staging and typed values."""

    def __init__(self, path="data.db"):
        self.index = ArrayIndex()
        self.log = AppendLog(path)
        self.log.replay(self.index)
        self.staged = None
        self.pending = []

    @property
    def active(self):
        return self.index if self.staged is None else self.staged

    def write(self, operations):
        if self.staged is not None:
            self.staged.apply(operations)
            self.pending.extend(operations)
        else:
            # Write ahead of the in-memory update and acknowledge after fsync.
            self.log.append(operations)
            self.index.apply(operations)

    def begin(self):
        if self.staged is not None:
            raise ValueError("Transaction already open")
        self.staged = deepcopy(self.index)
        self.pending = []

    def commit(self):
        if self.staged is None:
            raise ValueError("No active transaction")
        self.log.append(self.pending)
        self.index = self.staged
        self.abort()

    def abort(self):
        if self.staged is None:
            raise ValueError("No active transaction")
        self.staged = None
        self.pending = []

    def typed_entry(self, key, kind):
        entry = self.active.get(key)
        if entry is not None and entry.kind != kind:
            raise ValueError("Wrong value type")
        return entry

    def get(self, key):
        entry = self.typed_entry(key, "string")
        return None if entry is None else entry.value

    def put(self, key, kind, value, expires=None):
        self.write([["put", key, kind, value, expires]])

    def mset(self, pairs):
        self.write([["put", key, "string", value, None] for key, value in pairs])

    def delete(self, key):
        if self.active.get(key) is None:
            return 0
        self.write([["delete", key]])
        return 1

    def expire(self, key, seconds):
        entry = self.active.get(key)
        if entry is None:
            return 0
        if seconds <= 0:
            return self.delete(key)
        self.put(key, entry.kind, entry.value, time.time() + seconds)
        return 1

    def ttl(self, key):
        entry = self.active.get(key)
        if entry is None:
            return -2
        if entry.expires is None:
            return -1
        return max(0, math.ceil(entry.expires - time.time()))

    def range_keys(self, start, end):
        return [key for key in self.active.keys()
                if (not start or key >= start) and (not end or key <= end)]

    def hset(self, key, field, value):
        entry = self.typed_entry(key, "hash")
        fields = [] if entry is None else deepcopy(entry.value)
        added = 1
        for i, pair in enumerate(fields):
            if pair[0] == field:
                fields[i] = [field, value]
                added = 0
                break
        else:
            fields.append([field, value])
        self.put(key, "hash", fields, None if entry is None else entry.expires)
        return added

    def hgetall(self, key):
        entry = self.typed_entry(key, "hash")
        return [] if entry is None else deepcopy(entry.value)

    def hget(self, key, field):
        for name, value in self.hgetall(key):
            if name == field:
                return value
        return None

    def push(self, key, value, left):
        entry = self.typed_entry(key, "list")
        items = [] if entry is None else entry.value.copy()
        if left:
            items.insert(0, value)
        else:
            items.append(value)
        self.put(key, "list", items, None if entry is None else entry.expires)
        return len(items)

    def lrange(self, key, start, stop):
        entry = self.typed_entry(key, "list")
        if entry is None:
            return []
        items = entry.value
        size = len(items)
        start = max(0, start + size if start < 0 else start)
        stop = min(size - 1, stop + size if stop < 0 else stop)
        return items[start:stop + 1] if start <= stop else []

    def lpop(self, key):
        entry = self.typed_entry(key, "list")
        if entry is None or not entry.value:
            return None
        value = entry.value[0]
        remaining = entry.value[1:]
        if remaining:
            self.put(key, "list", remaining, entry.expires)
        else:
            self.delete(key)
        return value

    def increment(self, key, delta):
        entry = self.typed_entry(key, "string")
        value = (0 if entry is None else int(entry.value)) + delta
        self.put(key, "string", str(value), None if entry is None else entry.expires)
        return value

    def flush(self):
        # A clear marker keeps the log append-only and clears every logical key.
        self.write([["clear"]])
