# Tests

Custom runner for `scripts/secondbrain_nightly.py`, standard library only.

From the repository root. The runner writes a scratch vault under the system temp directory (`secondbrain-tests`), or under `SB_TEST_ROOT` if that is set:

```
python3 -I tests/run_tests.py
```

Or, from any machine:

```
SB_TEST_ROOT=/tmp/secondbrain-tests python3 -I tests/run_tests.py
```

The suite covers a first intake, private-file hold-back, secret masking, `--check`, `--backlog`, `--probe-access`, `--max-files`, `--version`, `--config`, `--status`, `--check-health`, resume after an interrupted run, generic chat intake, `--list-unused-attachments`, `--backup-vault`, `--undo-last`, the run lock, and a check that the docs prefer the Obsidian CLI with file fallback while the nightly script never calls it.

Pinned sha256 values in `docs/` and `skills/` match the files they name:

```
python3 -I tests/test_pinned_hashes.py
```

Tool attribution checks (folder hints, `tool_rules`, `Other AI` default):

```
python3 -I tests/test_tool_attribution.py
```
