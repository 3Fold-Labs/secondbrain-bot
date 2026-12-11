#!/usr/bin/env python3
"""Checks that files from folder sources are credited to the AI tool behind them."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / 'scripts' / 'secondbrain_nightly.py'


def load_module():
  spec = importlib.util.spec_from_file_location('secondbrain_nightly', SCRIPT)
  mod = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(mod)
  return mod


def main() -> int:
  mod = load_module()
  failures = []

  def expect(name, got, want):
    ok = got == want
    print('%s  %s  got=%r want=%r' % ('PASS' if ok else 'FAIL', name, got, want))
    if not ok:
      failures.append(name)

  plain = {'name': 'Downloads', 'path': '/h/Downloads', 'tool': '', 'tool_rules': []}
  expect('no hint falls to Other AI', mod.tool_for_path(plain, '/h/Downloads/notes.md'), 'Other AI')
  expect('codex folder is credited to Codex', mod.tool_for_path(plain, '/h/.codex/memories/a.md'), 'Codex')
  expect('claude folder is credited to Claude', mod.tool_for_path(plain, '/h/.claude/plans/a.md'), 'Claude')
  expect('grok workspace download is credited to Grok', mod.tool_for_path(plain, '/h/Downloads/abc-grok-workspace/a.md'), 'Grok')
  expect('ChatGPT export folder is credited to ChatGPT', mod.tool_for_path(plain, '/h/Docs/ChatGPT side chats/a.md'), 'ChatGPT')
  expect('claude-named file suffix is credited to Claude', mod.tool_for_path(plain, '/h/Downloads/plan.claude.html'), 'Claude')
  expect('folder named for a topic is not a tool', mod.tool_for_path(plain, '/h/Downloads/codexample/a.md'), 'Other AI')
  named = {'name': 'Work', 'path': '/h/Work', 'tool': 'Cursor', 'tool_rules': []}
  expect('named source tool beats folder hints', mod.tool_for_path(named, '/h/.codex/a.md'), 'Cursor')
  ruled = {'name': 'Work', 'path': '/h/Work', 'tool': 'Cursor', 'tool_rules': [(mod.re.compile(r'/Specs/'), 'Grok')]}
  expect('tool_rules beat the named tool', mod.tool_for_path(ruled, '/h/Work/Specs/a.md'), 'Grok')

  with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    vault = root / 'Vault'
    (vault / 'raw').mkdir(parents=True)
    src = root / 'Work'
    (src / 'Specs').mkdir(parents=True)
    (src / 'Specs' / 'a.md').write_text('# Spec\n\nPlain text.\n')
    (src / 'b.md').write_text('# Other\n\nPlain text.\n')
    cfg = root / 'cfg.json'
    cfg.write_text(json.dumps({'vault': str(vault), 'timezone': 'America/New_York', 'max_depth': 2, 'settle_seconds': 0,
                               'sources': [{'name': 'Work', 'path': str(src), 'tool_rules': [{'match': '/Specs/', 'tool': 'Grok'}]}]}))
    out = subprocess.run([sys.executable, '-I', str(SCRIPT), '--config', str(cfg), '--check'], capture_output=True, text=True)
    text = out.stdout
    expect('check run succeeds', out.returncode, 0)
    expect('rule-matched file reports Grok', '| Grok |' in text, True)
    expect('unmatched file reports Other AI', '| Other AI |' in text, True)
    expect('no Plain file label', 'Plain file' in text, False)
    bad = root / 'bad.json'
    bad.write_text(json.dumps({'vault': str(vault), 'sources': [{'name': 'W', 'path': str(src), 'tool_rules': [{'match': '(', 'tool': 'X'}]}]}))
    out = subprocess.run([sys.executable, '-I', str(SCRIPT), '--config', str(bad), '--check'], capture_output=True, text=True)
    expect('bad tool_rules pattern exits 2', out.returncode, 2)

  print('Failed: %d' % len(failures))
  return 1 if failures else 0


if __name__ == '__main__':
  sys.exit(main())
