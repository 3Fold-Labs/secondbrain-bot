# Changelog

## v0.1.0 - 12/10/2026

First public release. Public numbering starts at 0.1.0. The internal builds below are not newer than this release.

This repository is the SecondBrain template: the programs a vault-keeper bot installs on the owner's computer, and the full skill instructions that bot follows. A nightly job copies new ordinary files into an Obsidian vault, lists private-looking files without copying them, masks secrets, and writes a summary page for each new or grown AI chat. The bot then files, tags, links, and maps what came in. A local dashboard shows what the intake brought in. An optional wake ping asks the bot to check the previous night the first time the computer is really awake after 5 AM by default. Scheduler templates are included for Mac, Windows, and Linux.

The canonical pin is release tag `v0.1.0`. Fetched files are checked against `SHA256SUMS` at that tag. The nightly script, the wake ping script, and the dashboard report `0.1.0`. Scripts on the owner's computer do not update themselves. A newer tag is fetched only after the owner says yes.
