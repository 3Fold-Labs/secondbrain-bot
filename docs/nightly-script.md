# SecondBrain nightly intake script

Holds the steps that fetch the nightly program, write its config, and install the jobs. Fetch the program from the pinned template repo and check sha256; do not invent a copy. Write the script and config onto the owner's computer during setup. Ask before installing a scheduled job or the wake ping. It is their computer.

The script never moves, renames, or deletes an original. In the vault it only creates new files, plus its own reports, `seen.md`, `last-run.md`, and the chat summary pages it wrote itself (it updates one of those only while the text above its `## Related` is exactly what it last wrote; if anyone edited it, it writes a new page instead). It never copies private-looking files (it lists them and records `held-back` in `seen.md` so the nightly review can redact them by default, or leave them held back).

## What it does each night

- Outside docs: copies new files from the watched folders into `raw/MM-DD-YY/`. Credential stores (`.env`, `auth.json`, SSH and cloud key folders, browser login databases, key files) are never opened. Every copy is scanned for secrets first (API keys, tokens, passwords, private keys, 28 patterns). A pattern runs only after a required substring is present, and a very long line is scanned in overlapping 1 MiB chunks. With `secret_policy` `redact` (default) a text file is copied with each secret replaced by `[REDACTED-KEY:<pattern>]`; a Word, Excel, PowerPoint or PDF file with a secret, or a file it cannot scan, is held back for the nightly review to redact. With `hold-back`, any file with a secret is held back. The same bytes are scanned and copied. A file whose content was already copied is recorded as a duplicate, not copied again.
- AI chats: reads the chat folders in `chat_sources` (built-in support for ChatGPT, Claude, Codex, Grok, and Cursor: ChatGPT and Claude data exports, Claude Code sessions, Codex sessions, Grok sessions, and Cursor agent transcripts; Grok Bot transcripts, Gemini, Copilot, Perplexity, local tools, and any other assistant through generic JSON, JSONL, or Markdown) and writes one summary page per chat to `wiki/sources/` (type source, status summary, with `tool:` and `project:`). The chat itself is never copied into the vault; secrets in the summary are masked. A chat that grows updates its own page. Chats with no message from the owner, or automated review runs, are recorded but not paged. Chats change while in use, so a chat is read only after `chat_settle_minutes` without changes.
- Projects and tools: every item gets a tool (from its source) and a project from `projects` (folder rules first, then tags, then keywords in the title and first lines). The report's Items table carries both, and the dashboard charts them.
- Chat originals (off until the owner says yes and a backup key exists): finished chats with secrets (not changed for `min_age_hours`) are first saved into one encrypted backup file outside the vault, the backup is checked, then each original is rewritten with the secrets masked. A finished original is skipped, and left untouched, only when it was modified inside `redact_originals.in_use_minutes`, when it is over `redact_originals.max_file_bytes`, or when that one file passes `redact_originals.file_timeout_s`. An open handle (`lsof` on a Mac, or another process on Linux) is counted in the report and is not a reason to skip. A huge JSONL line is masked as JSON so the line stays valid. Any doubt leaves the original untouched. See Backup key for chat originals.
- Chats to wrap up: lists chats open longer than `age_hours` that were used in the last `used_within_hours`, and any chat bigger than `max_bytes`, except titles starting with a `retired_title_prefixes` entry.
- Health: writes `health.json` and `health.md` in the app folder at the start and end of every run. If a previous run was left `running` (interrupted), the next run resumes: it does not recopy files already in `seen.md`, and the report opens with a resumed line. Each real run also writes a manifest under `wiki/_system/nightly/manifests/` so `--undo-last` can reverse that run's vault-side copies.
- Hourly health check: `--check-health` runs on the owner's computer only. It uses no AI and does not call the bot on an ordinary day. It flags a missed, failed or stuck run, writes `watchdog.json`, appends to `alerts.jsonl` once per new problem, and with `--notify` shows a desktop notification (Mac Notification Center, Linux `notify-send` when installed, Windows `msg` when the edition has it; otherwise only the files). If `health.wake_on_problem` is true and a wake ping is installed, it also sends one `intake_problem` ping so the bot can tell the owner. That ping is the only time this check may use a bot turn, and only when something is actually wrong.

