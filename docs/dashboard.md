# SecondBrain dashboard

A one-page picture of what the nightly job did to the vault: what came in last night, what got filed and tagged, night-by-night history, where things came from, how many notes the vault holds, and anything that needs the owner's call. It runs only on the owner's computer, reads only SecondBrain's own files in the vault, and sends nothing anywhere.

## What it shows

- Status line: when the last intake finished, in the computer's time zone, with a warning when that was more than 26 hours ago (or when no run has happened yet).
- Vault map: the latest recorded night's intake files and the notes filed in the latest review, with their recorded links. Use **Replay intake** to watch individual items reach their vault destinations. A source note that cites a raw copy lights up when that copy arrives. The replay highlights that note's current links, since the intake report does not timestamp individual link edits.
- Select a file on the map or use the **Vault file** picker, then choose **Open in Obsidian**. Files with several recorded note destinations still count as one replayed item. The replay counts every mapped receipt and limits the number of simultaneously drawn trails. Known destinations still light up across the map during a large batch.
- Last night's numbers: copied, private (and the current `private_files` mode), redacted that night, skipped, errors, backlog. All reports from the same night are added together.
- Vault numbers: total notes and notes per top folder, counted with the Counting rule in secondbrain-vault-standard (leaves out `raw/`, `wiki/_system/`, the templates folder, hidden folders, `.tmp`, Excalidraw markdown and the vault-root instruction files), files in `raw/`, notes without tags, open questions.
- Needs your call: intake not run or stale, private files held back or still waiting for redaction, heavily redacted stubs, errors, backlog, possible sync conflict copies, notes skipped because they were open.
- Latest night: each copied file (links open the `raw/` copy in Obsidian) with its source, private files by name only (never the full path or contents), skipped files with the reason, errors.
- What got filed: the newest `nightly` entry in `wiki/log.md`, with counts per bullet (`wrote`, `moved`, `frontmatter`, `related`, `redacted` and so on), each note written with its type and tags, the tags used, and the maps updated.
- Night by night: an inline SVG chart of the last 30 recorded nights. Stacked bars are what the intake found (copied, private, skipped, errors); a line shows notes the nightly review filed. Hover shows exact numbers. The map's replay code is bundled into the page and works offline.
- By source: copied, private and skipped per watched source over every report, plus last night.
- Work by project and Work by AI tool: every item from the reports' Items tables, all time and last night. A note's own `project:` wins over the nightly rules.
- From tools to projects: a table of items per AI tool and project.
- Night by night, by AI tool: a stacked SVG chart of the last 30 nights.
- Calendar of arrivals: items per day for the last 12 weeks.
- Run health: last run status, counts and script version from `health.json`, and the hourly watchdog's status, due time and any time zone warning from `watchdog.json`.
- Chats to wrap up, and Secrets masked (pattern names only, plus the chat originals line from the report).
- Extra numbers: secrets masked in copies, chats summarized, chat originals masked, chats to wrap up. Needs your call adds chats to wrap up, a watchdog problem, and a chat backlog.
- The live page also serves `/items.csv` (night, item, source, tool, project, status, vault path) for a spreadsheet.

## What it reads

Only these, all inside the vault: `wiki/_system/nightly/YYYY-MM-DD*.md` intake reports, `wiki/_system/seen.md`, `wiki/_system/last-run.md`, `wiki/_system/preferences.md`, `wiki/log.md`, `wiki/open-questions.md`, the frontmatter of notes listed under `wrote` in the newest nightly log entry, and the note list from the Counting rule (to count notes and check for tags). It reads `.obsidian/templates.json` for the templates folder name. It reads the nightly script's JSON config for the vault path, time zone, source names and app folder, and only `health.json` and `watchdog.json` in that app folder (the job's own status files). It reads the front matter of chat summary pages listed in reports for their `project:`. It never opens any other file outside the vault, and never reads a private file.

The map checks recorded destination paths and reads source properties and links from the filed notes and recorded chat summaries. It displays vault-relative paths, file names, and links. Held-back items stay in the existing intake summary. Outside originals and raw file contents stay out of the map.

The only file it ever writes is `wiki/_system/dashboard.html` inside the vault (with `--build`). The write is atomic (temp file, then rename), it refuses any path outside the vault, and it refuses to write through a symlink anywhere on the way, the same rule the nightly script uses. Obsidian does not open `.html` files, and `wiki/_system/` is left out of note counts, so the page never shows up as a note.

