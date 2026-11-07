"""Persistent store using a linear index and checksummed append-only snapshots."""

import copy
import hashlib
import json
import math
import os
import time


class Store:
    """Entries are [key, type, payload, absolute expiration or None]."""

    def __init__(self, path="data.db", clock=time.time):
        self.clock = clock
        self.entries = []
        self.backup = None
        self.file = open(path, "a+b")
        try:
            self.file.seek(0)
            good_end = 0
            for line in self.file:
                if not line.endswith(b"\n"):
                    # A crash can interrupt the final append. Discard only that tail.
                    self.file.truncate(good_end)
                    break
                digest, payload = line[:-1].split(b" ", 1)
                if hashlib.sha256(payload).hexdigest().encode() != digest:
                    raise ValueError("database checksum mismatch")
                self.entries = json.loads(payload)
                good_end = self.file.tell()
            self.file.seek(0, os.SEEK_END)
        except BaseException:
            self.file.close()
            raise

    def close(self):
        self.file.close()

    def find(self, key):
        for entry in self.entries:
            if entry[0] == key:
                if entry[3] is not None and entry[3] <= self.clock():
                    return None
                return entry
        return None

    def put(self, key, kind, value, expires=None):
        self.entries = [e for e in self.entries if e[0] != key]
        self.entries.append([key, kind, value, expires])

    def persist(self):
        payload = json.dumps(
            self.entries, ensure_ascii=True, separators=(",", ":")
        ).encode()
        record = hashlib.sha256(payload).hexdigest().encode() + b" " + payload + b"\n"
        self.file.write(record)
        self.file.flush()
        os.fsync(self.file.fileno())

    @staticmethod
    def typed(entry, kind):
        if entry is not None and entry[1] != kind:
            raise ValueError("WRONGTYPE")

    def execute(self, tokens):
        """Validate first and restore memory if a command fails."""
        if not tokens:
            return None
        previous = copy.deepcopy(self.entries)
        try:
            result, changed = self.dispatch(tokens[0].upper(), tokens[1:])
        except (ValueError, IndexError):
            self.entries = previous
            raise
        if changed and self.backup is None:
            # I/O failures are fatal. Never acknowledge an unpersisted mutation.
            self.persist()
        return result

    def dispatch(self, cmd, args):
        n = len(args)
        if cmd in ("BEGIN", "COMMIT", "ABORT", "FLUSHDB", "EXIT"):
            if n:
                raise ValueError("wrong number of arguments")
            if cmd == "BEGIN":
                if self.backup is not None:
                    raise ValueError("transaction already active")
                self.backup = copy.deepcopy(self.entries)
            elif cmd == "COMMIT":
                if self.backup is None:
                    raise ValueError("no active transaction")
                self.persist()
                self.backup = None
            elif cmd == "ABORT":
                if self.backup is None:
                    raise ValueError("no active transaction")
                self.entries, self.backup = self.backup, None
            elif cmd == "FLUSHDB":
                self.entries = []
                return "OK", True
            return "OK", False
        if cmd == "MSET":
            if not n or n % 2:
                raise ValueError("expected key value pairs")
            for i in range(0, n, 2):
                self.put(args[i], "string", args[i + 1])
            return "OK", True
        if cmd == "MGET":
            if not n:
                raise ValueError("expected keys")
            values = []
            for key in args:
                entry = self.find(key)
                self.typed(entry, "string")
                values.append(None if entry is None else entry[2])
            return values, False
        if cmd == "RANGE":
            if n != 2:
                raise ValueError("expected start end")
            return sorted(
                e[0]
                for e in self.entries
                if args[0] <= e[0] <= args[1] and self.find(e[0])
            ), False
        one = ("GET", "DEL", "EXISTS", "TTL", "HGETALL", "INCR", "DECR")
        two = ("SET", "EXPIRE", "HGET", "LPUSH", "RPUSH")
        three = ("HSET", "LRANGE")
        if not (
            (cmd in one and n == 1)
            or (cmd in two and n == 2)
            or (cmd in three and n == 3)
        ):
            raise ValueError("unknown command or wrong number of arguments")
        key = args[0]
        entry = self.find(key)
        if cmd == "SET":
            self.put(key, "string", args[1])
            return "OK", True
        if cmd == "GET":
            self.typed(entry, "string")
            return None if entry is None else entry[2], False
        if cmd == "DEL":
            self.entries = [e for e in self.entries if e[0] != key]
            return int(entry is not None), entry is not None
        if cmd == "EXISTS":
            return int(entry is not None), False
        if cmd == "EXPIRE":
            seconds = int(args[1])
            if entry is None:
                return 0, False
            entry[3] = self.clock() + seconds
            return 1, True
        if cmd == "TTL":
            if entry is None:
                return -2, False
            return -1 if entry[3] is None else math.ceil(entry[3] - self.clock()), False
        if cmd in ("INCR", "DECR"):
            self.typed(entry, "string")
            value = "0" if entry is None else entry[2]
            if (
                not value
                or not value.lstrip("-").isascii()
                or not value.lstrip("-").isdigit()
            ):
                raise ValueError("value is not an integer")
            value = int(value) + (1 if cmd == "INCR" else -1)
            self.put(key, "string", str(value), None if entry is None else entry[3])
            return value, True
        if cmd.startswith("H"):
            self.typed(entry, "hash")
            fields = [] if entry is None else entry[2]
            if cmd == "HGETALL":
                return sorted(fields), False
            field = next((f for f in fields if f[0] == args[1]), None)
            if cmd == "HGET":
                return None if field is None else field[1], False
            is_new = field is None
            if is_new:
                fields.append([args[1], args[2]])
            else:
                field[1] = args[2]
            self.put(key, "hash", fields, None if entry is None else entry[3])
            return int(is_new), True
        self.typed(entry, "list")
        values = [] if entry is None else entry[2]
        if cmd == "LRANGE":
            start, stop = int(args[1]), int(args[2])
            if start < 0:
                start += len(values)
            if stop < 0:
                stop += len(values)
            return values[max(start, 0) : stop + 1] if stop >= 0 else [], False
        if cmd == "LPUSH":
            values.insert(0, args[1])
        else:
            values.append(args[1])
        self.put(key, "list", values, None if entry is None else entry[3])
        return len(values), True