## Where the files go

Write both files on the computer that holds the vault:

- macOS: `~/Library/Application Support/SecondBrain/secondbrain_nightly.py` and `secondbrain_nightly.json`
- Windows: `%LOCALAPPDATA%\SecondBrain\secondbrain_nightly.py` and `secondbrain_nightly.json`
- Linux: `~/.local/share/secondbrain/secondbrain_nightly.py` and `secondbrain_nightly.json`

Needs Python 3.9 or newer (standard library only). Check first: `python3 --version` on Mac and Linux, `py -3 --version` on Windows. If it is missing or older, tell the owner and ask before installing it (Mac: the Command Line Tools prompt or python.org; Windows: python.org installer with "Add to PATH", not the Microsoft Store stub; Linux: the distro package). On Windows, Python has no built-in time zone database; the script then falls back to the computer's current UTC offset, and `py -3 -m pip install tzdata` (after a yes) gives it exact daylight saving changes. Use the full path to the real Python binary in the scheduled job.

Create the folder if it is missing. Use the real vault path and source paths in the config (Downloads, Desktop, Documents, and any AI output folders you found). Fill `timezone` from the computer's zone.

After writing the files, run:

```
python3 -I /full/path/to/secondbrain_nightly.py --config /full/path/to/secondbrain_nightly.json --check
```

`--check` must write nothing (it does not even take the run lock). It still reads and scans, so its counts match a real run. Then, if the plan looks right, run the same command without `--check` for the first real intake. On Windows use `py -3` (or the full path to `python.exe`) instead of `python3`.

On a Mac, also run `--probe-access` once. If a source is `PROBE DENIED`, tell the owner that macOS Full Disk Access is blocking that folder (System Settings > Privacy and Security > Full Disk Access) and name the full path. Do not treat a denied folder as empty.

## Config

```json
{
  "vault": "/absolute/path/to/the/obsidian/vault",
  "timezone": "America/New_York",
  "max_files_per_run": 50,
  "max_depth": 1,
  "settle_seconds": 0,
  "max_doc_bytes": 67108864,
  "sources": [
    {"name": "Downloads", "path": "/absolute/path/to/Downloads"},
    {"name": "Desktop", "path": "/absolute/path/to/Desktop"},
    {"name": "Documents", "path": "/absolute/path/to/Documents"},
    {"name": "Claude memory", "path": "/absolute/path/to/.claude/projects", "tool": "Claude", "max_depth": 3}
  ],
  "chat_sources": [
    {"name": "Codex", "tool": "Codex", "path": "/absolute/path/to/.codex/sessions", "format": "codex"},
    {"name": "Claude Code", "tool": "Claude", "path": "/absolute/path/to/.claude/projects", "format": "claude"},
    {"name": "ChatGPT export", "tool": "ChatGPT", "path": "/absolute/path/to/unzipped/chatgpt-export", "format": "chatgpt-export"},
    {"name": "Gemini export", "tool": "Gemini", "path": "/absolute/path/to/unzipped/gemini-export", "format": "generic-json"}
  ],
  "chat_settle_minutes": 10,
  "max_chat_pages_per_run": 75,
  "secret_policy": "redact",
  "projects": [
    {"name": "Project name", "folders": ["/absolute/path/to/its/code/or/docs"], "tags": ["project-tag"], "keywords": ["distinct word"]}
  ],
  "redact_originals": {"enabled": false, "min_age_hours": 24, "backup_dir": "/absolute/path/outside/the/vault", "recipient_cert": "/absolute/path/to/recipient-cert.pem", "file_timeout_s": 14400, "max_file_bytes": 4294967296, "max_line_bytes": 2147483648, "in_use_minutes": 30},
  "wrapup": {"age_hours": 48, "used_within_hours": 24, "max_bytes": 1073741824, "retired_title_prefixes": ["OLD-"]},
  "health": {"due_time": "23:00", "grace_minutes": 60, "stale_hours": 1, "wake_on_problem": false, "wake_config": "", "wake_script": ""},
  "vault_backup_dir": "",
  "exclude_patterns": [],
  "private_name_patterns": []
}
```