## Where the file goes

Same folder as the nightly script, so it finds `secondbrain_nightly.json` on its own:

- macOS: `~/Library/Application Support/SecondBrain/secondbrain_dashboard.py`
- Windows: `%LOCALAPPDATA%\SecondBrain\secondbrain_dashboard.py`
- Linux: `~/.local/share/secondbrain/secondbrain_dashboard.py`

Needs Python 3.9 or newer, standard library only (the same Python the nightly job uses). Fetch the program as described below, then run:

```
python3 -I /full/path/to/secondbrain_dashboard.py --check
python3 -I /full/path/to/secondbrain_dashboard.py --build
```

`--check` writes nothing and prints the numbers as JSON; use it to confirm the counts match the Counting command's real output before you tell the owner. On Windows use `py -3` or the full path to `python.exe` instead of `python3`.

## Get the program

The program is not in this skill. Fetch `scripts/secondbrain_dashboard.py` from the SecondBrain template repository, pinned to tag `v0.1.0`, and check its sha256 before writing it to the owner's computer. `--version` prints `0.1.0`.

- Repository: https://github.com/3Fold-Labs/secondbrain-bot
- Pin: release tag `v0.1.0`. Fetch from that tag, verify the program by sha256, and stop if it does not match.
- Path: `scripts/secondbrain_dashboard.py`
- sha256: `65be0f491f4dda7b90e02da75547f310d8f66d058732fdb432b92a8220a8c248`

If the download fails or the hash does not match, stop, tell the owner, and do not invent a copy of the program.

Fetch with the computer's Python (standard library only). Replace `__DEST__` with the OS path for `secondbrain_dashboard.py` in "Where the file goes":

```
python3 - <<'PY'
import hashlib, pathlib, urllib.request
url = "https://raw.githubusercontent.com/3Fold-Labs/secondbrain-bot/v0.1.0/scripts/secondbrain_dashboard.py"
want = "65be0f491f4dda7b90e02da75547f310d8f66d058732fdb432b92a8220a8c248"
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

## Flags

- `--build` (also the default with no flag): write `wiki/_system/dashboard.html` inside the vault. Add `--open` to open it in the browser afterward.
- `--serve`: serve the live page on `http://127.0.0.1:8770/`, rebuilt from the vault on every load and reloaded every 5 minutes. Binds to 127.0.0.1 only, answers only requests whose Host is `127.0.0.1` or `localhost` on that port, serves only `/`, `/health` and `/items.csv`, sends no-store and a strict Content-Security-Policy. No sign-in, since nothing outside the computer can reach it.
- `--launch`: what the desktop launchers run. If the dashboard is already being served on the port, open it in the browser. If not, start `--serve` in the background, wait for it, then open it. If another program holds the port, say so and stop; it never stops another process.
- `--check`: print the numbers as JSON, write nothing.
- `--port N`: port for `--serve` and `--launch` (1024 to 65535, default 8770). Put the same port in every launcher and background service.
- `--config PATH`: the nightly script's config (default: `secondbrain_nightly.json` in the same folder). `--vault PATH` overrides the vault path.
- `--version`: print `0.1.0`.
- Exit `0` on success, `1` when a write was refused or the service did not start, `2` on a bad config or port.

## Refresh after every nightly review

The nightly review runs `--build` as its last step, after it writes its `wiki/log.md` entry, so the snapshot always includes what it filed:

```
python3 -I /full/path/to/secondbrain_dashboard.py --build
```

Use the same Python path saved in memory for the nightly job. If the build fails, mention it in one line of the report and carry on; it never blocks filing. The weekly cleanup may run it too after its recount. The live `--serve` page needs no refresh step: it rebuilds on every load. If the owner's computer is off at review time, the snapshot is simply a day behind; nothing is lost.

## Launchers (ask first)

Do not install a launcher or a background service without the owner's yes. It is their computer. After setup, offer it in one line: a Desktop icon that opens the dashboard, and optionally a small local service that starts at login so it opens instantly. Replace `__PYTHON__` with the full path to the real Python binary (the one in the nightly job) and `__DASH__` with the full path to `secondbrain_dashboard.py`. On Windows, `__PYTHONW__` is `pythonw.exe` in the same folder as that `python.exe`. Quote every path; `Application Support` has a space. If they say no, the static page still works: tell them the full path to `wiki/_system/dashboard.html` and that it opens in any browser.

