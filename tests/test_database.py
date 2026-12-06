"""Exercise the public command interface and recovery using subprocesses."""

import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from database import Database

MAIN = Path(__file__).resolve().parents[1] / "main.py"


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)

    def run_cli(self, *commands):
        result = subprocess.run(
            [sys.executable, str(MAIN)],
            input="\n".join(commands) + "\nEXIT\n",
            text=True, capture_output=True, cwd=self.path, timeout=10, check=True,
        )
        self.assertEqual(result.stderr, "")
        return result.stdout.splitlines()

    def test_set_get_and_overwrite(self):
        self.assertEqual(self.run_cli("SET a first", "GET a", "SET a second",
                                      "GET a", "GET missing"),
                         ["OK", "first", "OK", "second", ""])
        self.assertTrue((self.path / "data.db").is_file())
        self.assertEqual(self.run_cli("GET a"), ["second"])

    def test_delete_and_exists(self):
        self.assertEqual(self.run_cli("SET a value", "EXISTS a", "DEL a",
                                      "EXISTS a", "DEL a", "GET a"),
                         ["OK", "1", "1", "0", "0", ""])
        self.assertEqual(self.run_cli("EXISTS a"), ["0"])

    def test_multi_and_range(self):
        self.assertEqual(self.run_cli("MSET c 3 a 1 b 2 d 4", "MGET b a x",
                                      "RANGE b d", 'RANGE "" b', 'RANGE c ""'),
                         ["OK", "2", "1", "nil", "b", "c", "d", "END",
                          "a", "b", "END", "c", "d", "END"])

    def test_expiration_across_restart(self):
        self.assertEqual(self.run_cli("SET a value", "TTL a", "EXPIRE a 1", "GET a"),
                         ["OK", "-1", "1", "value"])
        time.sleep(1.1)
        self.assertEqual(self.run_cli("TTL a", "GET a", "EXISTS a"), ["-2", "", "0"])
        self.assertEqual(self.run_cli("SET a new", "TTL a"), ["OK", "-1"])

    def test_transactions(self):
        self.assertEqual(self.run_cli("SET a old", "BEGIN", "SET a new", "GET a",
                                      "ABORT", "GET a", "BEGIN", "MSET a final b yes",
                                      "COMMIT"),
                         ["OK", "OK", "OK", "new", "OK", "old", "OK", "OK", "OK"])
        self.assertEqual(self.run_cli("MGET a b"), ["final", "yes"])
        self.run_cli("BEGIN", "DEL a")
        self.assertEqual(self.run_cli("GET a"), ["final"])

    def test_hashes(self):
        self.assertEqual(self.run_cli("HSET h a one", "HSET h b two", "HSET h a new",
                                      "HGET h a", "HGETALL h"),
                         ["1", "1", "0", "new", "a new", "b two"])
        self.assertEqual(self.run_cli("HGET h b"), ["two"])

    def test_lists(self):
        self.assertEqual(self.run_cli("LPUSH l one", "RPUSH l two", "LPUSH l three",
                                      "LRANGE l 0 -1", "LRANGE l -2 -1", "LPOP l"),
                         ["1", "2", "3", "three", "one", "two", "one", "two", "three"])
        self.assertEqual(self.run_cli("LRANGE l 0 -1"), ["one", "two"])

    def test_counters_and_invalid_input(self):
        self.assertEqual(self.run_cli("INCR n", "INCR n", "DECR n", "GET n"),
                         ["1", "2", "1", "1"])
        self.assertEqual(self.run_cli("DECR n"), ["0"])
        self.assertTrue(self.run_cli("SET incomplete")[0].startswith("ERR"))
        self.assertEqual(self.run_cli('SET a "hello world"', "GET a"),
                         ["OK", "hello world"])

    def test_flush_is_persistent(self):
        self.run_cli("SET a one", "HSET h f v", "LPUSH l one")
        self.assertEqual(self.run_cli("BEGIN", "FLUSHDB", "ABORT", "EXISTS h"),
                         ["OK", "OK", "OK", "1"])
        self.assertEqual(self.run_cli("FLUSHDB", "RANGE a z"), ["OK", "END"])
        self.assertEqual(self.run_cli("EXISTS a", "EXISTS h", "EXISTS l"),
                         ["0", "0", "0"])

    def test_torn_log_recovery(self):
        path = self.path / "data.db"
        db = Database(path)
        db.put("a", "string", "safe")
        with path.open("ab") as file:
            file.write(b'[["put","a","string","incomplete"')
        db = Database(path)
        self.assertEqual(db.get("a"), "safe")
        db.put("b", "string", "next")
        self.assertEqual(Database(path).get("b"), "next")

    def test_kill_after_acknowledgment(self):
        process = subprocess.Popen([sys.executable, str(MAIN)], cwd=self.path,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
        try:
            process.stdin.write("SET durable value\n")
            process.stdin.flush()
            self.assertEqual(process.stdout.readline().strip(), "OK")
            process.stdin.write("BEGIN\nSET uncommitted value\n")
            process.stdin.flush()
            self.assertEqual(process.stdout.readline().strip(), "OK")
            self.assertEqual(process.stdout.readline().strip(), "OK")
        finally:
            process.kill()
            process.communicate(timeout=5)
        self.assertEqual(self.run_cli("GET durable", "GET uncommitted"), ["value", ""])


if __name__ == "__main__":
    unittest.main()
