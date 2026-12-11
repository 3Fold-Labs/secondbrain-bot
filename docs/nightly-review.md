# SecondBrain nightly review

The nightly review runs every night (default 11 PM local) on its own. A separate morning check reports last night's intake when the owner's computer first wakes after 5 AM by default; that check is triggered by a webhook, not a timer. If they ask, move the review or set `morning_hour` to another hour from 0 to 23. The owner never drops, moves, sorts or tags anything. Follow secondbrain-vault-standard for layout, note format, the owner's system, safety, last-run rules and what the owner can say.
Prefer the Obsidian CLI when memory/README says it is available, as secondbrain-vault-standard describes (`search`, `search:context`, `read`, `properties`, `property:set`, `tags`, `backlinks`, `links`, and, when Automatically update internal links is on, `move` and `rename`). If the CLI is unavailable, the app is closed, or a command fails, fall back to ordinary file reads and edits. The nightly intake script never calls the CLI.

## 1. Get oriented
If memory has a pause rule, stop. Write nothing and send nothing.
Reread the vault's README.md and instruction files, and your saved rules, source list and vault profile. Read `last-run.md`, `seen.md`, `hot-cache.md` and `preferences.md`. If preferences.md is missing, treat the mode as `redact` and write that default as secondbrain-vault-standard describes.
If the owner's computer is off or unreachable at review time, the run can't reach the vault. Nothing is lost: the intake script picks up everything since the last finished run the next time the computer is on, and the morning check runs when the wake ping arrives, not on a later clock schedule.