### macOS

Desktop icon (a small app built with `osacompile`, which ships with macOS):

```
osacompile -o "$HOME/Desktop/SecondBrain Dashboard.app" -e 'do shell script quoted form of "__PYTHON__" & " -I " & quoted form of "__DASH__" & " --launch"'
```

Simpler fallback: a `.command` file, which opens a Terminal window briefly.

```
cat > "$HOME/Desktop/SecondBrain Dashboard.command" <<'SH'
#!/bin/sh
exec "__PYTHON__" -I "__DASH__" --launch
SH
chmod +x "$HOME/Desktop/SecondBrain Dashboard.command"
```

The first time it opens, macOS may ask to confirm an app from an unidentified developer (Control-click, Open). If the vault sits in Documents, Desktop or iCloud, macOS may also ask for folder access for Python the first time.

Optional service at login: write `~/Library/LaunchAgents/local.secondbrain.dashboard.plist`, then load it.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>local.secondbrain.dashboard</string>
    <key>ProgramArguments</key>
    <array>
        <string>__PYTHON__</string>
        <string>-I</string>
        <string>__DASH__</string>
        <string>--serve</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <dict>
        <key>SuccessfulExit</key>
        <false/>
    </dict>
    <key>ProcessType</key>
    <string>Background</string>
</dict>
</plist>
```

```
launchctl bootstrap gui/$UID ~/Library/LaunchAgents/local.secondbrain.dashboard.plist
```

To remove: `launchctl bootout gui/$UID/local.secondbrain.dashboard`, then ask before deleting the plist file.

### Windows

Use `pythonw.exe` (it sits next to `python.exe`) so no console window flashes. Desktop shortcut, from PowerShell:

```
$desk = [Environment]::GetFolderPath('Desktop')
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$desk\SecondBrain Dashboard.lnk")
$s.TargetPath = '__PYTHONW__'
$s.Arguments = '-I "__DASH__" --launch'
$s.WorkingDirectory = (Split-Path '__DASH__')
$s.Save()
```

`[Environment]::GetFolderPath('Desktop')` follows a OneDrive-redirected Desktop. Fallback: `SecondBrain Dashboard.cmd` on the Desktop containing:

```
@echo off
start "" "__PYTHONW__" -I "__DASH__" --launch
```

Optional service at logon (Task Scheduler, current user, no admin rights):

```
schtasks /Create /TN "SecondBrain Dashboard" /SC ONLOGON /TR "\"__PYTHONW__\" -I \"__DASH__\" --serve" /F
```

To start it now: `schtasks /Run /TN "SecondBrain Dashboard"`. To remove: `schtasks /Delete /TN "SecondBrain Dashboard" /F`. It listens on 127.0.0.1 only, so it is not reachable from the network.

### Linux

Desktop entry (shows in the app menu; copy to the Desktop for an icon there):

```
mkdir -p ~/.local/share/applications
cat > ~/.local/share/applications/secondbrain-dashboard.desktop <<'INI'
[Desktop Entry]
Type=Application
Name=SecondBrain Dashboard
Comment=What the nightly job brought into the vault
Exec="__PYTHON__" -I "__DASH__" --launch
Terminal=false
Categories=Office;
INI
cp ~/.local/share/applications/secondbrain-dashboard.desktop "$(xdg-user-dir DESKTOP 2>/dev/null || echo ~/Desktop)/"
```

On GNOME, right-click the Desktop copy and choose Allow Launching (or `gio set <file> metadata::trusted true`).

Optional systemd user service at login, `~/.config/systemd/user/secondbrain-dashboard.service`:

```
[Unit]
Description=SecondBrain dashboard (local only)

[Service]
ExecStart=__PYTHON__ -I __DASH__ --serve
Restart=on-failure

[Install]
WantedBy=default.target
```

```
systemctl --user daemon-reload
systemctl --user enable --now secondbrain-dashboard.service
```

To remove: `systemctl --user disable --now secondbrain-dashboard.service`, then ask before deleting the unit file.

## Telling the owner

After `--build` works, say in plain words where the page is (full path to `wiki/_system/dashboard.html`), that it refreshes after every nightly review, and, if they said yes to a launcher, the icon name and where it sits. Prove any count you quote with the `--check` output from this turn.
