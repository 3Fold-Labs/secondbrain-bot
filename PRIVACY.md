# Privacy

SecondBrain runs on the owner's computer. The vault, the intake script, the dashboard, and the health check all stay there. This repository holds programs and instructions, not anyone's notes.

## What is read

- The nightly script reads files in the watched folders the owner configured (usually Downloads, Desktop, Documents, and optional AI chat folders or exports). It copies ordinary files into `raw/` inside the vault. It never copies a private-looking file; it lists the path and records it as held-back.
- It scans copies and chat summaries for secrets (API keys, tokens, passwords, private keys, account numbers) and replaces them with `[REDACTED-KEY:<pattern>]`. It never tries to recover a masked value.
- Chat originals are left alone unless the owner later says yes to masking them, and only after an encrypted backup the owner holds the key to. The bot never sees that private key or passphrase.
- The dashboard reads only SecondBrain's own reports and a few vault system files listed in `docs/dashboard.md`. It sends nothing anywhere.
- The hourly health check reads the job's own `health.json` on the owner's computer. On an ordinary day it writes a status file and stops. It does not call a bot or send vault contents.
- Filing a document means a vault-keeper bot may open the text so it can write a note. That text is sent to the AI that runs the bot. Judge privacy first from name, folder and extension.

## What stays on the owner's computer

- The vault, including `raw/` copies, reports, the dashboard page, and manifests
- The script, its config, state, health files, and any vault backup made with `--backup-vault` (default `~/SecondBrain-backups`)
- Wake ping signing keys and webhook URLs (file mode 600 on Unix; never printed)
- Chat originals and any encrypted backup of them

Nothing in this repository is an owner's vault. A new install pins a tagged release and checks sha256 before a program is written to their computer.

## What the owner can change

They can say "hold private files back instead", "show the private list", or name a path to keep private. See `docs/private-list.md`.