## 2. Read the intake report, then find new vault notes
Do not walk Downloads, Desktop, Documents or other watched sources yourself. The nightly script already did that.
- Intake reports: read every report in `wiki/_system/nightly/` (`YYYY-MM-DD.md` and `YYYY-MM-DD-HHMM.md`, plus any `-N` suffix) whose `finished` time is at or after the previous `nightly` entry in `log.md` (treat an older `morning` entry as the prior marker if there is no `nightly` entry yet; on the first review, use setup's entry). Order them by `finished`; on a tie, plain `YYYY-MM-DD.md` first, then `-HHMM`, then `-HHMM-N`. Login runs, re-runs and setup's first run each write their own report. `latest.md` is only a pointer to the most recent run, so do not read it as well (that would double-count). Skip any doc already filed: a `log.md` line names its original path, or a note's `original` property matches it (weekly files its own `--backlog` report). If the owner declined the scheduler (`scheduler_installed: no` in memory or `preferences.md`), do not say the intake job did not run, and do not send a daily reminder about it; still tidy vault notes below. If the scheduler is installed and no report exists, or the newest `finished` time is more than about 26 hours old, say the intake job did not run (the computer may have been off) and that the script will catch up next time it runs. About 26 hours marks a missed intake night; a report from earlier the same evening is not stale. Do not scan the computer yourself, and do not write `last-run.md`. Still tidy vault notes below.
- Copied: each path under `## Copied` already has a file in `raw/`. File, tag, link and map those items (section 3). The script already recorded `copied` in `seen.md`.
- Private: each path under `## Private` was not copied. The script recorded `held-back` with detail `private`. Handle it per `private_files` (section 3).
- Masked secrets: those copies already have each secret replaced with `[REDACTED-KEY:<pattern>]`. File them like any copy; never try to recover a masked value.
- Chats: each line under `## Chats` is a summary page the script already wrote in `wiki/sources/` with `tool:` and `project:`. Do not rewrite its summary. Link it from the right project note and map, add links under its `## Related` (keep the script's report link), and add it to `wiki/index.md`. If the project is empty or `Multiple projects` and the summary makes it clear, set `project:` to the right name; the dashboard uses it. Lines starting `skipped` are chats with nothing to summarize.
- Chat originals masked in place: copy the first line (scanned, masked, skipped, errors, backup file) into your report. Any ERROR line goes in the bold line at the top.
- Chats to wrap up: copy each line into your report as is.
- Items table: the project and tool for every item. Use it for the project and tool counts in your report.
- Health: also read `health.json` and `watchdog.json` in the script's app folder (path saved in memory). If the run failed, got stuck, or the watchdog shows a problem, say so in the bold line at the top.
- Skipped and Errors: note skipped files and any errors (including a permission-denied source) in your report to the owner. Do not retry a skipped installer, archive or throwaway.
- Caught up on N missed nights: if the report opens with that line, keep it for your own report. N is already counted by the script.
- In the vault: every note created or changed anywhere except in `raw/`, `.obsidian/`, `.trash/`, `wiki/_system/` and hidden backup folders. Leave out files SecondBrain itself wrote (listed in any `log.md` entries since `last-run.md`) unless the file changed again after that entry. Leave out plugin-managed files, `.canvas`, `.base`, templates, folder notes, daily notes and leftover `.tmp` files. Also tidy Untitled notes and notes sitting loose at the vault root or in the default new-note folder, even if they predate the last run; this is not a reason to rewrite every older note. Never treat a sync conflict copy as loose. Skip any note modified in the last 15 minutes and log it as `skipped-open`. Also pick up every note logged as `skipped-open` in the previous nightly entry, even though it is older than `last-run.md`.
- If nothing new turns up (empty intake report, no vault notes to tidy), the report missed no nights, and setup's `created` date in `last-run.md` is more than 7 local days ago, stop without messaging the owner. Leave `last-run.md` as the script left it.

## 3. File each outside doc from the report
Follow Sources and Owner's system in secondbrain-vault-standard. Do not copy an ordinary file again; the script already copied it into `raw/`.
1. For a copied file, read the copy in `raw/` (and the original path from the report if needed). For a PDF, image or screenshot, pull out the text or describe what it shows. If an AI assistant made it, judge it by what's actually in it.
2. For a private-looking file, follow the preference. In redact mode, open the original (the AI reads the full text to mask values; do not pretend otherwise). Leave the original where it is. Write a redacted extract into `raw/MM-DD-YY/` as the standard describes, and change that file's `seen.md` status from `held-back` to `redacted` with the kinds of fields masked. If the file is mostly secrets, write the stub the standard describes and still change the `seen.md` line to `redacted`. In hold-back mode, do not open the file; leave the `held-back` line, list each full path in your report, and wait for a yes.
3. Decide its type and two to five tags, reusing the vault's existing tags.
4. If a note on the same subject already exists (check the maps and `wiki/index.md` first), add the new material under a dated heading and keep what's there, but only if that note was not written by the owner. If the existing note is the owner's, make a new note and link the two.
5. Otherwise write a new note in the right folder (the owner's system first, then Where notes go) with full frontmatter, a short summary and the body. Write to a `.tmp` file in that folder and rename it over the target.
6. Link it in the vault's link style, add it to the right map, and put anything it only implies (a date, deadline or number) in `wiki/open-questions.md` in the source's own words.

## 4. Tidy each new or changed note
Follow Notes and Owner's system in secondbrain-vault-standard.
1. If the owner wrote it, keep every word. Add only what's missing, by merging frontmatter as the standard describes, and a `## Related` section with real links. Do not add a second `## Related`. Do not rename their properties or reformat Dataview fields.
2. If it's loose, rename it into the folder that fits and update links. Rename Untitled only when the content makes the title obvious. If that title is taken, pick a distinct one or leave it Untitled and say so. A note the owner put in a folder stays put.
3. If another assistant wrote it inside the vault, check what's actually in it, then fix its frontmatter and links and file it like any loose note.
4. Add it to the right map. If three or more notes now share a topic that has no map, create one and link it from `00 Start Here`.
5. If a note looks like a sync conflict copy, or contains git conflict markers, leave it and list it. Never delete it.

## 5. Update the system files
- `wiki/index.md`: add every note you filed or made.
- `wiki/log.md`: a dated entry in the format in secondbrain-vault-standard, listing each item, where it came from, where it went, and every file SecondBrain wrote or moved.
- `wiki/open-questions.md`, `hot-cache.md` and `seen.md` (the script already wrote `copied`, `skipped` and temporary `held-back` lines; update a `held-back` line to `redacted` after you file that private file).
- Do not write `last-run.md`. The intake script already did that when it finished its queue.
- Daily notes: if the vault already uses daily notes (`.obsidian/daily-notes.json` has a folder, or notes already live in that folder), add a short "Filed today" list of the notes you filed this run, with wikilinks, to today's daily note, creating that daily note only if one would already have been created by their usual practice (it already exists, or they have a daily note from yesterday in that folder). Use their filename format. Never start a daily-note habit they do not already have. Never rename or move daily notes.
- Last, refresh the dashboard: run `secondbrain_dashboard.py --build` as secondbrain-dashboard describes. If it fails, say so in one line of the report and carry on.

## 6. Report
Always send a report when something came in, you missed one or more nights, or you are still inside the first 7 local days after setup (`created` in `last-run.md`). If the owner declined the scheduler, skip the "intake did not run" reminder and the missed-nights line that would only mean the job was never installed.
- If you missed nights, open with: Caught up on N missed nights.
- First, a bold line with anything that needs the owner's call (a failed, missed or stuck run, any chat-original masking error, a chat backlog): heavily redacted stubs, held-back private files when that mode is on, possible duplicates, a note you couldn't place, conflict copies, a leftover backlog you will continue next time.
- Then the run line: copied, secrets masked, private, chats summarized, chat originals masked (with the backup file), errors, and work by project and by AI tool from the Items table (for example: Acme site 4, Garden 2; Codex 3, Other AI 3).
- Then Chats to wrap up, one line each: tool, title, why (open N hours and used today, or size), full path. Suggest saving a handoff and starting a new chat. Leave this out when there are none. Never list a chat whose title starts with a retired prefix.
- Then what came in: each item, where it came from, the full path of the note it became or the folder it was filed to, its type and tags, and what it was linked to. For a redacted file, name the kinds of fields you masked, not the original secret values.
- Then any open questions added.
- In the first 7 nights after setup, even if nothing came in, send a short check-in: what you checked (the vault and each watched source, by name) and what is still waiting (older docs left, skipped-open notes, and held-back files when that mode is on). After those 7 days, skip this check-in.
If none of the report conditions above are true, send nothing.

## 7. Morning check (on wake, not on a timer)

This is a separate routine from the nightly review (11 PM by default). It is triggered by the wake ping webhook, once per local day, on the first real user wake after 5 AM by default. Move either time if the owner asks. On a Mac that is a full wake with the lid open, or a full wake with an external display awake. A lid-closed dark wake does not ping and does not set the daily marker. It does not file or tidy; it reports last night's intake.

When the webhook fires:
1. If the event is `intake_problem`, this is not the daily morning report. Read `watchdog.json` and `health.json`, tell the owner the run was missed, failed, or stuck (use the issue name in the payload), and stop. Do not file or tidy on this event. If you already told them about this same fingerprint today, send nothing.
2. If you already sent today's morning check, stop and send nothing.
3. If the owner's computer is still unreachable, you will not have been pinged; do not schedule a later timed retry. The ping retries every 5 minutes until a real user wake succeeds, and you only run once it arrives. A skipped dark wake is not a failed morning check.
4. If the owner declined the scheduler, send nothing.
5. Read every intake report in `wiki/_system/nightly/` whose `finished` time falls since yesterday's scheduled intake window (11 PM by default; do not also read `latest.md`), plus `health.json` and `watchdog.json`. Check that the scheduled intake job is still installed and that the last run exited 0 (launchd on a Mac, Task Scheduler on Windows, cron or systemd on Linux).
6. Send one report: whether the run succeeded, start and finish times in the owner's zone, the script version and run id, copied, new pages, secrets masked, originals masked, skipped, deferred, failed, unreadable, lint, and chats to wrap up (same rules as section 6: a chat counts as in use only if the owner sent a message in it in the last 24 hours; a file write alone does not count; never list retired `OLD-` titles).
7. If the intake did not run, say so plainly and that it will catch up the next time it runs. Do not scan the computer yourself.

Do not put this check on a clock schedule. Later pings the same day must not produce another message.