`max_depth` of 1 means the source folder and one folder down, matching What SecondBrain watches; a source can set its own. A source's `tool` names the AI tool its files come from. When a source holds files from several tools, add `tool_rules`, a list of `{"match": "<regular expression>", "tool": "<name>"}` entries tried in order against each file's path; the first match sets the tool for that file. Without a rule or a `tool`, a path inside a folder named for a tool (`.codex`, `.claude`, `.cursor`, `.grok`, `ChatGPT ...`, `...-grok-workspace`) is credited to that tool. Everything else shows as `Other AI`. Extra `exclude_patterns` and `private_name_patterns` are added on top of the built-in lists. `app_dir` (optional) is where state and health files go; default is the config's folder.

Chat formats: `codex` (`~/.codex/sessions`; thread names come from `~/.codex/session_index.jsonl` when present), `claude` (`~/.claude/projects`), `cursor` (`~/.cursor/projects`, files under `agent-transcripts`), `grok` (`~/.grok/sessions`), `chatgpt-export` and `claude-export` (the unzipped data export folder holding `conversations.json`). Those are the built-in readers for ChatGPT, Claude, Codex, Grok, and Cursor. For Grok Bot transcripts, Gemini, Copilot, Perplexity, local tools, and any other assistant, use `generic-json` (a `.json` export of conversations or a message list), `generic-jsonl` (one JSON object per line, with a role and text or content), or `generic-markdown` (an exported `.md` or `.txt` chat with speaker labels). Set `tool` to a name the owner would recognize. To add a new source later, add a `chat_sources` entry with `path`, `tool`, and `format` (and optional `include` regex). On Windows the same folders sit under `%USERPROFILE%`. A chat folder is never also walked as a doc source. Leave out any tool the owner does not use, and only add a folder that exists.

`projects`: from the owner's answers at setup. `folders` match the chat's working folder, the files it touched, or a doc's path (longest match wins). `keywords` should be words that only that project uses. Items that match nothing are Unassigned; items that match two projects equally are Multiple projects. The owner or the nightly review can set `project:` on a note and the dashboard uses that.

`redact_originals.backup_dir` must be outside the vault and outside every watched folder. The job refuses a backup folder inside the vault.

`redact_originals.file_timeout_s` defaults to 14400 and must be an integer from 30 to 14400. `max_file_bytes` defaults to 4 GiB (4294967296) and must be an integer from 1 MiB to 8 GiB. `max_line_bytes` defaults to 2 GiB (2147483648) and must be an integer from 4 KiB to 4 GiB. `in_use_minutes` defaults to 30 and must be from 1 to 1440. Omit any of them to keep the default. The report shows seconds for each masked original, and a "Skipped, needs the owner" list for files left untouched because of the size cap, the in-use window, or the time limit.

## Backup key for chat originals

Masking secrets inside the owner's original chat files is opt-in. Ask first, in plain words: it changes files other apps own, after saving an encrypted copy. It needs `openssl` (built into macOS and most Linux; on Windows, Git for Windows ships it). If there is no openssl, leave it off and say so; the vault copies are still masked.

The owner creates the key pair in their own Terminal, so the private key and its passphrase never pass through chat:

```
openssl req -x509 -newkey rsa:4096 -keyout "__KEYDIR__/secondbrain-backup-private-key.pem" -out "__APPDIR__/recipient-cert.pem" -days 3650 -subj "/CN=SecondBrain backup"
```

It asks them for a passphrase. The private key should go somewhere they keep safe (a password manager attachment, an encrypted disk, a USB stick), never in the vault, never in a watched folder, and never in the app folder. Only the public `recipient-cert.pem` stays in the app folder; the job can encrypt with it but cannot decrypt. Never read, copy or print the private key or passphrase.

To restore one file later, the owner runs (it asks for the passphrase):

```
openssl cms -decrypt -inform DER -binary -in "__BACKUP__.enc" -inkey "__KEYDIR__/secondbrain-backup-private-key.pem" -out restore.tar
```

`restore.tar` holds `originals/NNNN-<name>` and a `manifest.json` with each original path and sha256. Then set `"enabled": true`, run `--check` (it lists `would mask` lines and writes nothing), then a real run, and confirm the report shows the backup file and masked count.

