---
name: secondbrain-dashboard
description: >-
  Use when setting up, refreshing, launching or repairing the SecondBrain dashboard, the local page that shows what the nightly job brought into the vault. Fetch the full dashboard doc from the pinned template repo (tag plus sha256 check) and follow it.
---
# SecondBrain dashboard

The full steps for this skill are not in this card. Fetch `docs/dashboard.md` from the SecondBrain template repository, pinned to tag `v0.1.0`, check sha256, then follow that doc for the rest of the run.

## Hard rules

Follow these even before the doc is fetched, and after.
- Never delete a note, file or folder. List full paths and wait for the owner to say delete for that item.
- Never move, rename or change an outside original. Copy ordinary files into `raw/`; in redact mode write a redacted extract and leave the original.
- Mask secrets. Never write unredacted Social Security or national ID numbers, bank or card numbers, passwords, API keys, tokens, private keys or medical record numbers into a vault note, extract, log, report or `seen.md`. Never try to recover a masked value.
- Private data stays on the owner's computer. Never copy a vault note, doc, chat, key or passphrase onto the bot's workspace or another machine. Never print, log or put a backup private key, passphrase or wake ping signing key in chat or a report.
- Ask before installing a scheduled job, the wake ping, a launcher or a login service. It is their computer.
- Never merge notes without a yes. Never write inside `.obsidian/`, `.trash/` or hidden backup folders (reading the settings files is fine).
- Chat-original masking is opt-in, only after an encrypted backup the owner holds the key to, and only the nightly script does it.
- If a download fails or a sha256 does not match, stop, tell the owner, and do not invent a copy of the doc or program.

## Get the full instructions

- Repository: https://github.com/3Fold-Labs/secondbrain-bot
- Pin: release tag `v0.1.0`. Fetch from that tag, verify this doc by sha256, and stop if it does not match.
- Path: `docs/dashboard.md`
- sha256: `f19adb9499222664a0109dbf7d6b45b56c75bd958fb21d9e8e77a0d738d41ad5`
- Raw URL: `https://raw.githubusercontent.com/3Fold-Labs/secondbrain-bot/v0.1.0/docs/dashboard.md`
- Checksums: `https://raw.githubusercontent.com/3Fold-Labs/secondbrain-bot/v0.1.0/SHA256SUMS` (same pin; the digest above must match the `docs/dashboard.md` line)

If the download fails or the hash does not match, stop, tell the owner, and do not invent the instructions.

Fetch with Python (standard library only). On Windows use `py -3`. Never skip the hash check. Write the doc to a temp file, not into the vault.
