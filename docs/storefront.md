# Storefront description (draft)

Plain words for the public template card. Not final marketing copy.

You just write. SecondBrain keeps the Obsidian vault on your computer organized for you.

A small nightly job on your computer finds new notes, downloads, and saved AI chats, copies the ordinary files into your vault, and lists anything that looks private without copying it. Secrets in those copies are masked. Your vault-keeper bot then files, tags, links, and maps what came in. You never have to drop, move, or sort files for it.

The full instructions and programs live in a public GitHub repository, pinned to a tagged release and checked with sha256 before anything is written to your computer. The template itself is a short starter skill that pulls that release and follows it. Fixes can reach you after you say yes to an update. Nothing from your vault is stored in the repository.

It works with Mac, Windows, and Linux. Built-in chat support covers ChatGPT, Claude, Codex, Grok, and Cursor. Grok Bot transcripts, Gemini, Copilot, Perplexity, and local tools come through a JSON, JSONL, or Markdown export. An hourly health check on your computer uses no AI on ordinary days and only raises a hand if a run was missed or failed. You can ask "are you working?", search your notes from chat, undo last night, and preview a merge before anything is joined.

Python 3.9 or newer, standard library only. You will be asked before a scheduled job is installed.
