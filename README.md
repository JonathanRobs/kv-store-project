# Simple Key-Value Store

A single-process Python database for command-line use. Requires Python 3.10 or newer; no third-party runtime dependencies.

## Run

```sh
python main.py
```

Type commands one per line; `EXIT` or end-of-file stops the program. No startup banner or prompt is printed so automated tools can read the responses. For example:

```text
SET name Alex
OK
GET name
Alex
EXISTS name
1
EXIT
```

## Commands

| Command | Response |
| --- | --- |
| `SET key value` | OK; replaces an existing value and clears its TTL |
| `GET key` | Value or blank line if missing |
| `DEL key` / `EXISTS key` | 1 for success/present, 0 otherwise |
| `MSET k1 v1 k2 v2` | OK; writes a batch |
| `MGET k1 k2` | One value per line, `nil` for missing keys |
| `EXPIRE key seconds` | 1 if key exists, 0 otherwise |
| `TTL key` | Remaining seconds, -1 if persistent, -2 if missing |
| `RANGE start end` | Sorted keys, inclusive bounds, then END; use `""` for an unbounded side |
| `BEGIN` / `COMMIT` / `ABORT` | OK, or ERR for invalid transaction state |
| `HSET hash field value` | 1 for new field, 0 for replacement |
| `HGET hash field` | Field value or blank |
| `HGETALL hash` | Field and value per line |
| `LPUSH key value` / `RPUSH key value` | New list length |
| `LRANGE key start stop` | One item per line, inclusive indices; negative indices count from end |
| `LPOP key` | First list item, or blank if empty |
| `INCR key` / `DECR key` | New integer value, starting at zero if missing |
| `FLUSHDB` | OK; clears all logical keys |
| `EXIT` | Terminates the process |

Double or single quotes can enclose values containing spaces. Invalid commands and incompatible value types produce an ERR response. Commands are case insensitive; keys and values are case sensitive.

## Design

- `ArrayIndex` stores records in a Python list and scans it linearly. Hash fields are also stored as lists of pairs. No dictionary is used for indexing.
- `data.db` contains newline-delimited JSON batches of resolved mutations. The engine appends, flushes and calls `fsync` before acknowledging a normal write. Startup replays the log in order, giving last-write-wins behavior. An incomplete trailing batch is discarded on recovery.
- Expiration uses absolute wall-clock timestamps and lazy removal, so expired keys stay expired after restart. SET replaces the old record, including its expiry.
- Transactions use a staged copy of the index. Reads see staged changes; COMMIT appends one batch; ABORT or exit without commit discards staged changes.
- FLUSHDB appends a clear marker rather than truncating the file, preserving the append-only design. Old log records are not securely erased.
- The project is intended for a single process accessing one local database file at a time. There is no multi-process locking, replication, or log compaction.

## Tests and linting

```sh
python -m unittest discover -s tests -v
python -m pip install ruff
python -m ruff check .
```

GitHub Actions runs these checks on pushes and pull requests. Tests use temporary database files and cover restart, transaction rollback, interrupted writes, expiration and all required command families.

## Gradebot

Select Project 1, the project root directory, and the run command `python -u main.py`. Use the instructor-provided Gradebot version. Save the actual rubric screenshot as `gradebot_screenshot.png` in the root directory, with your EUID visible. Commit it and tag the final version `project`.
