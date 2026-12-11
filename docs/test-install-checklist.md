# Test-install checklist

Do this on a clean account. Check each box only when you have seen the result yourself. Dates in this file are written MM/DD/YY.

Scheduler, sleep, and wake checks are listed in `docs/manual-test-checklist.md`.

## Before you start

- [ ] You are using a clean account or a throwaway copy that does not hold anyone's vault.
- [ ] You have a clean computer or account with Obsidian, or you will install Obsidian when the getting-started skill asks.
- [ ] Python 3.9 or newer can be installed if it is missing.
- [ ] You will not publish the template or change repository visibility during this test.

## Pack and pin

- [ ] The starter skills in `skills/` point at a tagged release and at sha256 values that match `SHA256SUMS` at that tag.
- [ ] A fetch of `docs/getting-started.md` at that tag matches the sha256 in the getting-started skill.
- [ ] A fetch of `scripts/secondbrain_nightly.py` at that tag matches `SHA256SUMS`.
- [ ] A deliberate wrong hash is rejected, and the bot stops without inventing the file.

## First conversation

- [ ] With no vault, the bot creates `Obsidian/SecondBrain` and tells you to open it in Obsidian. If Obsidian is missing, it waits.
- [ ] If you decline installing Python, it stops, does not write `last-run.md`, and waits.
- [ ] If you say yes, it installs the script after a sha256 check, backs up the vault, and asks before installing a scheduled job.
- [ ] If you decline the scheduler, later reviews do not nag that intake did not run.
- [ ] It runs a first intake during setup, files what came in, shows you the notes, and only then writes `last-run.md`.

## After setup

- [ ] `--check` writes nothing. A real run copies ordinary files, holds private-looking ones back, and writes a dated report plus `latest.md`.
- [ ] A second run is idempotent (nothing recopied unless a source file changed).
- [ ] `--status` prints the last run and writes nothing.
- [ ] `--undo-last --check` shows the plan, and `--undo-last` puts last night's vault-side copies back without touching originals.
- [ ] `--check-health` on an ordinary day writes `watchdog.json` and does not ping a bot.
- [ ] A generic JSON or Markdown chat export produces a summary page with secrets masked.
- [ ] Asking "what did I write about X?" uses the index and maps and cites paths.
- [ ] A merge preview is shown and nothing is merged without a yes.
- [ ] Weekly digest, unused-attachments list, and tag-merge suggestions appear when you run a weekly cleanup (or a dry run of those steps).
- [ ] No personal names, machine ids, or em dashes leaked into the vault or the reports.