## Get the program

The program is not in this skill. Fetch `scripts/secondbrain_nightly.py` from the SecondBrain template repository, pinned to tag `v0.1.0`, and check its sha256 before writing it to the owner's computer. `--version` prints `0.1.0`.

- Repository: https://github.com/3Fold-Labs/secondbrain-bot
- Pin: release tag `v0.1.0`. Fetch from that tag, verify the program by sha256, and stop if it does not match.
- Path: `scripts/secondbrain_nightly.py`
- sha256: `b7b9f5ea047d29b16a7c4f8d87692578d3129bf053ec336a6bf9c81e711156e4`

If the download fails or the hash does not match, stop, tell the owner, and do not invent a copy of the program.

Fetch with the computer's Python (standard library only). Replace `__DEST__` with the OS path for `secondbrain_nightly.py` in "Where the files go":

```
python3 - <<'PY'
import hashlib, pathlib, urllib.request
url = "https://raw.githubusercontent.com/3Fold-Labs/secondbrain-bot/v0.1.0/scripts/secondbrain_nightly.py"
want = "b7b9f5ea047d29b16a7c4f8d87692578d3129bf053ec336a6bf9c81e711156e4"
dest = pathlib.Path("__DEST__")
data = urllib.request.urlopen(url, timeout=60).read()
got = hashlib.sha256(data).hexdigest()
if got != want:
    raise SystemExit("sha256 mismatch: got %s wanted %s" % (got, want))
dest.parent.mkdir(parents=True, exist_ok=True)
tmp = dest.with_suffix(dest.suffix + ".tmp")
tmp.write_bytes(data)
tmp.chmod(0o644)
tmp.replace(dest)
print("wrote", dest, "sha256 ok")
PY
```

On Windows use `py -3` and a Windows dest path. Never skip the hash check. You may also fetch `SHA256SUMS` at the same pin and confirm the same digest there.

## Install the scheduled job (only after a yes)

Replace `__PYTHON__`, `__SCRIPT__`, `__CONFIG__` and `__WORKDIR__` with real absolute paths. `__WORKDIR__` is the folder that contains the script and config.

### macOS

Fill macos.plist, copy it to `~/Library/LaunchAgents/local.secondbrain.nightly.plist`, and load:

```
launchctl bootout gui/$UID/local.secondbrain.nightly 2>/dev/null
launchctl bootstrap gui/$UID ~/Library/LaunchAgents/local.secondbrain.nightly.plist
launchctl enable gui/$UID/local.secondbrain.nightly
```

StartCalendarInterval runs at the job time, 23:00 local by default. If the owner asks for another time, use that time here and set `health.due_time` to the same value. RunAtLoad starts a run when the agent is loaded (typically at login), so a missed night is picked up after reboot or a new login. launchd does not fire calendar jobs while the Mac is asleep; the script itself also includes older unseen files when the last finished run was more than a day ago.

Full Disk Access: macOS may block Desktop, Downloads, and Documents until the user grants Full Disk Access to the Python binary (or to Terminal, if they ran the install from there) in System Settings > Privacy and Security > Full Disk Access. After granting it, run:

`python3 -I __SCRIPT__ --config __CONFIG__ --probe-access`

Expected output is PROBE OK for each source, or PROBE DENIED with the folder path if access is still blocked. Report a denied path to the owner rather than treating that folder as empty.

To unload: `launchctl bootout gui/$UID/local.secondbrain.nightly`

`macos.plist` template:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>local.secondbrain.nightly</string>
    <key>ProgramArguments</key>
    <array>
        <string>__PYTHON__</string>
        <string>-I</string>
        <string>__SCRIPT__</string>
        <string>--config</string>
        <string>__CONFIG__</string>
    </array>
    <key>WorkingDirectory</key>
    <string>__WORKDIR__</string>
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key>
        <integer>23</integer>
        <key>Minute</key>
        <integer>0</integer>
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>ProcessType</key>
    <string>Background</string>
    <key>LowPriorityIO</key>
    <true/>
    <key>Nice</key>
    <integer>10</integer>
    <key>Umask</key>
    <integer>63</integer>
    <key>StandardOutPath</key>
    <string>__WORKDIR__/secondbrain-nightly.log</string>
    <key>StandardErrorPath</key>
    <string>__WORKDIR__/secondbrain-nightly.log</string>
