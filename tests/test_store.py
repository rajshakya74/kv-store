"""Behavior tests for every command and subprocess persistence."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from store import Store


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "data.db"
        self.now = 1000
        self.db = Store(self.path, clock=lambda: self.now)

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def cmd(self, *tokens):
        return self.db.execute(list(tokens))

    def restart(self):
        self.db.close()
        self.db = Store(self.path, clock=lambda: self.now)

    def test_strings(self):
        self.assertTrue(self.path.exists())
        self.assertIsNone(self.cmd("GET", "x"))
        self.cmd("SET", "x", "1")
        self.cmd("SET", "x", "2")
        self.restart()
        self.assertEqual(self.cmd("GET", "x"), "2")
        self.assertEqual(self.cmd("EXISTS", "x"), 1)
        self.assertEqual(self.cmd("DEL", "x"), 1)
        self.restart()
        self.assertEqual(self.cmd("EXISTS", "x"), 0)

    def test_multi_range(self):
        self.cmd("MSET", "b", "2", "a", "1", "c", "3")
        self.assertEqual(self.cmd("MGET", "a", "z"), ["1", None])
        self.assertEqual(self.cmd("RANGE", "a", "b"), ["a", "b"])
        with self.assertRaises(ValueError):
            self.cmd("MSET", "x", "1", "dangling")
        self.assertEqual(self.cmd("EXISTS", "x"), 0)

    def test_expiry(self):
        self.assertEqual(self.cmd("TTL", "x"), -2)
        self.cmd("SET", "x", "1")
        self.assertEqual(self.cmd("TTL", "x"), -1)
        self.cmd("EXPIRE", "x", "10")
        self.now += 4
        self.restart()
        self.assertEqual(self.cmd("TTL", "x"), 6)
        self.now += 6
        self.assertIsNone(self.cmd("GET", "x"))
        self.assertEqual(self.cmd("EXISTS", "x"), 0)
        self.assertEqual(self.cmd("RANGE", "a", "z"), [])

    def test_transactions(self):
        self.cmd("SET", "x", "old")
        size = self.path.stat().st_size
        self.cmd("BEGIN")
        self.cmd("SET", "x", "new")
        self.assertEqual(self.path.stat().st_size, size)
        self.assertEqual(self.cmd("GET", "x"), "new")
        with self.assertRaises(ValueError):
            self.cmd("BEGIN")
        self.cmd("ABORT")
        self.assertEqual(self.cmd("GET", "x"), "old")
        self.cmd("BEGIN")
        self.cmd("SET", "x", "committed")
        self.cmd("COMMIT")
        self.restart()
        self.assertEqual(self.cmd("GET", "x"), "committed")
        self.cmd("BEGIN")
        self.cmd("FLUSHDB")
        self.restart()
        self.assertEqual(self.cmd("GET", "x"), "committed")

    def test_hashes(self):
        self.assertEqual(self.cmd("HSET", "h", "f", "v"), 1)
        self.assertEqual(self.cmd("HSET", "h", "f", "new"), 0)
        self.restart()
        self.assertEqual(self.cmd("HGET", "h", "f"), "new")
        self.assertIsNone(self.cmd("HGET", "h", "missing"))
        self.assertEqual(self.cmd("HGETALL", "h"), [["f", "new"]])
        with self.assertRaises(ValueError):
            self.cmd("GET", "h")

    def test_lists(self):
        self.cmd("LPUSH", "l", "b")
        self.cmd("LPUSH", "l", "a")
        self.assertEqual(self.cmd("RPUSH", "l", "c"), 3)
        self.restart()
        self.assertEqual(self.cmd("LRANGE", "l", "0", "-1"), ["a", "b", "c"])
        self.assertEqual(self.cmd("LRANGE", "l", "-2", "-1"), ["b", "c"])
        self.assertEqual(self.cmd("LRANGE", "l", "0", "-4"), [])

    def test_counters(self):
        self.assertEqual(self.cmd("INCR", "n"), 1)
        self.assertEqual(self.cmd("DECR", "n"), 0)
        self.cmd("EXPIRE", "n", "20")
        self.cmd("DECR", "n")
        self.assertEqual(self.cmd("TTL", "n"), 20)
        self.cmd("SET", "bad", "text")
        with self.assertRaises(ValueError):
            self.cmd("INCR", "bad")
        self.assertEqual(self.cmd("GET", "bad"), "text")
        self.restart()
        self.assertEqual(self.cmd("GET", "n"), "-1")

    def test_flush_appends(self):
        self.cmd("SET", "x", "y")
        before = self.path.read_bytes()
        self.cmd("FLUSHDB")
        self.assertTrue(self.path.read_bytes().startswith(before))
        self.restart()
        self.assertIsNone(self.cmd("GET", "x"))

    def test_crash_tail(self):
        self.cmd("SET", "x", "saved")
        with open(self.path, "ab") as log:
            log.write(b"partial")
        self.restart()
        self.assertEqual(self.cmd("GET", "x"), "saved")
        self.cmd("SET", "y", "next")
        self.restart()
        self.assertEqual(self.cmd("GET", "y"), "next")

    def test_corruption(self):
        with open(self.path, "ab") as log:
            log.write(b"bad []\n")
        with self.assertRaises(ValueError):
            Store(self.path)

    def test_cli(self):
        script = Path(__file__).resolve().parents[1] / "main.py"

        def run(commands):
            return subprocess.run(
                [sys.executable, str(script)],
                input=commands,
                text=True,
                capture_output=True,
                cwd=self.temp.name,
                check=True,
            )

        result = run(
            'SET greeting "hello world"\nGET greeting\nBAD\nGET missing\nEXIT\n'
        )
        self.assertEqual(result.stdout.splitlines()[:2], ["OK", "hello world"])
        self.assertTrue(result.stdout.splitlines()[2].startswith("ERR "))
        self.assertEqual(result.stderr, "")
        self.assertEqual(run("GET greeting\n").stdout, "hello world\n")
        run("BEGIN\nSET greeting lost\n")
        self.assertEqual(run("GET greeting\n").stdout, "hello world\n")


if __name__ == "__main__":
    unittest.main()
