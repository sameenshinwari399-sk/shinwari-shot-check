# Shinwari Shot Check

**Find out which takes changed before starting another render.** Shot Check reads a CSV shot list, compares approved layers with a saved snapshot, and prints the revisions in priority order. It runs offline with Python 3.11 or newer and uses only the standard library.

A director approves the picture for a bridge crossing. Later, a sound editor revises the footsteps. If someone accidentally replaces the approved picture with a test render, Shot Check reports the affected shot and stops before printing the work queue.

## Run the demo

From the extracted project folder, run the following command. On Windows, use `py -3` in place of `python3` if needed.

```sh
python3 shot_check.py plan examples/shots.csv examples/approved_v01.json
```

The demo uses two tiny text files as stand-ins for media. The first line should read `2 approved layers verified | 144 frames | 3 open items`.

| Priority | Layer | Action | Reason |
| --- | --- | --- | --- |
| P0 | S02/sound | DIAGNOSE FIRST | Two sync tests failed. Investigate timing before trying again. |
| P1 | S02/picture | TEST | A replacement bridge shot is ready to test. |
| P3 | S03/picture | DEFER | The alternate lens is optional. |

Try editing a **copy** of the example folder. Change a word in `approved/bridge.txt` and run the command on the copy. Expect `S02/picture: changed content` and exit code 1.

## Use your own media

1. Back up the approved takes. Copy the blank [shots.csv](shots.csv) into a private project directory. The [demo CSV](examples/shots.csv) shows how to fill it in.
2. Review each approved path and cut. Use one frame rate throughout. The ledger folder is the project root, including when you run the tool from elsewhere.
3. Take a snapshot once. Before and after each render batch, run the plan against that snapshot.

```sh
python3 shot_check.py snapshot project/shots.csv project/approved_v01.json
python3 shot_check.py plan project/shots.csv project/approved_v01.json
python3 shot_check.py plan project/shots.csv project/approved_v01.json --json
```

**If a check fails**, compare the named layer with your backup. Keep the old snapshot. After a deliberate approval, save a new CSV version, put the winning take in `approved`, clear `candidate`, mark the layer `keep`, and create a new numbered snapshot.

## Ledger reference

Each row describes a single shot layer. Save the CSV in UTF-8 and quote values containing commas. Keep the header from the template.

| Column | Meaning |
| --- | --- |
| `shot`, `layer` | Together form a unique key such as `S02/picture`. Use a lowercase `picture` layer for every shot. Avoid slashes in IDs. |
| `first`, `end` | Zero-based frames. The end is exclusive. A cut from 48 to 96 contains 48 frames. All layers of a shot share its range. Cuts start at 0 and meet without gaps or overlaps. |
| `state` | `keep` locks an existing take. `patch` keeps the approved fallback and proposes a replacement. `new` has only a proposed output. |
| `approved` | Required for keep and patch. Use a nonempty file inside the project. Leave blank for new. |
| `candidate` | Required for patch and new. Choose a distinct output path, separate from approved files, the CSV and the snapshot. Leave blank for keep. |
| `priority` | For open work, use P0 for blocking faults, P1 for key moments, P2 for polish and P3 for optional changes. |
| `fix`, `test` | Describe the revision and its observable pass condition for each open item. |
| `failed_tests` | Nonnegative attempt count for the current problem. Blank means zero. |
| `inputs`, `notes` | Optional context for the crew. These fields are not checked. |

An existing nonempty candidate always gets **REVIEW EXISTING**. Otherwise, two or more failed tests trigger **DIAGNOSE FIRST**, then P3 items get **DEFER** and the rest get **TEST**. Within each priority, tasks sort by first frame and layer key.

## Automation and limits

- `plan --json` writes a JSON object containing `approved_layers`, `frames`, and `tasks` to standard output. Errors go to standard error. Exit codes are 0 for success, 1 for a failed check, and 2 for incorrect command usage. An open queue can still return 0.
- A snapshot maps each approved key to its first frame, end frame, relative path and SHA-256 digest. It is compatible with Shinwari Studio V13.4 production kit snapshots. Keep the snapshot separately backed up. Unapproved media and notes are outside the comparison.
- The tool reads the entire approved file, so large shots can take time. Use trusted local projects and wait for writes to finish. Keep media, ledgers and snapshots private. Paths and notes can identify clients.
- Checks detect changed bytes and inconsistent ledger timing. They cannot assess picture quality, verify encoded duration, prevent overwrites by other software or restore lost files. No rendering, uploads or network calls occur.

## Development

Run `python3 -m unittest -v` from this folder. See [Contributing](CONTRIBUTING.md) for test and reporting guidelines.

This standalone utility grew out of the Shinwari Studio V13.4 production kit. It includes only the checker, tests, documentation and fictional examples. The studio engine, style collections and production media are separate.

## License

[MIT](LICENSE)
