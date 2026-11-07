# Persistent key value store

Python 3.10 or newer. No runtime dependencies.

## Run

From this directory run

```sh
python main.py
```

On Windows use `py main.py` if `python` is unavailable. The working directory determines where `data.db` is created. There is no prompt or startup banner. Every nonempty command produces one flushed output line. Commands are case insensitive. Keys and values are case sensitive. Use quotes for values containing spaces. EOF and EXIT close the program and discard any uncommitted transaction.

```text
SET name "Raj Shakya"
GET name
MSET a 1 b 2
MGET a b missing
BEGIN
SET a changed
ABORT
GET a
EXIT
```

## Command responses

| Command | Response and behavior |
| --- | --- |
| SET key value | OK. Replaces any previous type and removes its TTL |
| GET key | Value or (nil) |
| DEL key | 1 when removed or 0 when absent |
| EXISTS key | 1 when present or 0 when absent |
| MSET key value ... | OK. Requires one or more complete pairs |
| MGET key ... | JSON array in requested order with null for missing values |
| EXPIRE key seconds | 1 when set or 0 when absent. Integer seconds. Zero or negative expires immediately |
| TTL key | Remaining seconds rounded upward. -1 for no expiration. -2 for absent or expired |
| RANGE start end | JSON array of sorted keys with both boundaries included |
| BEGIN | OK. Starts one transaction with read access to pending writes |
| COMMIT | OK after the complete transaction reaches disk |
| ABORT | OK. Restores the state from BEGIN |
| HSET hash field value | 1 for a new field or 0 for an overwritten field |
| HGET hash field | Value or (nil) |
| HGETALL hash | JSON array of field and value pairs sorted by field |
| LPUSH key value | List length after prepending |
| RPUSH key value | List length after appending |
| LRANGE key start stop | JSON array. Inclusive stop. Negative indexes count from the end |
| INCR key | Updated integer. An absent key starts at zero |
| DECR key | Updated integer. An absent key starts at zero |
| FLUSHDB | OK. Makes the logical database empty |
| EXIT | OK and closes the process |

Empty collections return `[]`. Invalid commands and type errors return `ERR` followed by a description without stopping the process. Hashes and lists share the main key namespace with strings. Numeric operations reject noninteger strings and preserve existing expiration. Nested transactions are rejected. COMMIT and ABORT require an active transaction.

## Storage and indexing

The in memory index is a custom linear list of entries. Hash fields also use linear lists. No dictionary or map is used to hold database keys or fields. Reads take linear time in the number of keys.

Each successful mutation outside a transaction appends one checksummed JSON array snapshot to `data.db`. This simple design deliberately trades disk space and write speed for easy inspection and atomic transaction replay. Each write is flushed and synchronized with `os.fsync` before success is printed. A transaction buffers its changes in memory and appends one complete record at COMMIT. ABORT never appends the pending changes.

Startup replays the records in order. The last complete snapshot wins. Expiration is stored as an absolute timestamp so it survives restart. Reads filter expired entries. Snapshots may still contain expired records until they are replaced or the database is flushed.

A crash may leave an incomplete final line. Startup truncates only that incomplete tail before accepting future writes. Complete records with invalid checksums are rejected. A lost response after a successful disk write does not imply the write was lost.

FLUSHDB appends an empty snapshot rather than truncating the file. This preserves the append only requirement. Historical bytes remain on disk. This program supports a single process per database file. It does not provide concurrent process locking or log compaction.

## Tests and linting

```sh
python -m unittest discover -s tests -v
python -m pip install -r requirements-dev.txt
python -m ruff check .
python -m ruff format --check .
```

GitHub Actions runs the test suite and both Ruff checks on pushes and pull requests. Tests cover every required command plus real CLI piping and restarts. They also cover expiry across restart and recovery from an interrupted final append.

## Gradebot and submission

Gradebot itself and its exact output contract were not included with the assignment. The response formats above are explicit implementation choices and must be verified with the actual tester before submission. Internal tests are not a Gradebot score.

1. Create a public GitHub repository and push this project.
2. Open the provided Gradebot tester and select the assigned project suite.
3. Set the work directory to this folder and the command to `python main.py`.
4. Run the full suite and correct any protocol differences it reports.
5. Capture the real rubric table with your EUID visibly included. Save the actual image as `gradebot_screenshot.png` in this folder. Do not substitute a fabricated screenshot.
6. Commit the screenshot and any final fixes. Push the final commit.
7. Tag that exact commit with `project` and push the tag.
8. Submit the public repository URL. Confirm its files can be viewed while signed out.

```sh
git add .
git commit -m "Add verified Gradebot screenshot and final changes"
git tag project
git push origin main
git push origin project
```

The screenshot and final submission tag are intentionally pending actual Gradebot verification. Add your EUID to your submission materials before uploading them.