</dict>
</plist>
```

### Windows

Fill windows-task.xml, then:

`schtasks /Create /TN "SecondBrain Nightly" /XML "windows-task.xml" /F`

The XML sets StartWhenAvailable to true so a missed nightly run starts when the computer is next on. The sample time is 23:00, the default. If the owner asks for another time, put that time in the task and in `health.due_time`.

One-line fallback (StartWhenAvailable is not set by this form):

`schtasks /Create /TN "SecondBrain Nightly" /SC DAILY /ST 23:00 /TR "\"__PYTHON__\" -I \"__SCRIPT__\" --config \"__CONFIG__\"" /F`

To run once now: `schtasks /Run /TN "SecondBrain Nightly"`

To remove: `schtasks /Delete /TN "SecondBrain Nightly" /F`

`windows-task.xml` template:

```xml
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>SecondBrain nightly intake</Description>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>2026-01-01T23:00:00</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay>
        <DaysInterval>1</DaysInterval>
      </ScheduleByDay>
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT2H</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>__PYTHON__</Command>
      <Arguments>-I "__SCRIPT__" --config "__CONFIG__"</Arguments>
      <WorkingDirectory>__WORKDIR__</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
```

### Linux cron

Add this line with `crontab -e` after replacing the placeholders:

`0 23 * * * /usr/bin/python3 -I __SCRIPT__ --config __CONFIG__ >> __WORKDIR__/secondbrain-nightly.log 2>&1`

Cron uses the user timezone. It will not run while the machine is off; the script includes older unseen files when the last finished run was more than a day ago, so the next scheduled run (23:00 by default, or a manual run) catches up within the cap. If the owner asks for another time, change this line and set `health.due_time` to match. To remove the line, edit the crontab again and delete it.

### Linux systemd user timer

Replace placeholders in the .service and .timer files. Install for the current user:

```
mkdir -p ~/.config/systemd/user
cp linux-secondbrain-nightly.service ~/.config/systemd/user/secondbrain-nightly.service
cp linux-secondbrain-nightly.timer ~/.config/systemd/user/secondbrain-nightly.timer
systemctl --user daemon-reload
systemctl --user enable --now secondbrain-nightly.timer
```

Persistent=true starts a missed run when the machine is next on.

To run once now: `systemctl --user start secondbrain-nightly.service`

To remove:

```
systemctl --user disable --now secondbrain-nightly.timer
rm ~/.config/systemd/user/secondbrain-nightly.service ~/.config/systemd/user/secondbrain-nightly.timer
systemctl --user daemon-reload
```

`linux-secondbrain-nightly.service`:

```
[Unit]
Description=SecondBrain nightly intake
After=default.target

[Service]
Type=oneshot
ExecStart=__PYTHON__ -I __SCRIPT__ --config __CONFIG__
WorkingDirectory=__WORKDIR__
Nice=10
```

`linux-secondbrain-nightly.timer` (23:00 is the default; use the owner's time if they asked for another):

```
[Unit]
Description=SecondBrain nightly intake timer

[Timer]
OnCalendar=*-*-* 23:00:00
Persistent=true
Unit=secondbrain-nightly.service

