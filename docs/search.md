# Search the vault from chat

Use this when the owner asks a question about their notes, for example "what did I write about pricing last month?"

1. If the Obsidian CLI is available (memory/README; secondbrain-vault-standard), search with `obsidian search` and `obsidian search:context` using the owner's words and close synonyms. Read the output; the command can exit 0 even when it failed. If the CLI is unavailable, fall back to starting with `wiki/index.md`, `wiki/graph-map.md`, and the topic maps under `wiki/`.
2. Open only the notes those results or maps point to, plus any daily note in the date range they named. Prefer `obsidian read` when the CLI is available; otherwise open the files directly. Do not walk the whole vault and do not dump file lists into chat.
3. Answer in plain words, with the full path of each note you used, and a short quote or paraphrase when it helps. Prefer the owner's wording over yours.
4. If the index and maps are stale, say so, search a little further in the obvious folders, and mention that the next weekly cleanup will refresh the maps.
5. Never open a held-back private file, a file in a hidden backup folder, or an outside original just to answer a search. If the answer likely sits in a held-back file, list the path and wait.
6. Do not invent a note that is not there. If you cannot find it, say what you checked.
