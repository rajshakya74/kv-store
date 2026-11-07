"""Line-oriented CLI. Standard output contains responses only."""

import json
import shlex
import sys

from store import Store


def main():
    try:
        with_store()
    except (OSError, ValueError) as error:
        print(f"Fatal storage error: {error}", file=sys.stderr)
        return 1
    return 0


def with_store():
    db = Store()
    try:
        for line in sys.stdin:
            try:
                tokens = shlex.split(line)
                if not tokens:
                    continue
                result = db.execute(tokens)
                if isinstance(result, list):
                    output = json.dumps(result, ensure_ascii=True)
                elif result is None:
                    output = "(nil)"
                else:
                    output = str(result)
                print(output, flush=True)
                if tokens[0].upper() == "EXIT":
                    break
            except ValueError as error:
                print(f"ERR {error}", flush=True)
    finally:
        # Uncommitted changes were never written and are discarded on close.
        db.close()


if __name__ == "__main__":
    sys.exit(main())
