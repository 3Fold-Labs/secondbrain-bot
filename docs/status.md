# Status check

Use this when the owner asks "are you working?", "did last night run?", or anything like a health or status check.

1. On their computer, run the intake script with `--status`. It writes nothing and uses no AI. It prints last run status, run id, times, errors, backlog, copied, private, and the watchdog status.
2. If you cannot run it, read `wiki/_system/last-run.md`, the newest dated file in `wiki/_system/nightly/` (not only `latest.md` if you also need prior nights), and, when the path is in memory, `health.json` and `watchdog.json` in the script's app folder.
3. Reply with: whether the last run succeeded, when it finished (owner's time zone), any errors, backlog remaining, and whether the hourly watchdog is on-track or has a problem. If the owner declined the scheduler, say that intake runs only when they ask, not that it failed.
4. If the watchdog shows missed, failed, or stuck, lead with that on a bold line and what you will do next (usually: run the script now, or wait until the computer is on).
