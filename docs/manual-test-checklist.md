# Manual machine tests

Run the scheduler, sleep and wake, and Full Disk Access checks on a Mac, then on Windows and Linux. Paste the evidence (log lines, report paths, screenshots if useful) here.

Default job time is 11:00 PM local. The owner can ask the bot for another time; the scheduler and `health.due_time` should match. Health check is hourly and must use no AI on ordinary days. Wake ping, if installed, fires on the first real user wake after 5 AM by default (`morning_hour`, 0 to 23). On a Mac that is a full wake with the lid open, or a full wake with an external display awake. A lid-closed dark wake is skipped, does not set the daily marker, and the 5-minute job tries again.

## macOS

- [ ] LaunchAgent `local.secondbrain.nightly` runs at the scheduled time (11:00 PM local by default) when the Mac is awake.
- [ ] If the Mac is asleep at that time, the job runs when it next comes on, or the next run catches up and the report opens with missed nights.
- [ ] Full Disk Access: without it, `--probe-access` reports Desktop, Downloads, or Documents as denied and the owner is told the full path. After granting access to the real Python binary (`sys.executable`), a kickstart run can read those folders.
- [ ] Hourly `local.secondbrain.health` writes `watchdog.json` and does not ping the bot on an ordinary day. A missed or failed run produces a desktop notification, and an `intake_problem` ping only if `wake_on_problem` is on.
- [ ] Wake ping (if installed) sends once per day after the morning hour (5 AM by default) on a real user wake (full wake, lid open, or lid closed with an external display awake). A lid-closed dark wake does not send and does not set the daily marker, so a later real wake the same day still pings. It retries every 5 minutes when the network is down, the wake was not a real user wake, or an optional `app_executable` is not running yet. If the power state cannot be read, it pings anyway. It does not print the signing key. The daily marker is written only after HTTP 2xx. A `--problem` ping does not use the real-wake rule and does not set the daily marker.
- [ ] `--backup-vault` writes a copy under `~/SecondBrain-backups` (or the configured folder) and leaves the vault usable in Obsidian.

## Windows

- [ ] Task Scheduler "SecondBrain Nightly" runs at the scheduled time (11:00 PM by default), with StartWhenAvailable so a missed run starts when the computer is next on.
- [ ] The Store stub for Python is not used. `py -3` or the real `python.exe` path is in the task.
- [ ] Hourly "SecondBrain Health" uses `pythonw.exe`, flashes no window, and does not call a bot on an ordinary day.
- [ ] Wake ping task (if installed) is registered from `templates/windows/SecondBrain-WakePing.xml` written as UTF-16, and `--check` does not print the key.
- [ ] Paths with spaces and `%LOCALAPPDATA%\SecondBrain` work.

## Linux

- [ ] Cron or the systemd user timer at the scheduled time (23:00 by default) with `Persistent=true` catches up after the machine was off.
- [ ] Hourly health timer or cron writes `watchdog.json` and does not call a bot on an ordinary day. `notify-send` is used when installed.
- [ ] A user systemd service does not require root.
- [ ] `--probe-access` reports a permission-denied folder without treating it as empty.


## Obsidian CLI

- [ ] With Obsidian 1.12.7 or newer open, and the command line interface registered on the PATH, a Grok Bot command on the owner's computer can run `obsidian help` and read the output on Mac, Windows, and Linux.
- [ ] If the app is closed, the installer is older than 1.12.7, or the CLI is off, the bot falls back to ordinary file commands and continues.
- [ ] `move` or `rename` is not used when Automatically update internal links is off.

## Evidence

Record the date (MM/DD/YY), OS version, Python path, job logs, and the report path for each checked item.
