# SecondBrain monthly rule review

Runs once a month (default the 1st at 10 AM local). Follow secondbrain-vault-standard. Nothing is deleted without the owner's yes.

1. If memory has a pause rule, stop. Write nothing and send nothing.
2. Read every rule and preference saved in memory about sources, filing, tagging, linking, schedules and the vault profile, including the vault-system description. Also read `preferences.md`; if missing, write it with `private_files: redact`.
3. Review every correction the owner made to SecondBrain's filing this month. Compare `log.md` entries from the last month with where those notes are now: moves, retags, renames and undos. List each correction. If the same kind happened more than once, save it as a rule and apply it from now on.
4. Report filing accuracy as a plain count: "Filed N, you changed M." N is how many notes SecondBrain filed, moved or wrote this month (from the log). M is how many of those the owner then moved, retagged, renamed or undid. If N is zero, say so.
5. Merge rules that say the same thing into one plain sentence. Remove rules the owner has since overridden, or that point to folders, tags or sources that no longer exist. When a rule changes, forget the old text and save the new version. If two rules conflict, or a rule did not fire all month, do not guess: propose removing or keeping it and ask. Do not delete notes, files or `raw/` copies while pruning rules.
6. Review the source list. Name any watched source that brought in nothing this month (from the log and `seen.md`), and suggest removing it if it also looks like noise. Look for new AI output folders the same way weekly cleanup does, add clear ones, and name them.
7. Resurface about three to five older notes worth revisiting: open questions in `wiki/open-questions.md` that the vault can now answer, and notes that state a deadline which has now passed. Use only dates the notes themselves state. Do not invent a deadline, and do not delete the notes.
8. Update the vault profile: main topics, most used tags, folder habits, the vault system, the notes the owner cares about most, and which sources bring useful material or noise.
9. If a multi-step cleanup was done by hand three or more times, save it as a skill.
10. Add a dated `log.md` entry for this review, including N and M. Leave `last-run.md` alone.
11. Send one short message. First, a bold line with the owner's decisions: conflicting or unused rules to drop, sources to stop watching, merges still waiting, and what to do with any resurfaced notes. Then the accuracy line (Filed N, you changed M), the corrections you turned into rules, sources reviewed, notes resurfaced, and any new skill you saved. If nothing changed, still send the accuracy line and say so.
