""" Author: Raj Shakya
EUID: RS1789 
"""

import json
import shlex
import sys

from store import CommandError, Store


def main():
    """Return zero on normal exit or one after an unrecoverable storage error."""
    try:
        with_store()
    except (OSError, ValueError) as error:
        print(f"Fatal storage error: {error}", file=sys.stderr)
        return 1
    return 0


def write_response(command, result):
    """Print scalar or collection results using the command's wire format.
    """
    if command in ("MGET", "LRANGE", "RANGE"):
        for value in result:
            print("" if value is None else str(value), flush=True)
        if command == "RANGE":
            print("END", flush=True)
    elif isinstance(result, list):
        print(json.dumps(result, ensure_ascii=True), flush=True)
    else:
        print("" if result is None else str(result), flush=True)


def with_store():
    """Process input until EOF or EXIT and always release the database file.
    """
    db = Store()
    try:
        for line in sys.stdin:
            try:
                tokens = shlex.split(line)
            except ValueError as error:
                print(f"ERR invalid command syntax: {error}", flush=True)
                continue
            if not tokens:
                continue
            try:
                result = db.execute(tokens)
            except CommandError as error:
                print(f"ERR {error}", flush=True)
                continue
            command = tokens[0].upper()
            write_response(command, result)
            if command == "EXIT":
                break
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
