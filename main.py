"""Line-oriented command interface for the database engine."""

import shlex
import sys

from database import Database


def show(value, missing=""):
    return missing if value is None else str(value)


def execute(db, command, args):
    """Validate command arguments and return response lines."""
    if command == "SET" and len(args) == 2:
        db.put(args[0], "string", args[1])
        return ["OK"]
    if command == "GET" and len(args) == 1:
        return [show(db.get(args[0]))]
    if command == "DEL" and len(args) == 1:
        return [str(db.delete(args[0]))]
    if command == "EXISTS" and len(args) == 1:
        return [str(int(db.active.get(args[0]) is not None))]
    if command == "MSET" and args and len(args) % 2 == 0:
        db.mset(zip(args[::2], args[1::2]))
        return ["OK"]
    if command == "MGET" and args:
        return [show(db.get(key), "nil") for key in args]
    if command == "EXPIRE" and len(args) == 2:
        return [str(db.expire(args[0], int(args[1])))]
    if command == "TTL" and len(args) == 1:
        return [str(db.ttl(args[0]))]
    if command == "RANGE" and len(args) == 2:
        return db.range_keys(*args) + ["END"]
    if command == "BEGIN" and not args:
        db.begin()
        return ["OK"]
    if command == "COMMIT" and not args:
        db.commit()
        return ["OK"]
    if command == "ABORT" and not args:
        db.abort()
        return ["OK"]
    if command == "HSET" and len(args) == 3:
        return [str(db.hset(*args))]
    if command == "HGET" and len(args) == 2:
        return [show(db.hget(*args))]
    if command == "HGETALL" and len(args) == 1:
        return [f"{field} {value}" for field, value in db.hgetall(args[0])]
    if command in ("LPUSH", "RPUSH") and len(args) == 2:
        return [str(db.push(*args, left=command == "LPUSH"))]
    if command == "LRANGE" and len(args) == 3:
        return db.lrange(args[0], int(args[1]), int(args[2]))
    if command == "LPOP" and len(args) == 1:
        return [show(db.lpop(args[0]))]
    if command in ("INCR", "DECR") and len(args) == 1:
        return [str(db.increment(args[0], 1 if command == "INCR" else -1))]
    if command == "FLUSHDB" and not args:
        db.flush()
        return ["OK"]
    raise ValueError("Unknown command or incorrect number of arguments")


def main():
    db = Database()
    for line in sys.stdin:
        try:
            parts = shlex.split(line)
            if not parts:
                continue
            command, *args = parts
            command = command.upper()
            if command == "EXIT" and not args:
                break
            responses = execute(db, command, args)
            # Even an empty response gets a newline; never buffer stdout.
            print("\n".join(responses), flush=True)
        except (ValueError, OverflowError) as exc:
            print(f"ERR {exc}", flush=True)
        except OSError as exc:
            # A failed disk write must not be acknowledged or followed by writes.
            print(f"ERR storage failure: {exc}", file=sys.stderr, flush=True)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
