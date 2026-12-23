# Contributing

Use a small fictional example to demonstrate a problem. Include the Python version, operating system, command, expected result and actual result. Replace private paths and client names. Never attach unreleased footage, account details or credentials.

For a change, add a regression test in `test_shot_check.py`. Keep tests offline, use temporary folders for writes, and preserve the V13.4 snapshot format. Update the README whenever a command, column or outcome changes.

Run both checks from the repository root before opening a pull request.

```sh
python3 -m unittest -v
python3 shot_check.py plan examples/shots.csv examples/approved_v01.json --json
```

Use a separate branch and describe how you tested the change. Keep generated media and local snapshots out of commits.