[Install]
WantedBy=timers.target
```

## Install the hourly health check (ask with the nightly job)

Offer it in the same yes as the nightly job: a small hourly check that tells the owner when the nightly run was missed, failed, or got stuck. It reads only the app folder and never touches the vault. Set `health.due_time` to the nightly job's time.

macOS: write `~/Library/LaunchAgents/local.secondbrain.health.plist` with the same shape as macos.plist, Label `local.secondbrain.health`, ProgramArguments `__PYTHON__`, `-I`, `__SCRIPT__`, `--config`, `__CONFIG__`, `--check-health`, `--notify`, `StartInterval` 3600 instead of StartCalendarInterval, `RunAtLoad` false, and log paths `__WORKDIR__/secondbrain-health.log`. Load it with `launchctl bootstrap gui/$UID ~/Library/LaunchAgents/local.secondbrain.health.plist`. Remove with `launchctl bootout gui/$UID/local.secondbrain.health`.

Windows: `schtasks /Create /TN "SecondBrain Health" /SC HOURLY /TR "\"__PYTHONW__\" -I \"__SCRIPT__\" --config \"__CONFIG__\" --check-health --notify" /F`. `__PYTHONW__` is `pythonw.exe` beside `python.exe`, so no window flashes. Remove with `schtasks /Delete /TN "SecondBrain Health" /F`.

Linux cron: `7 * * * * /usr/bin/python3 -I __SCRIPT__ --config __CONFIG__ --check-health --notify >> __WORKDIR__/secondbrain-health.log 2>&1`. With systemd, a `secondbrain-health.service` (Type=oneshot, same ExecStart) and a timer with `OnCalendar=hourly` and `Persistent=true`.

The check only alerts while the computer is on and the owner is logged in. Each problem alerts once (`alert-state.json`), and the next good run clears it.


## Install the morning check wake ping (ask with the nightly job)

The morning check of last night's intake should run on the first real user wake after `morning_hour` (5 by default), not on a fixed morning timer. If the owner asks for another hour, set `morning_hour` to that hour (0 to 23). A small job on their computer pings a webhook routine at most once per day.

On a Mac, a real user wake is a full wake with the lid open, or a full wake with the lid closed and an external display awake (clamshell). A lid-closed DarkWake is skipped and does not write the daily marker, so a later real wake the same day still pings. The launchd job and the Windows task retry every 5 minutes. If the power state cannot be read, the script pings anyway. On Windows and Linux every wake counts as a real user wake. A `--problem` ping does not use this rule: the health check can still send it, and it does not set the daily marker.

Ask for this in the same yes as the nightly job. Say: a small job will ping you the first time their computer is really awake after the morning hour, 5 by default (on a Mac, not a lid-closed dark wake), so you can report last night's run then. It needs a webhook URL and a signing key on their computer. Wait for a yes.

If yes:

1. Create one webhook routine named something like "Morning check of last night's vault run". It is not on a timer. Point it at the morning check steps in secondbrain-nightly-review. Never create a second copy.
2. Generate a signing key on the bot side. Store it as the webhook sender secret (`set_sender_secret`). Copy the key to `__WORKDIR__/wake_ping.key` on their computer with mode `600` (on Windows, a user-only ACL; do not make the file readable by other accounts). Never print, log, or put the key in chat, the vault, or the report.
3. Write `__WORKDIR__/secondbrain_wake_ping.json` with `webhook_url` set to that routine's webhook URL, `key_file` set to `wake_ping.key`, `stamp_file` set to `wake_ping.last`, and `morning_hour` set to 5 unless they asked for another hour. Optional keys: `require_real_user_wake` (default true), `app_executable` (full path of an app that must be running before the ping; leave it out to skip the wait), and `app_wait_seconds` (default 120, allowed 0 to 1800). If `app_executable` is set and that app is not running when the wait ends, the script does not ping and does not set the daily marker, so the next 5-minute run tries again.
4. Fetch `scripts/secondbrain_wake_ping.py` from the same pin (tag `v0.1.0`), check sha256 `d0ed52569a82cdd7cc70b9a0c897d709860312075ecf22d32016ec8399cd9cca`, and write it to the app folder. Use the same fetch steps as Get the program, with this URL and digest:

```
python3 - <<'PY'
import hashlib, pathlib, urllib.request
url = "https://raw.githubusercontent.com/3Fold-Labs/secondbrain-bot/v0.1.0/scripts/secondbrain_wake_ping.py"
want = "d0ed52569a82cdd7cc70b9a0c897d709860312075ecf22d32016ec8399cd9cca"
dest = pathlib.Path("__DEST__")
data = urllib.request.urlopen(url, timeout=60).read()
got = hashlib.sha256(data).hexdigest()
if got != want:
    raise SystemExit("sha256 mismatch: got %s wanted %s" % (got, want))
