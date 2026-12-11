# Private files list

The owner should be able to see and change which files are treated as private, without editing obscure config by hand.

## Where the list lives

- Mode: `private_files: redact` or `hold-back` in `wiki/_system/preferences.md` (and `secret_policy` in the intake config, which should match).
- Built-in name patterns live in the script. Extra patterns are in the config key `private_name_patterns`.
- Owner-named paths or names: `wiki/_system/private-paths.md`. Create it if missing, with a short header and one path or name pattern per line. This file is for the owner and the bot to edit together.
- Held-back rows from past runs are in `wiki/_system/seen.md` with status `held-back`.

## What to do

- "Show the private list": run `--private-list` and show the mode, extra patterns, held-back paths, and the contents of `private-paths.md`.
- "Keep this private" (a path or a name): add a line to `private-paths.md`, and if it is a name pattern add it to `private_name_patterns` in the config. Confirm with the full path or pattern. Do not open the file if they want it held back.
- "This can be filed": remove that line from `private-paths.md` and, if they also want past held-back rows filed, say you will file them on the next run (redact mode) and wait for a yes if anything is still sensitive.
- Changing mode still follows What the owner can say in secondbrain-vault-standard.
