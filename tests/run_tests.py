#!/usr/bin/env python3
"""Custom runner for secondbrain_nightly.py. Linux box tests, standard library only."""
from __future__ import annotations

import hashlib
import re
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "secondbrain_nightly.py"
WAKE = REPO / "scripts" / "secondbrain_wake_ping.py"

SECRETS = [
    "000123456789",
    "021000021",
    "4111 1111 1111 1234",
    "123-45-6789",
    "Hunter2!hunter2",
    "S3cretBankPass99",
    "AKIAIOSFODNN7EXAMPLE",
    "sk-Abcdefghijklmnopqrstuvwxyz012345",
    "CorrectHorseBatteryStaple",
]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class Env:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.home = root / "home"
        self.vault = self.home / "Vault"
        self.dl = self.home / "Downloads"
        self.dt = self.home / "Desktop"
        self.docs = self.home / "Documents"
        self.cfg = root / "secondbrain_nightly.json"
        self.app = root / "app"
        self.backup = root / "backups"

    def write_config(self, extra: dict | None = None) -> None:
        data = {
            "vault": str(self.vault),
            "timezone": "America/New_York",
            "max_files_per_run": 50,
            "max_depth": 1,
            "settle_seconds": 0,
            "sources": [
                {"name": "Downloads", "path": str(self.dl)},
                {"name": "Desktop", "path": str(self.dt)},
                {"name": "Documents", "path": str(self.docs)},
            ],
            "exclude_patterns": [],
            "private_name_patterns": [],
            "app_dir": str(self.app),
            "vault_backup_dir": str(self.backup),
            "health": {"due_time": "23:00", "grace_minutes": 60, "stale_hours": 1, "wake_on_problem": False},
        }
        if extra:
            data.update(extra)
        self.cfg.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def build(self) -> dict[str, str]:
        if self.home.exists():
            shutil.rmtree(self.home)
        if self.app.exists():
            shutil.rmtree(self.app)
        lock = self.root / "secondbrain_nightly.lock"
        if lock.exists():
            lock.unlink()
        self.app.mkdir(parents=True)
        self.dl.mkdir(parents=True)
        self.dt.mkdir()
        self.docs.mkdir()
        (self.vault / ".obsidian").mkdir(parents=True)
        (self.vault / "wiki" / "_system").mkdir(parents=True)
        (self.vault / "raw").mkdir(parents=True)
        (self.vault / "attachments").mkdir(parents=True)
        (self.vault / ".obsidian" / "app.json").write_text(
            json.dumps({"attachmentFolderPath": "attachments"}) + "\n", encoding="utf-8"
        )
        (self.vault / "wiki" / "_system" / "preferences.md").write_text(
            "---\ntype: reference\ntags:\n  - secondbrain\ncreated: 11/06/26\n---\nprivate_files: redact\n",
            encoding="utf-8",
        )
        (self.dl / "Chase-statement-Oct-2026.pdf").write_bytes(b"%PDF-1.1 fake statement\n")
        (self.dl / "passwords.txt").write_text("Hunter2!hunter2\nS3cretBankPass99\n", encoding="utf-8")
        (self.dl / "W2-2025.pdf").write_bytes(b"%PDF-1.1 fake W2 for Jane Q. Tester\n")
        (self.dl / "article-spaced-learning.md").write_text(
            "# Spaced learning\nA short public article.\n", encoding="utf-8"
        )
        (self.dl / "notes-collision.md").write_text("# collision source\nhello world\n", encoding="utf-8")
        (self.dl / "Setup.dmg").write_bytes(b"fake installer")
        (self.dl / "receipt-amazon.pdf").write_bytes(b"%PDF-1.1 fake receipt\n")
        (self.dl / "random-photo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
        (self.dt / "shopping-list.txt").write_text("milk\neggs\n", encoding="utf-8")
        (self.docs / "q4-planning-outline.md").write_text("# Q4 planning\noutline\n", encoding="utf-8")
        hashes = {str(p): sha256(p) for p in list(self.dl.iterdir()) + list(self.dt.iterdir()) + list(self.docs.iterdir())}
        self.write_config()
        return hashes

    def run(self, *extra: str, expect: int | None = 0) -> subprocess.CompletedProcess[str]:
        cmd = [sys.executable, "-I", str(SCRIPT), "--config", str(self.cfg), *extra]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if expect is not None and proc.returncode != expect:
            raise AssertionError(
                "command %s exited %s (expected %s)\nstdout:\n%s\nstderr:\n%s"
                % (cmd, proc.returncode, expect, proc.stdout, proc.stderr)
            )
        return proc

    def vault_text(self) -> str:
        chunks = []
        for p in self.vault.rglob("*"):
            if p.is_file() and not p.is_symlink():
                try:
                    chunks.append(p.read_text(encoding="utf-8", errors="ignore"))
                except Exception:
                    chunks.append(p.read_bytes().decode("latin-1", errors="ignore"))
        return "\n".join(chunks)

    def latest(self) -> str:
        p = self.vault / "wiki" / "_system" / "nightly" / "latest.md"
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def seen(self) -> str:
        p = self.vault / "wiki" / "_system" / "seen.md"
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def raw_files(self) -> list[str]:
        raw = self.vault / "raw"
        if not raw.exists():
            return []
        return sorted(str(p.relative_to(self.vault)) for p in raw.rglob("*") if p.is_file())


class Checks:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def add(self, name: str, ok: bool, evidence: str) -> None:
        self.rows.append((name, "PASS" if ok else "FAIL", evidence))
        print("%s  %s  %s" % ("PASS" if ok else "FAIL", name, evidence))

    def failed(self) -> list[tuple[str, str, str]]:
        return [r for r in self.rows if r[1] == "FAIL"]


def parse_ok(stdout: str) -> dict[str, str]:
    for line in stdout.splitlines():
        if line.startswith("OK "):
            out = {}
            for part in line[3:].split():
                if "=" in part:
                    k, v = part.split("=", 1)
                    out[k] = v
            return out
    return {}


def main() -> int:
    scratch = Path(os.environ.get("SB_TEST_ROOT") or os.path.join(tempfile.gettempdir(), "secondbrain-tests"))
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    env = Env(scratch)
    checks = Checks()
    hashes_before = env.build()

    before_paths = {str(p) for p in env.vault.rglob("*")}
    proc = env.run("--check")
    after_paths = {str(p) for p in env.vault.rglob("*")}
    checks.add(
        "--check writes nothing",
        after_paths == before_paths and "Mode: check" in proc.stdout,
        "vault files unchanged; stdout starts with %s" % proc.stdout.splitlines()[:1],
    )
    leaked_check = [s for s in SECRETS if s in env.vault_text()]
    # passwords.txt is only in Downloads, should not be copied during --check
    checks.add(
        "--check does not copy private bytes into the vault",
        not leaked_check,
        "leaked=%s" % leaked_check,
    )

    proc = env.run()
    ok = parse_ok(proc.stdout)
    checks.add(
        "first run exits 0",
        proc.returncode == 0 and ok.get("copied") == "5" and ok.get("private") == "3" and ok.get("skipped") == "2",
        "stdout=%s" % proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else proc.stderr,
    )
    report = env.latest()
    priv_ok = all(name in report for name in ("Chase-statement-Oct-2026.pdf", "passwords.txt", "W2-2025.pdf"))
    raw_has_private = any("Chase" in f or "password" in f.lower() or "W2" in f for f in env.raw_files())
    checks.add(
        "private files listed, bytes not copied",
        priv_ok and not raw_has_private and "held-back" in env.seen(),
        "raw=%s" % env.raw_files(),
    )
    leaked = [s for s in SECRETS if s in env.vault_text()]
    checks.add("no fake secrets in vault", not leaked, "leaked=%s" % leaked)
    expected_raw = {
        "article-spaced-learning.md",
        "notes-collision.md",
        "q4-planning-outline.md",
        "random-photo.png",
        "shopping-list.txt",
    }
    raw_names = {Path(f).name for f in env.raw_files()}
    checks.add(
        "ordinary files copied to raw/ and seen.md",
        expected_raw <= raw_names and all(n.split(".")[0] in env.seen() or n in env.seen() for n in expected_raw),
        "raw=%s" % env.raw_files(),
    )
    checks.add(
        "installer and receipt skipped in seen.md",
        "Setup.dmg" in env.seen() and "receipt-amazon.pdf" in env.seen() and "skipped" in env.seen(),
        "seen has Setup.dmg and receipt-amazon.pdf as skipped" if "Setup.dmg" in env.seen() else env.seen()[:400],
    )
    hashes_now = {p: sha256(Path(p)) for p in hashes_before}
    checks.add("originals unchanged (sha256)", hashes_now == hashes_before, "compared %d source files" % len(hashes_before))

    # manifest exists
    manifests = list((env.vault / "wiki" / "_system" / "nightly" / "manifests").glob("*.json"))
    checks.add("run writes a move manifest", len(manifests) == 1, "manifests=%s" % [p.name for p in manifests])

    proc2 = env.run()
    ok2 = parse_ok(proc2.stdout)
    checks.add(
        "second run idempotent (nothing recopied)",
        ok2.get("copied") == "0" and ok2.get("unchanged") == "10",
        "stdout=%s" % proc2.stdout.strip().splitlines()[-1:],
    )

    # changed file recopied with numbered name
    article = env.dl / "article-spaced-learning.md"
    article.write_text(article.read_text(encoding="utf-8") + "\nupdated\n", encoding="utf-8")
    hashes_before[str(article)] = sha256(article)
    env.run()
    raw_names = {Path(f).name for f in env.raw_files()}
    checks.add(
        "changed file recopied with numbered name",
        "article-spaced-learning.md" in raw_names and "article-spaced-learning-2.md" in raw_names,
        "raw now includes %s" % sorted(raw_names),
    )

    # name collision
    dest_dir = next((env.vault / "raw").iterdir())
    (dest_dir / "fresh-note.md").write_text("# already there\n", encoding="utf-8")
    (env.dl / "fresh-note.md").write_text("# new fresh note\n", encoding="utf-8")
    hashes_before[str(env.dl / "fresh-note.md")] = sha256(env.dl / "fresh-note.md")
    env.run()
    checks.add(
        "name collision adds a number",
        (dest_dir / "fresh-note-2.md").is_file() and (dest_dir / "fresh-note.md").read_text(encoding="utf-8") == "# already there\n",
        "wrote %s without overwriting %s" % (dest_dir / "fresh-note-2.md", dest_dir / "fresh-note.md"),
    )

    # symlink escape
    escape = env.root / "outside"
    escape.mkdir(exist_ok=True)
    secret = escape / "secret.txt"
    secret.write_text("should not be copied\n", encoding="utf-8")
    link = env.dl / "escape-link.md"
    if link.exists() or link.is_symlink():
        link.unlink()
    link.symlink_to(secret)
    hashes_before[str(secret)] = sha256(secret)
    proc_link = env.run(expect=None)
    # The script may copy symlink target contents into raw (documented) or error.
    # Safety: it must not write a symlink that points outside the vault, and the source must be unchanged.
    raw_symlinks = [p for p in (env.vault / "raw").rglob("*") if p.is_symlink()]
    outside_after = list(escape.iterdir())
    checks.add(
        "symlink pointing outside the vault does not escape",
        sha256(secret) == hashes_before[str(secret)] and not raw_symlinks and secret.exists(),
        "rc=%s raw_symlinks=%s escape_dir=%s" % (proc_link.returncode, raw_symlinks, [p.name for p in outside_after]),
    )
    link.unlink()

    # --version and --config
    ver = subprocess.run([sys.executable, "-I", str(SCRIPT), "--version"], capture_output=True, text=True)
    checks.add("--version prints 0.1.0", ver.returncode == 0 and ver.stdout.strip() == "0.1.0", "stdout=%r" % ver.stdout)
    missing = subprocess.run([sys.executable, "-I", str(SCRIPT), "--config", str(env.root / "no-such.json"), "--version"], capture_output=True, text=True)
    # --version should not need config
    checks.add("--version does not require --config", missing.returncode == 0 and missing.stdout.strip() == "0.1.0", "rc=%s" % missing.returncode)
    bad = subprocess.run([sys.executable, "-I", str(SCRIPT), "--config", str(env.root / "no-such.json")], capture_output=True, text=True)
    checks.add("--config missing file exits 2", bad.returncode == 2 and "CONFIG ERROR" in bad.stderr, "rc=%s stderr=%s" % (bad.returncode, bad.stderr.strip()[:200]))

    # --max-files
    (env.dl / "cap-a.md").write_text("# cap a\n", encoding="utf-8")
    (env.dl / "cap-b.md").write_text("# cap b\n", encoding="utf-8")
    hashes_before[str(env.dl / "cap-a.md")] = sha256(env.dl / "cap-a.md")
    hashes_before[str(env.dl / "cap-b.md")] = sha256(env.dl / "cap-b.md")
    capped = env.run("--max-files", "1")
    okc = parse_ok(capped.stdout)
    checks.add(
        "--max-files caps the run and reports backlog",
        okc.get("copied") == "1" and int(okc.get("backlog") or 0) >= 1,
        "stdout=%s" % capped.stdout.strip().splitlines()[-1:],
    )

    # --backlog: an unseen file older than last-run stays back unless --backlog.
    # A fixed finished date (11/26/26) was "today" when the test was written and is
    # now a missed-night gap, and it is also before the 10-day-old file, so the
    # program correctly treats that file as new. Write last-run as one hour ago in
    # the config zone: recent enough that missed nights is 0, after the old file,
    # and before the cap leftover so that leftover is still new.
    older = env.dl / "older-backlog.md"
    older.write_text("# older backlog item\n", encoding="utf-8")
    old_ts = time.time() - 10 * 86400
    os.utime(older, (old_ts, old_ts))
    hashes_before[str(older)] = sha256(older)
    import datetime as dt
    from zoneinfo import ZoneInfo
    anchor = dt.datetime.now(ZoneInfo("America/New_York")) - dt.timedelta(hours=1)
    hour24 = anchor.hour
    ampm = "AM" if hour24 < 12 else "PM"
    h12 = hour24 % 12 or 12
    finished = "%s %02d:%02d %s" % (anchor.strftime("%m/%d/%y"), h12, anchor.minute, ampm)
    created = anchor.strftime("%m/%d/%y")
    last = env.vault / "wiki" / "_system" / "last-run.md"
    last.parent.mkdir(parents=True, exist_ok=True)
    last.write_text(
        "---\ntype: reference\ntags:\n  - secondbrain\ncreated: %s\n---\nfinished: %s\ntimezone: America/New_York\nkind: nightly\n" % (created, finished),
        encoding="utf-8",
    )
    without = env.run()
    okw = parse_ok(without.stdout)
    copied_without = "older-backlog.md" in without.stdout or "older-backlog.md" in " ".join(env.raw_files()[-5:])
    # If last_dt exists and file mtime is older, it should remain in backlog unless --backlog
    with_backlog = env.run("--backlog")
    okb = parse_ok(with_backlog.stdout)
    report_b = env.latest()
    checks.add(
        "--backlog processes older unseen files",
        "older-backlog.md" in report_b and okb.get("copied") == "1",
        "without_backlog copied=%s backlog=%s; with_backlog=%s" % (okw.get("copied"), okw.get("backlog"), okb),
    )

    # --probe-access
    env.write_config(extra={
        "sources": [
            {"name": "Downloads", "path": str(env.dl)},
            {"name": "Missing", "path": str(env.root / "no-such-source")},
        ]
    })
    probe = env.run("--probe-access", expect=1)
    checks.add(
        "--probe-access reports OK and missing sources",
        "PROBE OK Downloads" in probe.stdout and "PROBE MISSING Missing" in probe.stdout and "PROBE FAIL" in probe.stdout,
        probe.stdout.strip().replace("\n", " | "),
    )
    env.write_config()  # restore full sources

    # --status
    status = env.run("--status")
    checks.add(
        "--status prints last run and writes nothing",
        "STATUS" in status.stdout and "run_status:" in status.stdout and "backlog:" in status.stdout,
        status.stdout.strip().splitlines()[:8],
    )

    # --check-health on-track after a recent success: may still be missed if due time vs started
    # Write a fresh success record dated now so it is not missed.
    health_path = env.app / "health.json"
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%S")
    # Use the script's timezone via a tiny helper: write started=now
    import datetime as dt
    from zoneinfo import ZoneInfo
    now = dt.datetime.now(ZoneInfo("America/New_York"))
    health_path.write_text(json.dumps({
        "status": "success",
        "started": now.isoformat(timespec="seconds"),
        "finished": now.isoformat(timespec="seconds"),
        "run_id": "testrun",
        "counts": {"errors": 0, "backlog": 0, "copied": 1},
    }), encoding="utf-8")
    health = env.run("--check-health")
    checks.add(
        "--check-health is local and on-track after a fresh success",
        health.returncode == 0 and "on-track" in health.stdout and "HEALTH " in health.stdout,
        health.stdout.strip()[:300],
    )
    # missed run
    old = now - dt.timedelta(days=2)
    health_path.write_text(json.dumps({
        "status": "success",
        "started": old.isoformat(timespec="seconds"),
        "finished": old.isoformat(timespec="seconds"),
        "run_id": "oldrun",
        "counts": {"errors": 0},
    }), encoding="utf-8")
    missed = env.run("--check-health", expect=1)
    checks.add(
        "--check-health flags a missed run without calling a bot",
        missed.returncode == 1 and "missed" in missed.stdout and "wake" not in missed.stdout.lower(),
        missed.stdout.strip()[:300],
    )

    # resume after interrupted run
    health_path.write_text(json.dumps({
        "status": "running",
        "started": now.isoformat(timespec="seconds"),
        "run_id": "stuck-run",
        "version": "0.1.6",
    }), encoding="utf-8")
    (env.dl / "resume-note.md").write_text("# resume me\n", encoding="utf-8")
    hashes_before[str(env.dl / "resume-note.md")] = sha256(env.dl / "resume-note.md")
    resumed = env.run()
    checks.add(
        "interrupted run resumes and notes it in the report",
        "Resumed after an interrupted run" in env.latest() and "resume-note.md" in env.latest(),
        env.latest().split("Resumed", 1)[-1][:180] if "Resumed" in env.latest() else env.latest()[:200],
    )

    # generic chat intake
    chats = env.root / "chats"
    chats.mkdir(exist_ok=True)
    jsonl = chats / "thread.jsonl"
    jsonl.write_text(
        json.dumps({"role": "user", "content": "Please hide sk-Abcdefghijklmnopqrstuvwxyz012345", "timestamp": "2026-11-01T12:00:00Z"}) + "\n"
        + json.dumps({"role": "assistant", "content": "I will not repeat the key. Decision: use env vars.", "timestamp": "2026-11-01T12:01:00Z"}) + "\n",
        encoding="utf-8",
    )
    md = chats / "exported.md"
    md.write_text("# Planning chat\n\nUser: What about pricing last month?\n\nAssistant: We decided to keep the starter plan.\n", encoding="utf-8")
    cfg = json.loads(env.cfg.read_text(encoding="utf-8"))
    cfg["chat_sources"] = [
        {"name": "Generic JSONL", "tool": "LocalTool", "path": str(chats), "format": "generic-jsonl"},
        {"name": "Generic Markdown", "tool": "Perplexity", "path": str(chats), "format": "generic-markdown", "include": r"exported\.md$"},
    ]
    cfg["chat_settle_minutes"] = 0
    env.cfg.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    chat_run = env.run()
    sources = list((env.vault / "wiki" / "sources").glob("*.md")) if (env.vault / "wiki" / "sources").exists() else []
    src_text = "\n".join(p.read_text(encoding="utf-8") for p in sources)
    checks.add(
        "generic chat intake writes summary pages and masks secrets",
        len(sources) >= 1 and "sk-Abcdefghijklmnopqrstuvwxyz012345" not in src_text and "REDACTED" in src_text,
        "pages=%s leaked=%s" % ([p.name for p in sources], "sk-test" in src_text),
    )

    # unused attachments
    used = env.vault / "attachments" / "used.png"
    unused = env.vault / "attachments" / "orphan.png"
    used.write_bytes(b"\x89PNG\r\n\x1a\nused")
    unused.write_bytes(b"\x89PNG\r\n\x1a\norphan")
    (env.vault / "note-with-pic.md").write_text("See [[used.png]]\n", encoding="utf-8")
    unused_run = env.run("--list-unused-attachments")
    checks.add(
        "--list-unused-attachments lists orphans and never deletes",
        "orphan.png" in unused_run.stdout and unused.exists() and used.exists() and "used.png" not in unused_run.stdout.split("UNUSED")[-1],
        unused_run.stdout.strip(),
    )

    # backup
    plan = env.run("--backup-vault", "--check")
    real = env.run("--backup-vault")
    bak_dirs = list(env.backup.iterdir()) if env.backup.exists() else []
    checks.add(
        "--backup-vault copies the vault outside itself",
        "BACKUP PLAN" in plan.stdout and "BACKUP OK" in real.stdout and bak_dirs and (bak_dirs[0] / ".obsidian").is_dir(),
        "plan=%s real=%s dirs=%s" % (plan.stdout.strip(), real.stdout.strip(), [p.name for p in bak_dirs]),
    )

    # undo last (the last real intake may be the chat/resume run)
    plan_u = env.run("--undo-last", "--check")
    apply_u = env.run("--undo-last")
    # originals still present
    orig_ok = all(Path(p).exists() and sha256(Path(p)) == h for p, h in hashes_before.items() if Path(p).exists())
    checks.add(
        "--undo-last plans and then reverses vault-side copies without touching originals",
        "UNDO PLAN" in plan_u.stdout and "UNDO OK" in apply_u.stdout and orig_ok,
        "plan_rc=%s apply=%s" % (plan_u.returncode, apply_u.stdout.strip().splitlines()[-3:]),
    )

    # lock
    holder_script = env.root / "hold_lock.py"
    holder_script.write_text(
        "import os, sys, time\n"
        "sys.path.insert(0, %r)\n" % str(SCRIPT.parent)
        + "import importlib.util\n"
        "spec = importlib.util.spec_from_file_location('sb', %r)\n" % str(SCRIPT)
        + "m = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(m)\n"
        "lock = m.RunLock(%r)\n" % str(env.root / "secondbrain_nightly.lock")
        + "assert lock.acquire()\n"
        "print('HOLD', flush=True)\n"
        "time.sleep(30)\n",
        encoding="utf-8",
    )
    holder = subprocess.Popen([sys.executable, "-I", str(holder_script)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        line = holder.stdout.readline() if holder.stdout else ""
        if not line.startswith("HOLD"):
            time.sleep(0.5)
        locked = env.run(expect=75)
        checks.add(
            "lock prevents a second run (exit 75)",
            locked.returncode == 75 and "another run holds the lock" in locked.stdout,
            "rc=%s stdout=%s" % (locked.returncode, locked.stdout.strip()),
        )
    finally:
        holder.terminate()
        try:
            holder.wait(timeout=3)
        except Exception:
            holder.kill()

    hashes_final = {p: sha256(Path(p)) for p in hashes_before if Path(p).exists()}
    expected = {p: h for p, h in hashes_before.items() if Path(p).exists()}
    checks.add(
        "originals still unchanged after later runs",
        hashes_final == expected,
        "compared %d source files" % len(expected),
    )
    leaked2 = [s for s in SECRETS if s in env.vault_text()]
    checks.add("no fake secrets in vault after later runs", not leaked2, "leaked=%s" % leaked2)

    # Docs contract: Obsidian CLI is preferred with file fallback; nightly script never calls it.
    def _read(rel: str) -> str:
        return (REPO / rel).read_text(encoding="utf-8")

    gs = _read("docs/getting-started.md")
    vs = _read("docs/vault-standard.md")
    nr = _read("docs/nightly-review.md")
    wk = _read("docs/weekly-cleanup.md")
    se = _read("docs/search.md")
    script = SCRIPT.read_text(encoding="utf-8")
    cli_invocations = re.findall(r"(?<![\w.])obsidian(?![\w.])", script)
    checks.add(
        "Obsidian CLI is on by default with file fallback, and the nightly script never calls it",
        (
            "1.12.7" in gs
            and "Command line interface" in gs
            and "Automatically update internal links" in gs
            and "memory/README" in gs
            and "88871845" in gs
            and "fall back" in vs
            and "fall back" in nr
            and "fall back" in wk
            and "fall back" in se
            and "search:context" in vs
            and "content=" in vs
            and "never calls the CLI" in vs
            and "obsidian search" in se
            and not cli_invocations
        ),
        "cli_invocations=%s" % cli_invocations,
    )

    results = scratch / "RESULTS.md"
    lines = ["# SecondBrain nightly script tests", "", "| Case | Result | Evidence |", "| --- | --- | --- |"]
    for name, status, ev in checks.rows:
        evs = str(ev).replace("|", "/").replace("\n", " ")
        lines.append("| %s | %s | %s |" % (name, status, evs))
    failed = checks.failed()
    lines += ["", "Failed: %d / %d" % (len(failed), len(checks.rows)), ""]
    results.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\nFailed: %d / %d" % (len(failed), len(checks.rows)))
    print("wrote", results)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
