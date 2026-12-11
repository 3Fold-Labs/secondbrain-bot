# SecondBrain

SecondBrain is a Grok Bot that updates your Obsidian vault automatically each night. A job on your computer copies new files from the folders you watch and turns new or updated AI chats into summary notes. Your bot files the new material, adds tags, and links it to related notes and projects.

Ask SecondBrain about a past decision or project and it answers from your vault with links to the notes it used.

[Set up SecondBrain](#get-started) · [Watch the replay](#replay-an-intake)

## From tonight’s intake to tomorrow’s report

The scheduled intake runs at 11 PM local time by default. If your computer is usually off around that time, tell the bot that and give it your preferred time to run.

Your morning report tells you what came in and what needs your attention. On Mac and Windows, the wake routine checks in once your computer is awake, starting at 5 AM by default. You can change the report time, choose what it covers, or turn it off.

![Nightly intake report](assets/screenshots/nightly-report.png)

## Replay an intake

The local dashboard shows what came in and where it landed. In this replay, 600 sample files light up across the vault as they reach their destinations.

https://github.com/user-attachments/assets/e405dae6-8834-44f5-bbad-377693e45d85

![SecondBrain vault map during a 600-file intake replay](assets/screenshots/dashboard.png)

## Tell it how you want it to work

Your bot remembers the rules you give it. Change a filing rule, add a folder, pause for a week, or ask for a routine of your own.

- “Put notes from this folder under Research.”
- “Move the nightly run to 10 PM.”
- “Send my morning report after 7 AM.”
- “Give me a Friday recap of this project.”
- “Undo last night’s intake.”

## Your files and privacy

The intake runs on your computer. It writes copies and chat summaries to your local vault and masks secrets it detects in them. The vault, dashboard, and backups are stored on your computer.

Grok processes the content your bot reads while organizing your vault or answering a question. In the default redaction mode, the bot can read the full contents of a flagged private file before writing a masked copy.

Say **“Hold private files back instead”** to have the bot list flagged files and wait for your permission before opening them. You can also tell it which files or folders to leave out. [Privacy](PRIVACY.md) · [Private file settings](docs/private-list.md)

## Get started

You’ll need access to Grok Bot, plus Obsidian and Python 3.9 or newer on the Mac, Windows, or Linux computer that holds your vault. [Grok Bot](https://grok.com/refer/bot?code=3J9ABM8KP3P3) (referral link) · [Obsidian](https://obsidian.md)

1. Add the [SecondBrain template](https://x.ai/bot/xIKs__0igb-_HNIBy0Bsq) in Grok Bot and connect the computer that holds your vault.
2. Say **“Set up SecondBrain.”** Your bot finds your vault, makes a local backup, and walks you through your first intake.
3. Your bot shows you what it filed and where to find it. It asks before installing the schedule and wake routine on your computer.

[Getting started guide](docs/getting-started.md)

![First nightly run](assets/screenshots/first-run.png)

## Bring your AI conversations

SecondBrain reads ChatGPT and Claude exports, sessions from Claude Code, Codex, and Grok, and Grok Build (previously Cursor) desktop agent transcripts. Bring in conversations from Grok Bot, Gemini, Copilot, Perplexity, and other assistants through a supported JSON, JSONL, or Markdown export. Tell your bot when you want to watch another source.

## FAQ

**Will SecondBrain use my Grok Bot allowance?**

The nightly intake, dashboard, and routine health checks run locally with no Grok Bot usage. Bot turns for filing, answering questions, and sending the morning report count toward your allowance. So do bot alerts about a missed or failed run if you turn them on. [Grok Bot usage](https://docs.grok.com/x-subscription/grok-bot)

## In this repository

Your bot fetches scripts and instructions from release tag `v0.1.0` and verifies each download by its SHA-256 checksum. It asks before installing updates. [Release tag](https://github.com/3Fold-Labs/secondbrain-bot/tree/v0.1.0) · [Checksums](SHA256SUMS)

- [Nightly intake](scripts/secondbrain_nightly.py) for file copies, chat summaries, backups, undo, and status
- [Dashboard](scripts/secondbrain_dashboard.py) and [morning wake trigger](scripts/secondbrain_wake_ping.py)
- [Scheduler templates](templates/) for macOS, Windows, and Linux
- [Starter skills](skills/), [documentation](docs/), and [tests](tests/README.md)

## License

MIT. Copyright 2026 3Fold Labs, LLC. [License](LICENSE) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)