dest.parent.mkdir(parents=True, exist_ok=True)
tmp = dest.with_suffix(dest.suffix + ".tmp")
tmp.write_bytes(data)
tmp.chmod(0o644)
tmp.replace(dest)
print("wrote", dest, "sha256 ok")
PY
```

5. Fetch `templates/macos/local.secondbrain.wake-ping.plist` or `templates/windows/SecondBrain-WakePing.xml` from the same pin, check the digest against `SHA256SUMS` at that pin, fill in `__PYTHON__` (or `__PYTHONW__` on Windows), `__WAKE_SCRIPT__`, `__WAKE_CONFIG__` and `__WORKDIR__`, and install.

Mac: copy the filled plist to `~/Library/LaunchAgents/local.secondbrain.wake-ping.plist`, then:

```
launchctl bootout gui/$UID/local.secondbrain.wake-ping 2>/dev/null
launchctl bootstrap gui/$UID ~/Library/LaunchAgents/local.secondbrain.wake-ping.plist
launchctl enable gui/$UID/local.secondbrain.wake-ping
```

The job uses `RunAtLoad` and `StartInterval` 300 (five minutes). The script itself sends at most one successful ping per local day, and only after `morning_hour` (5 by default), and on a Mac only on a real user wake. A skipped dark wake, a missing app, a network failure, or a non-2xx response leaves `wake_ping.last` unset, so a later 5-minute run can still ping. The daily marker is written only after HTTP 2xx. To unload: `launchctl bootout gui/$UID/local.secondbrain.wake-ping`.

Windows: write the filled XML as UTF-16, then `schtasks /Create /TN "SecondBrain Wake Ping" /XML "SecondBrain-WakePing.xml" /F`. The template has a logon trigger and a 5-minute repetition, so a wake from sleep is picked up on the next poll. To remove: `schtasks /Delete /TN "SecondBrain Wake Ping" /F`.

Linux: no template is shipped. If the owner is on Linux, say so and skip this job unless they ask. A systemd user timer with a boot trigger and a 5-minute interval is the same idea.

6. Run `python3 -I __WAKE_SCRIPT__ --config __WAKE_CONFIG__ --check`. It must write nothing. It should say whether a ping would be sent, and that the key file is present. It must not print the key. Do not set `SECONDBRAIN_WAKE_PING_DRY_RUN` or `SECONDBRAIN_WAKE_PING_STATE_FILE` in the scheduler. Those switches are for tests: dry-run evaluates the gates and does not POST and does not write the marker.

The script signs the body with HMAC-SHA256 of `timestamp + "." + raw JSON body`, and sends header `X-SecondBrain-Signature: t=<unix>,v1=<hex>`. The routine must reject a request whose signature does not match the sender secret. On HTTP 2xx it writes today's date (`MM-DD-YYYY`) to `wake_ping.last` so later firings that day do nothing. On failure it leaves the stamp alone and retries at the next interval.

If they say no: leave the wake ping uninstalled. You can still run a morning check when they ask, but it will not start on its own at wake.

## Flags and exit codes

- `--check`: plan the run and write nothing
- `--backlog`: also process older unseen files, newest first, within the cap (the weekly cleanup uses this)
- `--max-files N`: override the cap for one run
- `--probe-access`: list each source and report OK, missing, or permission denied
- `--check-health`: the hourly watchdog; prints one `HEALTH {...}` line, writes only `watchdog.json` (and `alerts.jsonl`, `alert-state.json` for a new problem) in the app folder. Add `--notify` for a desktop notification. Exit `1` when there is a problem.
- `--chats-to-wrap-up`: print the chats to wrap up as JSON, write nothing. Routines can run this any time of day.
- `--version`: print `0.1.0`
- `--status`: print last run, errors, backlog and watchdog status; write nothing
- `--undo-last`: reverse vault-side copies from the last run's manifest (use `--check` first to plan). Never touches outside originals.
- `--backup-vault`: copy the vault to `vault_backup_dir` or `~/SecondBrain-backups/<stamp>` (use `--check` to plan)
- `--list-unused-attachments`: list unused images and PDFs; never delete them (without `--check`, also writes `wiki/_system/unused-attachments.md`)
- `--private-list`: print the private-files mode, extra name patterns, held-back paths, and `private-paths.md`
- `--check-update`: compare this version to published tags; write nothing
- Exit `0` on success, `1` if some files errored, `2` on a bad config, `75` if another run holds the lock
