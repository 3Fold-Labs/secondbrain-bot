#!/usr/bin/env python3
"""SecondBrain nightly vault dashboard.

Reads SecondBrain's reports and system notes, counts vault notes, and reads
the recorded notes' source properties and links. Standard library only.

  --build   write a self-contained page to wiki/_system/dashboard.html
  --serve   serve the page live on 127.0.0.1 only, rebuilt on every load
  --launch  open the live page in the browser, starting --serve if needed
  --check   print the numbers as JSON and write nothing
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
from typing import Any

VERSION = '0.1.0'
APP_ID = 'secondbrain-dashboard'
DEFAULT_PORT = 8770
STALE_HOURS = 26
HISTORY_NIGHTS = 30
MAX_NOTE_BYTES = 2 * 1024 * 1024
TAG_SCAN_LIMIT = 20000
ROOT_INSTRUCTION_FILES = {'README.md', 'AGENTS.md', 'CLAUDE.md', 'GEMINI.md', 'CLAUDE.local.md'}
LOG_VERBS = ('copied', 'wrote', 'moved', 'frontmatter', 'related', 'skipped', 'redacted', 'held-back', 'skipped-open')
REPORT_NAME_RX = re.compile(r'^(\d{4})-(\d{2})-(\d{2})(?:-\d{4})?(?:-\d+)?\.md$')
SUMMARY_RX = re.compile(r'Copied:\s*(\d+)\.\s*Private:\s*(\d+)\.\s*Skipped:\s*(\d+)\.\s*Unchanged:\s*(\d+)\.\s*Errors:\s*(\d+)\.\s*Backlog remaining:\s*(\d+)')
SUMMARY2_RX = re.compile(r'Masked:\s*(\d+)\.\s*Duplicates:\s*(\d+)\.\s*Chats summarized:\s*(\d+)\.\s*Chats skipped:\s*(\d+)\.\s*Chats unchanged:\s*(\d+)\.\s*Chat backlog:\s*(\d+)\.\s*Originals masked:\s*(\d+)\.\s*Chats to wrap up:\s*(\d+)')
EXTRA_KEYS = ('masked', 'duplicates', 'chats', 'chats_skipped', 'chats_unchanged', 'chat_backlog', 'originals_masked', 'wrapup')
CAUGHT_RX = re.compile(r'Caught up on (\d+) missed nights?', re.I)
LOG_HEAD_RX = re.compile(r'^#{1,6}\s+(\d{1,2})/(\d{1,2})/(\d{2,4})(?:\s+(\d{1,2}):(\d{2})\s*([AaPp][Mm])?)?\D*?(setup|nightly|weekly|monthly)\b', re.I)
INLINE_TAG_RX = re.compile(r'(?:^|\s)#[A-Za-z0-9_/-]*[A-Za-z_/-][A-Za-z0-9_/-]*')
CONFLICT_RX = re.compile(r'(conflicted copy|sync-conflict|\(conflict\)|conflict \d{4}-\d{2}-\d{2})', re.I)
WIKI_LINK_RX = re.compile(r'\[\[([^\[\]\n]+)\]\]')
MARKDOWN_LINK_RX = re.compile(r'\[[^\]\n]*\]\(\s*(?:<([^<>\n]+)>|((?:\\.|[^\s()])+))(?:\s+"[^"\n]*")?\s*\)')
NON_LINK_TEXT_RX = re.compile(r'(?ms)^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?(?:^[ \t]*\1[ \t]*$|\Z)|<!--.*?-->|(?-s:`+[^\n`]+`+)')


class WriteDenied(Exception):
  pass


# ----------------------------------------------------------------- paths

def _norm(path: str) -> str:
  return os.path.abspath(os.path.expanduser(path))


def _key(path: str) -> str:
  path = os.path.abspath(path)
  return os.path.normcase(path)


def under(path: str, root: str) -> bool:
  p, r = _key(path), _key(root)
  if p == r:
    return True
  prefix = r if r.endswith(os.sep) else r + os.sep
  return p.startswith(prefix)


def _components(path: str) -> list[str]:
  if os.name == 'nt':
    drive, tail = os.path.splitdrive(path)
    walk = drive + os.sep
    rest = [p for p in tail.split(os.sep) if p]
  else:
    walk = os.sep
    rest = [p for p in path.split(os.sep) if p]
  out = []
  for comp in rest:
    walk = os.path.join(walk, comp)
    out.append(walk)
  return out


def assert_write_ok(dest: str, vault: str) -> str:
  """Same rule as the nightly script: inside the vault, no symlink anywhere on the way."""
  dest = _norm(dest)
  vault = _norm(vault)
  if not under(dest, vault):
    raise WriteDenied('path is outside the vault: %s' % dest)
  for step in _components(dest):
    if os.path.lexists(step) and os.path.islink(step):
      raise WriteDenied('refusing to write through a symlink: %s' % step)
  real_vault = os.path.realpath(vault)
  probe = os.path.dirname(dest)
  while probe and not os.path.lexists(probe):
    nxt = os.path.dirname(probe)
    if nxt == probe:
      break
    probe = nxt
  if probe and os.path.lexists(probe):
    would_be = os.path.abspath(os.path.join(os.path.realpath(probe), os.path.relpath(dest, probe)))
    if not under(would_be, real_vault):
      raise WriteDenied('resolved path escapes the vault: %s' % would_be)
  return dest


def safe_makedirs(path: str, vault: str) -> None:
  vault = _norm(vault)
  for step in _components(_norm(path)):
    if os.path.lexists(step):
      if os.path.islink(step):
        raise WriteDenied('refusing to write through a symlink: %s' % step)
      if not os.path.isdir(step):
        raise WriteDenied('not a folder: %s' % step)
    else:
      if not under(step, vault):
        raise WriteDenied('refusing to create a folder outside the vault: %s' % step)
      os.mkdir(step)


def atomic_write_text(path: str, text: str, vault: str) -> None:
  path = assert_write_ok(path, vault)
  parent = os.path.dirname(path)
  safe_makedirs(parent, vault)
  fd, tmp = tempfile.mkstemp(prefix='.sb-dash-', suffix='.tmp', dir=parent)
  try:
    with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as fh:
      fh.write(text)
      fh.flush()
      os.fsync(fh.fileno())
    if os.path.lexists(path) and os.path.islink(path):
      raise WriteDenied('refusing to replace a symlink: %s' % path)
    os.replace(tmp, path)
    tmp = ''
  finally:
    if tmp and os.path.lexists(tmp):
      try:
        os.unlink(tmp)
      except OSError:
        pass


def read_text(path: str, limit: int = MAX_NOTE_BYTES) -> str:
  try:
    if os.path.islink(path) or not os.path.isfile(path):
      return ''
    with open(path, encoding='utf-8', errors='replace') as fh:
      return fh.read(limit)
  except OSError:
    return ''


def vault_file(vault: str, path: str) -> str:
  """Return the vault-relative name of an existing, visible file."""
  if not path:
    return ''
  full = os.path.abspath(os.path.join(vault, path.replace('\\', '/')))
  if not under(full, vault):
    return ''
  rel = os.path.relpath(full, vault).replace(os.sep, '/')
  if rel.startswith('wiki/_system/') or any(part.startswith('.') for part in rel.split('/')):
    return ''
  canonical = os.path.join(os.path.realpath(vault), *rel.split('/'))
  if _key(os.path.realpath(full)) != _key(canonical) or not os.path.isfile(full):
    return ''
  return rel


# ----------------------------------------------------------------- config and time

def default_config_path() -> str:
  return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'secondbrain_nightly.json')


def load_settings(config_path: str | None, vault_arg: str | None) -> dict[str, Any]:
  data: dict[str, Any] = {}
  path = config_path or default_config_path()
  if os.path.isfile(path):
    try:
      with open(path, encoding='utf-8') as fh:
        loaded = json.load(fh)
      if isinstance(loaded, dict):
        data = loaded
    except (OSError, ValueError) as e:
      if not vault_arg:
        raise SystemExit('CONFIG ERROR: cannot read %s: %s' % (path, e))
  elif config_path:
    raise SystemExit('CONFIG ERROR: config not found: %s' % path)
  vault = vault_arg or data.get('vault')
  if not vault or not isinstance(vault, str):
    raise SystemExit('CONFIG ERROR: pass --vault or a nightly config with a "vault" path')
  sources = []
  for src in data.get('sources') or []:
    if isinstance(src, dict) and src.get('path'):
      sources.append({'name': str(src.get('name') or os.path.basename(str(src['path'])) or 'source'), 'path': _norm(str(src['path']))})
  tz_name = str(data.get('timezone') or '')
  app_dir = _norm(str(data.get('app_dir') or os.path.dirname(os.path.abspath(path))))
  return {'vault': _norm(vault), 'sources': sources, 'tz': get_tz(tz_name), 'timezone_name': tz_name, 'app_dir': app_dir}


def get_tz(name: str) -> dt.tzinfo:
  if name:
    try:
      from zoneinfo import ZoneInfo
      return ZoneInfo(name)
    except Exception:
      pass
  return dt.datetime.now().astimezone().tzinfo or dt.timezone.utc


def parse_finished(value: str, tz: dt.tzinfo) -> dt.datetime | None:
  value = value.strip()
  for fmt in ('%m/%d/%y %I:%M %p', '%m/%d/%Y %I:%M %p', '%m/%d/%y %H:%M', '%m/%d/%Y %H:%M'):
    try:
      return dt.datetime.strptime(value, fmt).replace(tzinfo=tz)
    except ValueError:
      continue
  return None


def front_fields(text: str) -> dict[str, str]:
  out: dict[str, str] = {}
  for line in text.splitlines():
    m = re.match(r'^\s*([A-Za-z_][\w-]*):\s*(.*?)\s*$', line)
    if m and m.group(1).lower() not in out:
      out[m.group(1).lower()] = m.group(2)
  return out


def frontmatter(text: str) -> tuple[str, str]:
  if not text.startswith('---'):
    return '', text
  end = text.find('\n---', 3)
  if end < 0:
    return '', text
  return text[3:end], text[end + 4:]


def fm_tags(fm: str) -> list[str]:
  tags: list[str] = []
  lines = fm.splitlines()
  for i, line in enumerate(lines):
    m = re.match(r'^(tags|tag):\s*(.*)$', line.strip())
    if not m:
      continue
    rest = m.group(2).strip()
    if rest.startswith('['):
      tags += [t.strip().strip('\'"').lstrip('#') for t in rest.strip('[]').split(',') if t.strip()]
    elif rest:
      tags += [t.strip().strip('\'"').lstrip('#') for t in re.split(r'[,\s]+', rest) if t.strip()]
    else:
      for nxt in lines[i + 1:]:
        mm = re.match(r'^\s*-\s+(.+)$', nxt)
        if not mm:
          break
        tags.append(mm.group(1).strip().strip('\'"').lstrip('#'))
  return [t for t in tags if t]


def has_tags(text: str) -> bool:
  fm, body = frontmatter(text)
  if fm and fm_tags(fm):
    return True
  body = re.sub(r'```.*?```', '', body, flags=re.S)
  return bool(INLINE_TAG_RX.search(body))


def fmt_day(d: dt.date) -> str:
  return d.strftime('%m/%d/%y')


def fmt_when(t: dt.datetime) -> str:
  return t.strftime('%m/%d/%y %I:%M %p')


# ----------------------------------------------------------------- readers

def tool_label(raw: str) -> str:
  raw = (raw or '').strip()
  return 'Other AI' if raw.lower() in ('', 'plain file', 'unknown') else raw


def source_of(path: str, sources: list[dict[str, str]]) -> str:
  best, best_len = '', -1
  for src in sources:
    if under(path, src['path']) and len(src['path']) > best_len:
      best, best_len = src['name'], len(src['path'])
  if best:
    return best
  parts = [p for p in re.split(r'[\\/]', path) if p]
  return parts[-2] if len(parts) >= 2 else 'Other'


def parse_report(path: str, name: str, sources: list[dict[str, str]], tz: dt.tzinfo) -> dict[str, Any] | None:
  m = REPORT_NAME_RX.match(name)
  if not m:
    return None
  text = read_text(path)
  if not text:
    return None
  try:
    night = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
  except ValueError:
    return None
  fm, body = frontmatter(text)
  fields = front_fields(body.split('# ', 1)[0] if '# ' in body else body)
  fields.update({k: v for k, v in front_fields(fm).items() if k not in fields})
  rep: dict[str, Any] = {'file': name, 'night': night, 'finished': parse_finished(fields.get('finished', ''), tz),
                         'copied': [], 'chats': [], 'private': [], 'skipped': [], 'errors': [], 'caught_up': 0, 'items': [], 'wrapup': [], 'masked': [], 'originals': '',
                         'counts': {'copied': 0, 'private': 0, 'skipped': 0, 'unchanged': 0, 'errors': 0, 'backlog': 0}}
  sm = SUMMARY_RX.search(body)
  if sm:
    keys = ('copied', 'private', 'skipped', 'unchanged', 'errors', 'backlog')
    rep['counts'] = {k: int(v) for k, v in zip(keys, sm.groups())}
  rep['counts'].update({k: 0 for k in EXTRA_KEYS})
  sm2 = SUMMARY2_RX.search(body)
  if sm2:
    rep['counts'].update({k: int(v) for k, v in zip(EXTRA_KEYS, sm2.groups())})
  cm = CAUGHT_RX.search(body)
  if cm:
    rep['caught_up'] = int(cm.group(1))
  section = ''
  for line in body.splitlines():
    s = line.strip()
    if s.startswith('## '):
      section = s[3:].strip().lower()
      continue
    if section == 'items' and s.startswith('|') and not s.startswith('| item') and not s.startswith('| ---'):
      cells = [c.strip() for c in s.strip('|').split('|')]
      if len(cells) >= 6:
        rep['items'].append({'item': cells[0], 'source': cells[1], 'tool': tool_label(cells[2]), 'project': cells[3] or 'Unassigned', 'status': cells[4], 'path': cells[5], 'night': night})
      continue
    if not s.startswith('- ') or s == '- none':
      continue
    item = s[2:]
    ticks = re.findall(r'`([^`]*)`', item)
    if section == 'copied' and ticks:
      rep['copied'].append({'path': ticks[0], 'dest': ticks[1] if len(ticks) > 1 else '', 'source': source_of(ticks[0], sources)})
    elif section == 'chats':
      receipt = re.match(r'^([^:]+):.+ -> `([^`]+)` \((?:new page|updated)\b', item)
      if receipt:
        rep['chats'].append({'path': receipt[2], 'tool': tool_label(receipt[1])})
    elif section == 'private' and ticks:
      rep['private'].append({'path': ticks[0], 'source': source_of(ticks[0], sources)})
    elif section == 'skipped' and ticks:
      reason = re.search(r'\(([^()]*(?:\([^()]*\))?[^()]*)\)\s*$', item)
      rep['skipped'].append({'path': ticks[0], 'reason': reason.group(1) if reason else '', 'source': source_of(ticks[0], sources)})
    elif section == 'errors':
      rep['errors'].append(item)
    elif section == 'chats to wrap up':
      rep['wrapup'].append(item)
    elif section == 'masked secrets' and ticks:
      rep['masked'].append({'path': ticks[0], 'patterns': item.rsplit(':', 1)[-1].strip()})
    elif section == 'chat originals masked in place' and not rep['originals']:
      rep['originals'] = item
  return rep


def read_reports(vault: str, sources: list[dict[str, str]], tz: dt.tzinfo) -> list[dict[str, Any]]:
  folder = os.path.join(vault, 'wiki', '_system', 'nightly')
  if os.path.islink(folder) or not os.path.isdir(folder):
    return []
  out = []
  for name in sorted(os.listdir(folder)):
    rep = parse_report(os.path.join(folder, name), name, sources, tz)
    if rep:
      out.append(rep)
  def order(r: dict[str, Any]) -> tuple:
    m = re.match(r'^\d{4}-\d{2}-\d{2}(?:-(\d{4}))?(?:-(\d+))?\.md$', r['file'])
    return (r['night'], r['finished'] or dt.datetime.min.replace(tzinfo=tz), int(m.group(1) or -1) if m else -1, int(m.group(2) or 1) if m else 0)
  out.sort(key=order)
  return out


def read_seen(vault: str) -> dict[str, Any]:
  text = read_text(os.path.join(vault, 'wiki', '_system', 'seen.md'), 64 * 1024 * 1024)
  latest: dict[str, dict[str, str]] = {}
  for line in text.splitlines():
    s = line.strip()
    if ' | ' not in s or s.startswith('path |'):
      continue
    parts = [p.strip() for p in s.split('|')]
    if len(parts) < 6:
      continue
    latest[parts[0]] = {'path': parts[0], 'status': parts[3].lower(), 'date': parts[4], 'detail': '|'.join(parts[5:]).strip()}
  status: dict[str, int] = {}
  for row in latest.values():
    status[row['status']] = status.get(row['status'], 0) + 1
  return {'rows': latest, 'status': status}


def _log_path(raw: str, vault: str) -> str:
  raw = raw.strip().strip('`').strip()
  if not raw:
    return ''
  if os.path.isabs(raw) or re.match(r'^[A-Za-z]:[\\/]', raw):
    return _norm(raw)
  return _norm(os.path.join(vault, raw))


def read_log(vault: str, tz: dt.tzinfo) -> list[dict[str, Any]]:
  text = read_text(os.path.join(vault, 'wiki', 'log.md'), 32 * 1024 * 1024)
  entries: list[dict[str, Any]] = []
  cur: dict[str, Any] | None = None
  for line in text.splitlines():
    hm = LOG_HEAD_RX.match(line.strip())
    if hm:
      mo, da, yr = int(hm.group(1)), int(hm.group(2)), int(hm.group(3))
      yr = yr + 2000 if yr < 100 else yr
      try:
        day = dt.date(yr, mo, da)
      except ValueError:
        cur = None
        continue
      when = None
      if hm.group(4):
        hour, minute, ampm = int(hm.group(4)), int(hm.group(5)), (hm.group(6) or '').lower()
        if ampm == 'pm' and hour < 12:
          hour += 12
        if ampm == 'am' and hour == 12:
          hour = 0
        if hour < 24:
          when = dt.datetime(yr, mo, da, hour, minute, tzinfo=tz)
      cur = {'day': day, 'when': when, 'job': hm.group(7).lower(), 'verbs': {v: [] for v in LOG_VERBS}}
      entries.append(cur)
      continue
    if line.startswith('#'):
      cur = None
      continue
    if cur is None:
      continue
    bm = re.match(r'^\s*[-*]\s+(' + '|'.join(re.escape(v) for v in sorted(LOG_VERBS, key=len, reverse=True)) + r')(?![\w-]):?\s*(.*)$', line, re.I)
    if not bm:
      continue
    verb, rest = bm.group(1).lower(), bm.group(2)
    ticks = re.findall(r'`([^`]+)`', rest)
    if ticks:
      target = ticks[-1]
    else:
      target = re.split(r'\s+->\s+|\s+\(', rest)[-1 if '->' in rest else 0].strip()
    cur['verbs'][verb].append(_log_path(target, vault) if target else '')
  return entries


def note_meta(path: str, vault: str) -> dict[str, Any]:
  if not path or not under(path, vault) or not path.lower().endswith('.md'):
    return {'tags': [], 'type': '', 'exists': False}
  text = read_text(path, 64 * 1024)
  fm, _ = frontmatter(text)
  return {'tags': fm_tags(fm), 'type': front_fields(fm).get('type', '').strip('\'"').lower(), 'exists': bool(text)}


def templates_folder(vault: str) -> str:
  try:
    with open(os.path.join(vault, '.obsidian', 'templates.json'), encoding='utf-8') as fh:
      folder = str(json.load(fh).get('folder') or '').strip('/\\')
      if folder:
        return folder
  except (OSError, ValueError, AttributeError):
    pass
  return 'Templates'


def count_notes(vault: str, inventory: list[str] | None = None) -> dict[str, Any]:
  """The vault standard's Counting rule, in Python so it works the same on every OS."""
  if not os.path.isdir(vault):
    return {'total': 0, 'by_folder': {}, 'raw': 0, 'untagged': None, 'conflicts': []}
  tpl = templates_folder(vault)
  prune = {_key(os.path.join(vault, 'raw')), _key(os.path.join(vault, 'wiki', '_system')), _key(os.path.join(vault, tpl))}
  notes: list[str] = []
  conflicts: list[str] = []
  for root, dirs, files in os.walk(vault):
    dirs[:] = [d for d in dirs if not d.startswith('.') and _key(os.path.join(root, d)) not in prune and not os.path.islink(os.path.join(root, d))]
    at_root = _key(root) == _key(vault)
    for f in files:
      if f.startswith('.') or not f.endswith('.md') or f.endswith('.tmp') or f.endswith('.excalidraw.md'):
        continue
      if at_root and f in ROOT_INSTRUCTION_FILES:
        continue
      full = os.path.join(root, f)
      if os.path.islink(full):
        continue
      notes.append(full)
      if CONFLICT_RX.search(f):
        conflicts.append(os.path.relpath(full, vault).replace('\\', '/'))
  if inventory is not None:
    inventory.extend(notes)
  by_folder: dict[str, int] = {}
  for n in notes:
    rel = os.path.relpath(n, vault).replace('\\', '/')
    top = rel.split('/', 1)[0] if '/' in rel else '/'
    by_folder[top] = by_folder.get(top, 0) + 1
  untagged = None
  if len(notes) <= TAG_SCAN_LIMIT:
    untagged = 0
    for n in notes:
      text = read_text(n, 256 * 1024)
      fm, _ = frontmatter(text)
      if 'kanban-plugin' in fm or 'excalidraw-plugin' in fm:
        continue
      if not has_tags(text):
        untagged += 1
  raw = 0
  raw_dir = os.path.join(vault, 'raw')
  if os.path.isdir(raw_dir) and not os.path.islink(raw_dir):
    for root, dirs, files in os.walk(raw_dir):
      raw += sum(1 for f in files if not f.startswith('.'))
  return {'total': len(notes), 'by_folder': by_folder, 'raw': raw, 'untagged': untagged, 'conflicts': conflicts}


def open_questions(vault: str) -> int:
  text = read_text(os.path.join(vault, 'wiki', 'open-questions.md'))
  _, body = frontmatter(text)
  return sum(1 for line in body.splitlines() if re.match(r'^\s*[-*]\s+\S', line) and not re.match(r'^\s*[-*]\s+\[x\]', line, re.I))


# ----------------------------------------------------------------- collect

def collect(settings: dict[str, Any], include_map: bool = False) -> dict[str, Any]:
  vault, tz, sources = settings['vault'], settings['tz'], settings['sources']
  now = dt.datetime.now(tz)
  reports = read_reports(vault, sources, tz)
  seen = read_seen(vault)
  log = read_log(vault, tz)
  inventory: list[str] | None = [] if include_map else None
  counts = count_notes(vault, inventory)
  last_text = read_text(os.path.join(vault, 'wiki', '_system', 'last-run.md'))
  last_fields = front_fields(frontmatter(last_text)[1]) if last_text else {}
  last_run = parse_finished(last_fields.get('finished', ''), tz) if last_fields else None
  prefs = front_fields(frontmatter(read_text(os.path.join(vault, 'wiki', '_system', 'preferences.md')))[1])
  mode = (prefs.get('private_files') or 'redact').strip()
  latest_report = None
  same = []
  if reports:
    # A night can have more than one report (a catch-up or manual run): show them together.
    same = [r for r in reports if r['night'] == reports[-1]['night']]
    latest_report = {'night': same[-1]['night'], 'finished': same[-1]['finished'], 'file': ', '.join(r['file'] for r in same),
                     'caught_up': max(r['caught_up'] for r in same), 'runs': len(same),
                     'copied': [i for r in same for i in r['copied']], 'private': [i for r in same for i in r['private']],
                     'skipped': [i for r in same for i in r['skipped']], 'errors': [i for r in same for i in r['errors']],
                     'counts': {k: sum(r['counts'][k] for r in same) for k in ('copied', 'private', 'skipped', 'unchanged', 'errors') + EXTRA_KEYS},
                     'wrapup': same[-1]['wrapup'], 'masked': [i for r in same for i in r['masked']], 'originals': '; '.join(r['originals'] for r in same if r['originals'])}
    latest_report['counts']['backlog'] = same[-1]['counts']['backlog']
    latest_report['counts']['chat_backlog'] = same[-1]['counts']['chat_backlog']
    latest_report['counts']['wrapup'] = same[-1]['counts']['wrapup']
  newest_finish = max([r['finished'] for r in reports if r['finished']] + ([last_run] if last_run else []), default=None)
  age_hours = (now - newest_finish).total_seconds() / 3600 if newest_finish else None
  stale = age_hours is None or age_hours > STALE_HOURS

  # Per-night intake, all reports on the same date summed.
  nights: dict[dt.date, dict[str, int]] = {}
  for r in reports:
    n = nights.setdefault(r['night'], {'copied': 0, 'private': 0, 'skipped': 0, 'errors': 0, 'filed': 0, 'redacted': 0})
    for k in ('copied', 'private', 'skipped', 'errors'):
      n[k] += r['counts'][k]
  redacted_by_day: dict[dt.date, int] = {}
  for row in seen['rows'].values():
    if row['status'] == 'redacted':
      try:
        d = dt.datetime.strptime(row['date'], '%m/%d/%y').date()
      except ValueError:
        continue
      redacted_by_day[d] = redacted_by_day.get(d, 0) + 1
  nightly_logs = [e for e in log if e['job'] == 'nightly']
  for e in nightly_logs:
    # A nightly review that runs after midnight still belongs to the night before.
    night = e['day'] - dt.timedelta(days=1) if (e['when'] and e['when'].hour < 6) else e['day']
    n = nights.setdefault(night, {'copied': 0, 'private': 0, 'skipped': 0, 'errors': 0, 'filed': 0, 'redacted': 0})
    n['filed'] += len(e['verbs']['wrote'])
  for d, c in redacted_by_day.items():
    if d in nights:
      nights[d]['redacted'] += c
  history = sorted(nights.items())[-HISTORY_NIGHTS:]

  # By source, over every report and for the latest night.
  by_source: dict[str, dict[str, int]] = {}
  for r in reports:
    for kind in ('copied', 'private', 'skipped'):
      for it in r[kind]:
        row = by_source.setdefault(it['source'], {'copied': 0, 'private': 0, 'skipped': 0, 'latest': 0})
        row[kind] += 1
        if latest_report and r['night'] == latest_report['night']:
          row['latest'] += 1

  # Work by project and AI tool, from the Items table of every report (a page's own `project:` wins).
  items = [i for r in reports for i in r['items']]
  for it in items:
    if it['path'].startswith('wiki/') and it['path'].endswith('.md'):
      relative = vault_file(vault, it['path'])
      fm, _ = frontmatter(read_text(os.path.join(vault, relative), 64 * 1024)) if relative else ('', '')
      proj = front_fields(fm).get('project', '').strip().strip('"\'')
      if proj:
        it['project'] = proj
  def tally(key: str, rows: list) -> dict:
    out: dict = {}
    for it in rows:
      out[it[key]] = out.get(it[key], 0) + 1
    return out
  latest_items = [i for i in items if latest_report and i['night'] == latest_report['night']]
  matrix: dict = {}
  for it in items:
    matrix.setdefault(it['tool'], {})
    matrix[it['tool']][it['project']] = matrix[it['tool']].get(it['project'], 0) + 1
  tool_nights: dict = {}
  for it in items:
    d = tool_nights.setdefault(it['night'], {})
    d[it['tool']] = d.get(it['tool'], 0) + 1
  work = {'items': items, 'by_project': tally('project', items), 'by_tool': tally('tool', items), 'latest_project': tally('project', latest_items),
          'latest_tool': tally('tool', latest_items), 'matrix': matrix, 'tool_nights': sorted(tool_nights.items())[-HISTORY_NIGHTS:]}
  health = {}
  for name in ('health.json', 'watchdog.json'):
    try:
      with open(os.path.join(settings['app_dir'], name), encoding='utf-8') as fh:
        health[name] = json.load(fh)
    except (OSError, ValueError):
      health[name] = {}
  wd = health['watchdog.json']

  # What got filed: newest nightly log entry.
  filed: dict[str, Any] = {'entry': None, 'notes': [], 'tags': {}, 'maps': [], 'verb_counts': {}}
  if nightly_logs:
    e = max(nightly_logs, key=lambda x: (x['day'], x['when'] or dt.datetime.min.replace(tzinfo=tz)))
    filed['entry'] = e
    filed['verb_counts'] = {v: len(p) for v, p in e['verbs'].items() if p}
    maps = set()
    for p in e['verbs']['wrote']:
      meta = note_meta(p, vault)
      rel = os.path.relpath(p, vault).replace('\\', '/') if p and under(p, vault) else p
      filed['notes'].append({'rel': rel, 'tags': meta['tags'], 'type': meta['type'], 'exists': meta['exists']})
      for t in meta['tags']:
        filed['tags'][t] = filed['tags'].get(t, 0) + 1
      if meta['type'] == 'moc' or '/maps/' in '/' + rel:
        maps.add(rel)
    for p in e['verbs']['related']:
      rel = os.path.relpath(p, vault).replace('\\', '/') if p and under(p, vault) else p
      if '/maps/' in '/' + rel or note_meta(p, vault)['type'] == 'moc':
        maps.add(rel)
    filed['maps'] = sorted(maps)

  # Items needing the owner's call.
  calls: list[str] = []
  if newest_finish is None:
    calls.append('The nightly intake has not written a report yet. Check that the scheduled job is installed and the computer was on.')
  elif stale:
    calls.append('The last intake finished %s, more than %d hours ago. The computer may have been off; the next run catches up.' % (fmt_when(newest_finish), STALE_HOURS))
  held = [r for r in seen['rows'].values() if r['status'] == 'held-back']
  if held:
    if mode == 'hold-back':
      calls.append('%d private-looking file(s) are held back and wait for your yes before filing.' % len(held))
    else:
      calls.append('%d private-looking file(s) are waiting for the nightly review to redact and file.' % len(held))
  heavy = [r for r in seen['rows'].values() if r['status'] == 'redacted' and 'heavily-redacted' in r['detail']]
  if heavy:
    calls.append('%d file(s) were mostly secrets and were filed as short redacted stubs. Check they are what you expect.' % len(heavy))
  if latest_report and latest_report['counts']['errors']:
    calls.append('The latest intake had %d error(s). See Latest night below.' % latest_report['counts']['errors'])
  if latest_report and latest_report['counts']['backlog']:
    calls.append('%d older file(s) are still waiting (backlog). They are picked up on later runs.' % latest_report['counts']['backlog'])
  if counts['conflicts']:
    calls.append('%d possible sync conflict cop(ies) in the vault. Nothing was deleted; decide which to keep.' % len(counts['conflicts']))
  if latest_report and latest_report['wrapup']:
    calls.append('%d chat(s) to wrap up: they have run for days or grown very large. Save a handoff and start a new chat.' % len(latest_report['wrapup']))
  if wd.get('status') and wd['status'] != 'on-track':
    calls.append('Health check %s: %s. Details in %s.' % (fmt_when(dt.datetime.fromisoformat(wd['checked'])) if wd.get('checked') else '', wd['status'], os.path.join(settings['app_dir'], 'health.md')))
  if latest_report and latest_report['counts'].get('chat_backlog'):
    calls.append('%d older chat(s) are still waiting (chat backlog). They come in on later runs.' % latest_report['counts']['chat_backlog'])
  if filed['entry'] and filed['entry']['verbs']['skipped-open']:
    calls.append('%d note(s) were open while the last review ran and will be tidied next time.' % len(filed['entry']['verbs']['skipped-open']))

  data = {'version': VERSION, 'generated': now, 'vault': vault, 'vault_name': os.path.basename(vault.rstrip('/\\')) or vault,
          'tz_label': settings['timezone_name'] or (now.tzname() or 'local'), 'last_run': newest_finish, 'last_kind': last_fields.get('kind', ''),
          'age_hours': age_hours, 'stale': stale, 'mode': mode, 'reports': len(reports), 'latest': latest_report,
          'history': history, 'by_source': by_source, 'counts': counts, 'seen_status': seen['status'],
          'filed': filed, 'calls': calls, 'open_questions': open_questions(vault),
          'redacted_latest': redacted_by_day.get(latest_report['night'], 0) if latest_report else 0, 'work': work, 'health': health}
  if inventory is not None:
    data['vault_map'] = collect_vault_map(vault, inventory, same, filed)
  return data


def intake_events(reports: list[dict[str, Any]]) -> list[dict[str, str]]:
  events = []
  for report in reports:
    paths = set()
    receipts = [{'path': copy['dest'], 'tool': copy['source'], 'project': ''} for copy in report['copied']]
    receipts.extend(dict(chat, project='') for chat in report['chats'])
    table_paths: dict[str, set[str]] = {}
    for receipt in receipts:
      path = receipt['path']
      table_paths.setdefault(path.replace('|', '/').replace('\n', ' '), set()).add(path)
    for item in report['items']:
      status = item['status'].lower()
      if status in ('copied', 'updated', 'new page') or status.startswith('new page ('):
        # The table replaces pipes in file names. Prefer the unmodified receipt when it disambiguates the name.
        matches = table_paths.get(item['path'], {item['path']})
        if len(matches) == 1:
          path = next(iter(matches))
          events.append(dict(item, path=path))
          paths.add(path)
    for receipt in receipts:
      if receipt['path'] not in paths:
        events.append(receipt)
        paths.add(receipt['path'])
  return events


def collect_vault_map(vault: str, inventory: list[str], reports: list[dict[str, Any]], filed: dict[str, Any]) -> dict[str, Any]:
  """Map source-copy receipts to the notes that actually cite them."""
  from functools import lru_cache

  resolve_file = lru_cache(maxsize=None)(lambda value: vault_file(vault, value))
  receipts = intake_events(reports)
  recorded = [(event, resolve_file(event['path'])) for event in receipts]
  projects = {rel: event['project'] for event, rel in recorded if rel and event['project'] not in ('', 'Unassigned', 'Multiple projects')}
  copies = {rel for _, rel in recorded if rel.startswith('raw/')}
  names: dict[str, list[str]] = {}
  for path in inventory:
    rel = os.path.relpath(path, vault).replace(os.sep, '/')
    names.setdefault(os.path.splitext(os.path.basename(rel))[0].casefold(), []).append(rel)

  nodes: dict[str, dict[str, str]] = {}
  edges: dict[tuple[str, str], None] = {}
  filed_from: dict[str, list[str]] = {}

  def add_node(rel: str, project: str = '') -> None:
    if rel not in nodes:
      name = os.path.basename(rel)
      folder = rel.split('/', 2)
      group = (folder[1] if len(folder) > 2 and folder[0] == 'wiki' else folder[0]) if len(folder) > 1 else 'Vault notes'
      nodes[rel] = {'path': rel, 'name': name, 'group': projects.get(rel) or group}
    if project:
      nodes[rel]['group'] = project

  def link_target(raw: str, origin: str, *, markdown: bool = False) -> str:
    value = (raw if markdown else raw.split('|', 1)[0]).split('#', 1)[0].strip()
    if markdown:
      value = urllib.parse.unquote(re.sub(r'\\([() ])', r'\1', value))
    if not value or ':' in value or value.startswith('//'):
      return ''
    directory = os.path.dirname(origin)
    relative = value.lstrip('/')
    if '/' not in value and not markdown:
      stem = os.path.splitext(value)[0] if value.lower().endswith('.md') else value
      matches = names.get(stem.casefold(), [])
      if matches:
        return resolve_file(matches[0]) if len(matches) == 1 else ''
    if value.startswith('/'):
      candidates = (relative,)
    elif markdown or value.startswith(('./', '../')):
      candidates = (os.path.join(directory, value),)
    else:
      candidates = (relative, os.path.join(directory, value))
    for candidate in candidates:
      match = resolve_file(candidate)
      if not match and not value.lower().endswith('.md'):
        match = resolve_file(candidate + '.md')
      if match and (match in copies or match.lower().endswith('.md') and not match.startswith('raw/')):
        return match
    return ''

  filed_notes = [resolve_file(note['rel']) for note in filed['notes']]
  roots = dict.fromkeys(filed_notes + [resolve_file(rel) for rel in filed['maps']] + [rel for _, rel in recorded])
  for rel in roots:
    if not rel or rel.startswith('raw/') or not rel.lower().endswith('.md'):
      continue
    fields, body = frontmatter(read_text(os.path.join(vault, rel), 256 * 1024))
    meta = front_fields(fields)
    project = meta.get('project', '').strip().strip('"\'')
    add_node(rel, project if project not in ('Unassigned', 'Multiple projects') else '')
    source = meta.get('source', '').strip().strip('`"\'')
    wiki_source = WIKI_LINK_RX.search(source)
    markdown_source = MARKDOWN_LINK_RX.search(source)
    if markdown_source:
      source = link_target(markdown_source[1] or markdown_source[2], rel, markdown=True)
    elif wiki_source:
      source = link_target(wiki_source[1], rel)
    else:
      source = resolve_file(source)
    if source in copies:
      filed_from.setdefault(source, []).append(rel)

    body = NON_LINK_TEXT_RX.sub('', body)
    references = [(match[1], False) for match in WIKI_LINK_RX.finditer(body)]
    references.extend((match[1] or match[2], True) for match in MARKDOWN_LINK_RX.finditer(body))
    for reference, markdown in references:
      linked = link_target(reference, rel, markdown=markdown)
      if linked and linked != rel:
        add_node(linked)
        edges[tuple(sorted((rel, linked)))] = None

  arrivals = []
  for event, rel in recorded:
    if rel:
      targets = filed_from.get(rel, [rel])
      for target in targets:
        add_node(target)
      arrivals.append((targets, tool_label(event['tool'])))
  ids = {path: index for index, path in enumerate(nodes)}
  return {'nodes': list(nodes.values()), 'edges': [[ids[a], ids[b]] for a, b in edges],
          'events': [[[ids[target] for target in targets], tool] for targets, tool in arrivals],
          'unmapped': len(recorded) - len(arrivals)}


# ----------------------------------------------------------------- render

CSS = """
:root{color-scheme:dark;--bg:#0d1015;--card:#131820;--ink:#f0f2ef;--muted:#acb5c1;--line:#303843;--copied:#77d7df;--private:#c994ef;--skipped:#8c9aa9;--errors:#f38493;--filed:#a6da96;--warn:#f4c586;--warnbg:#25201a}
*{box-sizing:border-box}body{margin:0;font:15px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Ubuntu,sans-serif;background:var(--bg);color:var(--ink)}
main{max-width:1664px;margin:0 auto;padding:20px 28px 40px}h1{font-size:clamp(27px,4vw,39px);margin:0;letter-spacing:-.04em}h2{font-size:19px;margin:0 0 10px}
.sub{color:var(--muted);font-size:13px;margin:0 0 12px}.grid{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(260px,1fr))}
.kpis{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));margin:18px 0}
.kpi,.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}.card{margin-top:14px}
.kpi b{display:block;font-size:26px}.kpi span{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.04em}
.pill{display:inline-block;padding:3px 10px;border-radius:99px;font-size:13px;background:var(--card);border:1px solid var(--line)}
.pill.ok{color:var(--filed)}.pill.stale{color:var(--warn);background:var(--warnbg)}
.calls{background:var(--warnbg);border-color:var(--warn)}.calls li{margin:4px 0}
ul.plain{list-style:none;padding:0;margin:0}ul.plain li{padding:5px 0;border-top:1px solid var(--line);overflow-wrap:anywhere}ul.plain li:first-child{border-top:0}
.tag{display:inline-block;font-size:12px;padding:1px 7px;border-radius:99px;border:1px solid var(--line);margin:1px 3px 1px 0;color:var(--muted)}
table{width:100%;border-collapse:collapse;font-size:14px}td,th{padding:6px 4px;border-top:1px solid var(--line);text-align:left}th{color:var(--muted);font-weight:600;border-top:0}
td.n{text-align:right;font-variant-numeric:tabular-nums;width:70px}.bar{height:10px;border-radius:5px;background:var(--copied);min-width:2px}
.legend span{display:inline-flex;align-items:center;margin-right:14px;font-size:13px;color:var(--muted)}.legend i{width:11px;height:11px;border-radius:3px;margin-right:5px;display:inline-block}
svg text{fill:var(--muted);font-size:11px}a{color:var(--copied)}.muted{color:var(--muted)}footer{margin-top:22px;color:var(--muted);font-size:12px}
.dash-header{display:flex;align-items:center;gap:22px;flex-wrap:wrap;padding-bottom:15px;border-bottom:1px solid var(--line)}
.dash-header .sub{margin:0;margin-left:auto;text-align:right}.dash-header .pill{border:0;background:none;padding-left:0}
.dash-header .pill::before{content:"";display:inline-block;width:8px;height:8px;border-radius:50%;background:currentColor;margin-right:8px;vertical-align:2px}
.vault-overview,.dash-history{display:grid;grid-template-columns:minmax(0,1fr) minmax(270px,24%);gap:0;border-bottom:1px solid var(--line)}
.map-panel,.intake-rail,.recent-panel,.trend-panel{min-width:0}.map-panel,.trend-panel{padding:18px 22px 15px 0}
.intake-rail,.recent-panel{border-left:1px solid var(--line);padding:19px 0 15px 22px}
.map-title,.map-selection,.map-actions{display:flex;align-items:center;flex-wrap:wrap;gap:9px}.map-title{justify-content:space-between;margin-bottom:13px}
.map-title h2,.map-title p{margin:0}.map-title p{margin-top:3px}.map-actions button,[data-map-items] button{font:inherit}
.map-actions button{color:var(--ink);background:var(--card);border:1px solid var(--line);border-radius:6px;padding:6px 11px;cursor:pointer}
#map-play:not(:disabled){border-color:#4c777d;color:#def8f9;background:#16262c}button:disabled{opacity:.58;cursor:default}
.map-actions button:focus-visible,.map-selection select:focus-visible,a:focus-visible,[data-map-items] button:focus-visible{outline:2px solid var(--copied);outline-offset:3px}
.map-stage{position:relative;height:clamp(370px,37vw,550px);border-block:1px solid var(--line);background:#10151c}
.map-stage canvas{display:block;width:100%;height:100%}.map-stage p{position:absolute;inset:0;display:grid;place-content:center;text-align:center;margin:0 18px}
.map-selection{margin-top:12px}.map-selection select{color:var(--ink);background:var(--card);border:1px solid var(--line);border-radius:6px;padding:5px;min-width:0;max-width:min(100%,28rem);font:inherit}
.intake-rail h2,.recent-panel h2,.trend-panel h2{font-size:22px;letter-spacing:-.02em}
.intake-rail dl{margin:3px 0 17px}.intake-rail dl div{display:flex;flex-direction:row-reverse;justify-content:flex-end;gap:10px;align-items:baseline;padding:8px 0}
.intake-rail dd{margin:0;font-weight:670;font-variant-numeric:tabular-nums;font-size:26px;min-width:2.8rem}.intake-rail dt{color:var(--muted)}
.rail-calls{border-top:1px solid var(--line);padding-top:14px}.rail-calls li{margin-bottom:6px}
.rail-calls ul{padding-left:1.1em}.replay-status{font-size:13px;color:var(--muted)}
.recent-panel li{display:flex;align-items:baseline;justify-content:space-between;gap:12px;padding:9px 0}.recent-panel small{display:block;max-width:38%;overflow-wrap:anywhere;text-align:right;color:var(--muted)}
[data-map-items] button{border:0;background:none;color:var(--ink);padding:0;text-align:left;cursor:pointer;overflow-wrap:anywhere}
.dash-detail{margin-top:16px}.dash-detail summary{cursor:pointer;padding:9px 0;color:var(--copied)}
[hidden]{display:none!important}
@media(max-width:875px){.vault-overview,.dash-history{grid-template-columns:minmax(0,1fr)}.map-panel,.trend-panel{padding-right:0}
.intake-rail,.recent-panel{border-left:0;border-top:1px solid var(--line);padding-left:0}.dash-header .sub{margin-left:0;text-align:left}}
@media(max-width:570px){main{padding:14px 14px 26px}.map-stage{height:360px}.dash-header{gap:8px 15px}.grid{grid-template-columns:minmax(0,1fr)}.grid>div{grid-column:auto!important}.map-title{gap:12px}}
"""

VAULT_MAP_SCRIPT = r"""
(() => {
  'use strict';
  const get = id => document.getElementById(id);
  const canvas = get('vault-canvas');
  if (!canvas) return;
  const {nodes, edges, events, vault} = JSON.parse(get('vault-map-data').textContent);
  const surface = canvas.getContext('2d');
  if (!surface) return;
  const background = document.createElement('canvas');
  const base = background.getContext('2d');
  const play = get('map-play');
  const reset = get('map-reset');
  const picker = get('map-picker');
  const open = get('map-open');
  const recent = get('map-recent');
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const palette = ['#74e3e8', '#d2a5fd', '#a6e58f', '#f1c77f', '#a2bffb', '#f69dbc'];
  const sourceColors = new Map([['Codex', palette[0]], ['ChatGPT', palette[1]], ['Claude', palette[3]], ['Grok', palette[2]]]);
  const sourceOrder = [...sourceColors.keys()];
  const groups = new Map();
  const arrivals = new Map();
  const links = new Map();
  const touchedNotes = new Set();
  const touchedLinks = new Set();
  const neighbors = nodes.map(() => []);
  const recentIds = [];
  const order = events.map(([targets, source]) => ({targets, source}));
  const span = Math.min(5600, Math.max(0, (order.length - 1) * 260));
  const travel = 720;
  const interval = span / Math.max(1, order.length - 1);
  const end = span + travel + 570;
  let points = [], ports = new Map(), width = 0, height = 0, pixelRatio = 1;
  let elapsed = 0, began = 0, nextArrival = 0, running = false, frameId = 0;
  let selected = -1, listUpdated = -Infinity;

  const totals = new Map();
  order.forEach(({source}) => totals.set(source, (totals.get(source) || 0) + 1));
  function sourceRank(name) {
    const index = sourceOrder.indexOf(name);
    return index < 0 ? sourceOrder.length : index;
  }
  const ranked = [...totals].sort((a, b) => b[1] - a[1] || sourceRank(a[0]) - sourceRank(b[0]) || a[0].localeCompare(b[0]));
  const busySources = ranked.slice(0, 7);
  const laterSources = ranked.slice(7);
  if (laterSources.length) busySources.push(['Other sources', laterSources.reduce((count, source) => count + source[1], 0)]);

  nodes.forEach((node, index) => {
    if (!groups.has(node.group)) groups.set(node.group, []);
    groups.get(node.group).push(index);
    const option = document.createElement('option');
    option.value = String(index);
    option.textContent = node.path;
    picker.add(option);
  });
  edges.forEach(([a, b], index) => {
    neighbors[a].push({to:b, index});
    neighbors[b].push({to:a, index});
  });
  const clusters = [...groups].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));

  function dot(ctx, x, y, radius, color) {
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.fill();
  }

  function line(ctx, a, b) {
    ctx.beginPath();
    ctx.moveTo(a.x, a.y);
    ctx.lineTo(b.x, b.y);
    ctx.stroke();
  }

  function layout() {
    const box = canvas.getBoundingClientRect();
    width = box.width; height = box.height;
    if (!width || !height) return;
    pixelRatio = Math.min(devicePixelRatio || 1, 2);
    background.width = canvas.width = Math.round(width * pixelRatio);
    background.height = canvas.height = Math.round(height * pixelRatio);
    base.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
    surface.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
    const rail = busySources.length ? Math.min(150, width * .29) : 10;
    const workWidth = width - rail - 12;
    base.fillStyle = '#10151c';
    base.fillRect(0, 0, width, height);
    base.strokeStyle = '#252e39';
    base.lineWidth = .5;
    for (let x = 14; x < width; x += 43) line(base, {x, y:0}, {x, y:height});
    for (let y = 21; y < height; y += 43) line(base, {x:0, y}, {x:width, y});

    const anchors = [[.31,.29],[.71,.38],[.40,.70],[.79,.72],[.58,.18],[.20,.58],[.54,.56],[.83,.20]];
    const labels = [];
    points = [];
    clusters.forEach(([name, indexes], index) => {
      const angle = index * 2.399963;
      const anchor = clusters.length === 1 ? [.5,.49] :
        anchors[index] || [.5 + Math.cos(angle)*.26,.49 + Math.sin(angle)*.32];
      const share = Math.sqrt(indexes.length / Math.max(nodes.length, 1));
      const rx = clusters.length === 1 ? .36 : .108 + .18 * share;
      const ry = clusters.length === 1 ? .36 : .12 + .17 * share;
      const x = rail + anchor[0] * workWidth, y = anchor[1] * height;
      const color = palette[index % palette.length];
      indexes.forEach((id, i) => {
        const phi = (i + 1) * 2.399963 + angle;
        const spread = Math.sqrt(i / indexes.length);
        points[id] = {
          x: Math.max(rail + 6, Math.min(width - 13, x + Math.cos(phi) * spread * rx * workWidth)),
          y: Math.max(14, Math.min(height - 14, y + Math.sin(phi) * spread * ry * height)),
          color,
          radius: i === 0 ? 4.3 : Math.min(3.7, 1.7 + Math.sqrt(neighbors[id].length) * .42),
        };
      });
      if (index < 6 && name) labels.push({name, x, y, color});
    });
    base.globalAlpha = Math.min(.34, 198 / Math.max(1, edges.length)) * (width < 520 ? .58 : 1);
    for (const [a, b] of edges) {
      base.strokeStyle = points[a].color;
      base.lineWidth = .7;
      line(base, points[a], points[b]);
    }
    base.globalAlpha = 1;
    for (const p of points) {
      const radius = p.radius * (width < 520 ? .68 : 1);
      dot(base, p.x, p.y, radius + 3, p.color + '18');
      dot(base, p.x, p.y, radius, p.color + 'dc');
    }
    base.font = '600 13px system-ui, sans-serif';
    for (const label of labels) {
      base.lineWidth = 3;
      base.strokeStyle = '#10151c';
      base.strokeText(label.name, label.x + 9, label.y - 8, Math.min(138, width - label.x - 10));
      base.fillStyle = '#eff2ee';
      base.fillText(label.name, label.x + 9, label.y - 8, Math.min(138, width - label.x - 10));
    }
    ports = new Map();
    busySources.forEach(([source, total], index) => {
      const y = (index + 1) * height / (busySources.length + 1);
      const x = rail - 10;
      const color = sourceColors.get(source) || palette[index % palette.length];
      ports.set(source, {x, y, color});
      dot(base, x, y, 7, color + '28');
      dot(base, x, y, 3.5, color);
      base.font = (width < 520 ? '600 11px' : '600 13px') + ' system-ui, sans-serif';
      base.fillStyle = '#eff2ee';
      base.fillText(source, 12, y - 3, Math.max(44, x - 24));
      base.font = '11px ui-monospace, monospace';
      base.fillStyle = '#bac5d1';
      base.fillText(String(total), 12, y + 13);
    });
    draw();
  }

  function trace(a, b, progress) {
    const lead = (b.x - a.x) * .57;
    const point = t => {
      const left = 1 - t;
      return {
        x: left ** 3 * a.x + 3 * left ** 2 * t * (a.x + lead) +
           3 * left * t ** 2 * (b.x - lead * .48) + t ** 3 * b.x,
        y: a.y + (b.y - a.y) * (t * t * (3 - 2 * t)),
      };
    };
    const head = point(progress);
    surface.strokeStyle = a.color + 'aa';
    surface.lineWidth = 1.35;
    line(surface, point(Math.max(0, progress - .065)), head);
    dot(surface, head.x, head.y, 6, a.color + '30');
    dot(surface, head.x, head.y, 2.25, '#f8fbff');
  }

  function draw() {
    if (!width || !height) return;
    surface.drawImage(background, 0, 0, width, height);
    if (selected >= 0 && points[selected]) {
      const point = points[selected];
      surface.lineWidth = 1.4;
      surface.strokeStyle = '#eff6ff';
      surface.beginPath(); surface.arc(point.x, point.y, point.radius + 8, 0, Math.PI * 2); surface.stroke();
    }
    if (motion.matches) return;
    const launched = interval ? Math.min(order.length, Math.floor(elapsed / interval) + 1) : order.length;
    // Bound simultaneous strokes while counting every arrival and recorded link.
    const stride = Math.max(1, Math.ceil((launched - nextArrival) / 70));
    if (elapsed > 0) {
      for (let index = nextArrival; index < launched; index += stride) {
        const event = order[index];
        const port = ports.get(event.source) || ports.get('Other sources');
        const progress = (elapsed - index * interval) / travel;
        if (port && progress >= 0 && progress < 1) {
          for (const target of event.targets.slice(0, 5)) trace(port, points[target], progress);
        }
      }
    }
    for (const [index, at] of arrivals) {
      const age = (elapsed - at) / 510;
      if (age > 1) { arrivals.delete(index); continue; }
      const p = points[index];
      surface.globalAlpha = (1 - age) * .75;
      surface.lineWidth = 1.25;
      surface.strokeStyle = p.color;
      surface.beginPath(); surface.arc(p.x, p.y, p.radius + 3 + age * 14, 0, Math.PI * 2); surface.stroke();
      dot(surface, p.x, p.y, p.radius + 2, '#f3fbff');
    }
    for (const [index, {at, from, to}] of links) {
      const progress = (elapsed - at) / 410;
      if (progress > 1) { links.delete(index); continue; }
      const a = points[from], b = points[to];
      surface.globalAlpha = (1 - progress) * .78;
      surface.strokeStyle = a.color;
      surface.lineWidth = 1.3;
      const head = {x:a.x + (b.x - a.x) * progress, y:a.y + (b.y - a.y) * progress};
      line(surface, a, head);
      dot(surface, head.x, head.y, 2, '#eff8ff');
    }
    surface.globalAlpha = 1;
  }

  function select(index) {
    selected = index;
    picker.value = index < 0 ? '' : String(index);
    const node = nodes[index];
    open.hidden = !node;
    if (node) open.href = 'obsidian://open?vault=' + encodeURIComponent(vault) + '&file=' + encodeURIComponent(node.path);
    draw();
  }

  function showRecent() {
    const rows = recentIds.map(({id, source}) => {
      const item = document.createElement('li');
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = nodes[id].name;
      button.title = nodes[id].path;
      button.addEventListener('click', () => select(id));
      const label = document.createElement('small');
      label.textContent = source;
      item.append(button, label);
      return item;
    });
    recent.replaceChildren(...rows);
    get('map-recent-empty').hidden = rows.length > 0;
  }

  function updateNumbers() {
    get('map-replayed').textContent = nextArrival;
    get('map-count').textContent = touchedNotes.size;
    get('map-links').textContent = touchedLinks.size;
  }

  function advance() {
    const before = nextArrival;
    while (nextArrival < order.length && nextArrival * interval + travel <= elapsed) {
      const event = order[nextArrival++];
      const at = (nextArrival - 1) * interval + travel;
      for (const id of event.targets) {
        touchedNotes.add(id);
        arrivals.set(id, at);
        for (const {to, index} of neighbors[id]) {
          if (!touchedLinks.has(index)) links.set(index, {at, from:id, to});
          touchedLinks.add(index);
        }
        recentIds.unshift({id, source:event.source});
        if (recentIds.length > 4) recentIds.pop();
      }
    }
    if (nextArrival !== before) updateNumbers();
    if (elapsed - listUpdated >= 200 || elapsed >= end) {
      showRecent();
      listUpdated = elapsed;
    }
  }

  function tick(time) {
    if (!running) return;
    elapsed = Math.min(end, time - began);
    advance();
    draw();
    if (elapsed >= end) {
      running = false;
      play.textContent = 'Replay intake';
      get('map-replay-status').textContent = 'Replay complete';
    } else {
      frameId = requestAnimationFrame(tick);
    }
  }

  function clearReplay() {
    cancelAnimationFrame(frameId);
    running = false; elapsed = 0; nextArrival = 0; listUpdated = -Infinity;
    touchedNotes.clear(); touchedLinks.clear(); arrivals.clear(); links.clear();
    recentIds.length = 0;
    updateNumbers();
    showRecent();
    draw();
  }
  play.addEventListener('click', () => {
    if (running) {
      running = false;
      cancelAnimationFrame(frameId);
      play.textContent = 'Resume replay';
      get('map-replay-status').textContent = 'Replay paused';
      return;
    }
    if (!elapsed || elapsed >= end) clearReplay();
    reset.hidden = false;
    get('map-overview').hidden = true;
    get('map-tallies').hidden = false;
    if (motion.matches) {
      elapsed = end;
      advance(); draw();
      play.textContent = 'Replay intake';
      get('map-replay-status').textContent = 'Replay complete';
      return;
    }
    began = performance.now() - elapsed;
    running = true;
    get('map-replay-status').textContent = 'Replaying recorded intake';
    play.textContent = 'Pause replay';
    frameId = requestAnimationFrame(tick);
  });
  reset.addEventListener('click', () => {
    clearReplay();
    reset.hidden = true;
    get('map-overview').hidden = false;
    get('map-tallies').hidden = true;
    play.textContent = 'Replay intake';
    get('map-replay-status').textContent = 'Ready to replay';
    play.focus();
  });
  picker.addEventListener('change', () => select(picker.value === '' ? -1 : Number(picker.value)));
  canvas.addEventListener('click', event => {
    const box = canvas.getBoundingClientRect();
    const x = event.clientX - box.left, y = event.clientY - box.top;
    let closest = -1, distance = 13;
    points.forEach((point, index) => {
      const gap = Math.hypot(point.x - x, point.y - y);
      if (gap < distance) { closest = index; distance = gap; }
    });
    if (closest >= 0) select(closest);
  });
  play.disabled = !order.length;
  picker.disabled = !nodes.length;
  new ResizeObserver(layout).observe(canvas);
  layout();
})();
"""

_MAP_SCRIPT_HASH = base64.b64encode(hashlib.sha256(VAULT_MAP_SCRIPT.encode('utf-8')).digest()).decode('ascii')
CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; script-src 'sha256-%s'" % _MAP_SCRIPT_HASH

SERIES = (('copied', 'Copied', 'var(--copied)'), ('private', 'Private', 'var(--private)'), ('skipped', 'Skipped', 'var(--skipped)'), ('errors', 'Errors', 'var(--errors)'))


def e(value: Any) -> str:
  return html.escape(str(value), quote=True)


def obsidian_link(vault_name: str, rel: str, label: str) -> str:
  url = 'obsidian://open?vault=%s&file=%s' % (urllib.parse.quote(vault_name, safe=''), urllib.parse.quote(rel, safe=''))
  return '<a href="%s">%s</a>' % (e(url), e(label))


def history_svg(history: list[tuple[dt.date, dict[str, int]]]) -> str:
  if not history:
    return '<p class="muted">No nights recorded yet. The chart fills in after the first nightly run.</p>'
  w, h, left, bottom, top = 1080, 240, 40, 34, 14
  n = len(history)
  slot = (w - left - 10) / max(n, 1)
  bw = max(4.0, min(28.0, slot * 0.62))
  peak = max(max(sum(v[k] for k, _, _ in SERIES), v['filed']) for _, v in history) or 1
  scale = (h - bottom - top) / peak
  parts = ['<svg viewBox="0 0 %d %d" width="100%%" role="img" aria-label="Items per night">' % (w, h)]
  for i in range(5):
    val = round(peak * i / 4)
    y = h - bottom - val * scale
    parts.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="var(--line)"/><text x="%d" y="%.1f" text-anchor="end">%d</text>' % (left, w - 6, y, y, left - 6, y + 4, val))
  points = []
  for i, (day, v) in enumerate(history):
    x = left + i * slot + (slot - bw) / 2
    y = h - bottom
    for key, label, color in SERIES:
      if v[key]:
        bh = v[key] * scale
        y -= bh
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="2" fill="%s"><title>%s: %s %d</title></rect>' % (x, y, bw, bh, color, fmt_day(day), label, v[key]))
    points.append((x + bw / 2, h - bottom - v['filed'] * scale, day, v['filed']))
    if n <= 16 or i % max(1, n // 12) == 0 or i == n - 1:
      parts.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (x + bw / 2, h - bottom + 16, day.strftime('%m/%d')))
  if any(p[3] for p in points):
    parts.append('<polyline fill="none" stroke="var(--filed)" stroke-width="2.5" points="%s"/>' % ' '.join('%.1f,%.1f' % (p[0], p[1]) for p in points))
    for px, py, day, val in points:
      parts.append('<circle cx="%.1f" cy="%.1f" r="3.5" fill="var(--filed)"><title>%s: notes filed %d</title></circle>' % (px, py, fmt_day(day), val))
  parts.append('</svg>')
  legend = ''.join('<span><i style="background:%s"></i>%s</span>' % (c, l) for _, l, c in SERIES) + '<span><i style="background:var(--filed)"></i>Notes filed (line)</span>'
  return '<div class="legend">%s</div>%s' % (legend, ''.join(parts))


def bars_table(rows: list[tuple[str, int, str]], head: tuple[str, str, str]) -> str:
  if not rows:
    return '<p class="muted">Nothing yet.</p>'
  peak = max(r[1] for r in rows) or 1
  out = ['<table><tr><th>%s</th><th class="n">%s</th><th>%s</th></tr>' % head]
  for label, val, extra in rows:
    out.append('<tr><td>%s</td><td class="n">%d</td><td><div class="bar" style="width:%.0f%%"></div>%s</td></tr>' % (e(label), val, 100 * val / peak, extra))
  out.append('</table>')
  return ''.join(out)


def item_list(items: list[str], empty: str, limit: int = 40) -> str:
  if not items:
    return '<p class="muted">%s</p>' % e(empty)
  more = len(items) - limit
  body = ''.join('<li>%s</li>' % i for i in items[:limit])
  if more > 0:
    body += '<li class="muted">and %d more</li>' % more
  return '<ul class="plain">%s</ul>' % body


def base_name(path: str) -> str:
  return re.split(r'[\\/]', path.rstrip('/\\'))[-1] or path


PALETTE = ('#3d6ee8', '#1f9d74', '#c2410c', '#8a4fd8', '#b7791f', '#0e7490', '#be185d', '#4d7c0f', '#64748b', '#9333ea')


def color_for(name: str, names: list) -> str:
  return PALETTE[names.index(name) % len(PALETTE)] if name in names else '#9aa3b5'


def tool_nights_svg(rows: list, tools: list) -> str:
  if not rows:
    return '<p class="muted">No items recorded yet.</p>'
  w, h, left, bottom, top = 1080, 220, 40, 34, 12
  slot = (w - left - 10) / max(len(rows), 1)
  bw = max(4.0, min(28.0, slot * 0.62))
  peak = max(sum(v.values()) for _, v in rows) or 1
  scale = (h - bottom - top) / peak
  parts = ['<svg viewBox="0 0 %d %d" width="100%%" role="img" aria-label="Items per night by AI tool">' % (w, h)]
  for i in range(5):
    val = round(peak * i / 4)
    y = h - bottom - val * scale
    parts.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="var(--line)"/><text x="%d" y="%.1f" text-anchor="end">%d</text>' % (left, w - 6, y, y, left - 6, y + 4, val))
  for i, (day, v) in enumerate(rows):
    x = left + i * slot + (slot - bw) / 2
    y = h - bottom
    for tool in tools:
      if v.get(tool):
        bh = v[tool] * scale
        y -= bh
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="2" fill="%s"><title>%s: %s %d</title></rect>' % (x, y, bw, bh, color_for(tool, tools), fmt_day(day), e(tool), v[tool]))
    if len(rows) <= 16 or i % max(1, len(rows) // 12) == 0 or i == len(rows) - 1:
      parts.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (x + bw / 2, h - bottom + 16, day.strftime('%m/%d')))
  parts.append('</svg>')
  legend = ''.join('<span><i style="background:%s"></i>%s</span>' % (color_for(t, tools), e(t)) for t in tools)
  return '<div class="legend">%s</div>%s' % (legend, ''.join(parts))


def calendar_svg(items: list, today: dt.date) -> str:
  per: dict = {}
  for it in items:
    per[it['night']] = per.get(it['night'], 0) + 1
  start = today - dt.timedelta(days=today.weekday() + 7 * 11)
  peak = max(per.values(), default=0) or 1
  cell = 16
  parts = ['<svg viewBox="0 0 %d %d" width="%d" role="img" aria-label="Items per day, last 12 weeks">' % (12 * (cell + 3) + 40, 7 * (cell + 3) + 4, 12 * (cell + 3) + 40)]
  for i, lab in enumerate(('Mon', '', 'Wed', '', 'Fri', '', 'Sun')):
    if lab:
      parts.append('<text x="0" y="%d">%s</text>' % (i * (cell + 3) + 12, lab))
  for wk in range(12):
    for dy in range(7):
      d = start + dt.timedelta(days=wk * 7 + dy)
      if d > today:
        continue
      n = per.get(d, 0)
      op = 0.12 if not n else 0.3 + 0.7 * n / peak
      parts.append('<rect x="%d" y="%d" width="%d" height="%d" rx="3" fill="var(--copied)" fill-opacity="%.2f"><title>%s: %d item(s)</title></rect>' % (34 + wk * (cell + 3), dy * (cell + 3), cell, cell, op, fmt_day(d), n))
  parts.append('</svg>')
  return ''.join(parts)


def work_sections(data: dict[str, Any]) -> str:
  wk = data['work']
  projects = [k for k, _ in sorted(wk['by_project'].items(), key=lambda kv: -kv[1])]
  tools = [k for k, _ in sorted(wk['by_tool'].items(), key=lambda kv: -kv[1])]
  proj_html = bars_table([(k, v, '<span class="muted">last night %d</span>' % wk['latest_project'].get(k, 0)) for k, v in sorted(wk['by_project'].items(), key=lambda kv: -kv[1])], ('Project', 'Items', ''))
  tool_html = bars_table([(k, v, '<span class="muted">last night %d</span>' % wk['latest_tool'].get(k, 0)) for k, v in sorted(wk['by_tool'].items(), key=lambda kv: -kv[1])], ('AI tool or source', 'Items', ''))
  if wk['matrix']:
    head = ''.join('<th class="n">%s</th>' % e(p) for p in projects)
    body = ''.join('<tr><td>%s</td>%s</tr>' % (e(tl), ''.join('<td class="n">%s</td>' % (wk['matrix'].get(tl, {}).get(p, '') or '') for p in projects)) for tl in tools)
    matrix_html = '<div style="overflow-x:auto"><table><tr><th>Tool</th>%s</tr>%s</table></div>' % (head, body)
  else:
    matrix_html = '<p class="muted">Nothing yet.</p>'
  lat = data['latest'] or {}
  wrap = item_list([e(x.replace('`', '')) for x in lat.get('wrapup', [])], 'No chats to wrap up.')
  masked = item_list(['%s <span class="muted">%s</span>' % (e(base_name(m['path'])), e(m['patterns'])) for m in lat.get('masked', [])], 'No secrets masked in copies that night.')
  hj, wd = data['health'].get('health.json', {}), data['health'].get('watchdog.json', {})
  hc = hj.get('counts') or {}
  health_rows = [('Last run', '%s, %s' % (hj.get('status', 'no run recorded'), hj.get('finished') or hj.get('started') or '')),
                 ('Watchdog', '%s (checked %s, run due %s)' % (wd.get('status', 'not run yet'), wd.get('checked', ''), wd.get('due', ''))),
                 ('Counts', ', '.join('%s %s' % (k, v) for k, v in sorted(hc.items())) or 'unknown'),
                 ('Script version', hj.get('version', 'unknown'))]
  if wd.get('timezone_note'):
    health_rows.append(('Time zone', wd['timezone_note']))
  health_html = '<table>%s</table>' % ''.join('<tr><th>%s</th><td>%s</td></tr>' % (e(a), e(b)) for a, b in health_rows)
  return """<div class="grid"><section class="card"><h2>Work by project</h2><p class="sub">Every item the intake brought in, by project. Set from the project rules in the nightly config, or the note's own <code>project:</code>.</p>%s</section>
<section class="card"><h2>Work by AI tool</h2><p class="sub">Which AI tool or folder each item came from.</p>%s</section></div>
<section class="card"><h2>From tools to projects</h2><p class="sub">Items per AI tool and project, every report so far.</p>%s</section>
<section class="card"><h2>Night by night, by AI tool</h2><p class="sub">Items per night, stacked by tool. Hover for exact numbers.</p>%s</section>
<div class="grid"><section class="card"><h2>Calendar of arrivals</h2><p class="sub">Items per day, last 12 weeks. Darker means more.</p>%s</section>
<section class="card"><h2>Run health</h2><p class="sub">From the job's own health files on this computer.</p>%s</section></div>
<div class="grid"><section class="card"><h2>Chats to wrap up</h2><p class="sub">Open for days and used in the last day, or very large. Save a handoff and start a new chat.</p>%s</section>
<section class="card"><h2>Secrets masked</h2><p class="sub">Pattern names only, never values. %s</p>%s</section></div>
""" % (proj_html, tool_html, matrix_html, tool_nights_svg(wk['tool_nights'], tools), calendar_svg(wk['items'], data['generated'].date()), health_html, wrap, e(lat.get('originals') or ''), masked)


def items_csv(data: dict[str, Any]) -> str:
  import csv
  import io
  buf = io.StringIO()
  w = csv.writer(buf)
  w.writerow(['night', 'item', 'source', 'tool', 'project', 'status', 'vault_path'])
  for it in data['work']['items']:
    w.writerow([it['night'].strftime('%m/%d/%Y'), it['item'], it['source'], it['tool'], it['project'], it['status'], it['path']])
  return buf.getvalue()


def render_vault_map(data: dict[str, Any]) -> str:
  graph = data.get('vault_map', {'nodes': [], 'edges': [], 'events': [], 'unmapped': 0})
  payload = json.dumps(dict(graph, vault=data['vault_name']), ensure_ascii=True, separators=(',', ':')).replace('<', '\\u003c')
  night = fmt_day(data['latest']['night']) if data['latest'] else ''
  detail = 'Recorded intake on %s' % night if night else 'Waiting for the first intake'
  if graph['unmapped']:
    detail += ' · %d file(s) without a current vault destination' % graph['unmapped']
  empty = ' hidden' if graph['nodes'] else ''
  return '''<section class="map-panel" aria-labelledby="map-heading">
<div class="map-title"><div><h2 id="map-heading">Vault map</h2><p class="sub">%s</p></div>
<div class="map-actions"><button id="map-play" type="button" disabled>Replay intake</button><button id="map-reset" type="button" hidden>Reset</button></div></div>
<div class="map-stage"><canvas id="vault-canvas" role="img" aria-label="Recorded intake files and their vault links"></canvas>
<p class="muted"%s>Files and notes appear here after SecondBrain records an intake or files a note.</p></div>
<div class="map-selection"><label for="map-picker">Vault file</label>
<select id="map-picker" disabled><option value="">Select a file</option></select><a id="map-open" hidden>Open in Obsidian</a></div>
<script id="vault-map-data" type="application/json">%s</script>
</section>''' % (e(detail), empty, payload)


def render(data: dict[str, Any], live: bool = False) -> str:
  lat = data['latest']
  c = lat['counts'] if lat else {'copied': 0, 'private': 0, 'skipped': 0, 'errors': 0, 'backlog': 0}
  if data['last_run']:
    status = '<span class="pill %s">Last intake %s (%s)%s</span>' % ('stale' if data['stale'] else 'ok', e(fmt_when(data['last_run'])), e(data['tz_label']),
                                                              ', more than %d hours ago' % STALE_HOURS if data['stale'] else '')
  else:
    status = '<span class="pill stale">No intake run recorded yet</span>'
  untagged = data['counts']['untagged']
  kpis = [
    (c['copied'], 'Copied last night'), (c['private'], 'Private (%s)' % data['mode']), (data['redacted_latest'], 'Redacted that night'),
    (c['skipped'], 'Skipped'), (c['errors'], 'Errors'), (c['backlog'], 'Backlog'),
    (c.get('masked', 0), 'Secrets masked in copies'), (c.get('chats', 0), 'Chats summarized'), (c.get('originals_masked', 0), 'Chat originals masked'), (c.get('wrapup', 0), 'Chats to wrap up'),
    (data['counts']['total'], 'Notes in vault'), (data['counts']['raw'], 'Files in raw/'),
  ]
  if untagged is not None:
    kpis.append((untagged, 'Notes without tags'))
  kpis.append((data['open_questions'], 'Open questions'))
  kpi_html = ''.join('<div class="kpi"><b>%s</b><span>%s</span></div>' % (e(v), e(l)) for v, l in kpis)

  calls = data['calls']
  calls_html = ('<section class="card calls"><h2>Needs your call</h2><ul>%s</ul></section>' % ''.join('<li>%s</li>' % e(x) for x in calls)) if calls else \
               '<section class="card"><h2>Needs your call</h2><p class="muted">Nothing right now.</p></section>'

  vn = data['vault_name']
  if lat:
    caught = '<p><b>Caught up on %d missed nights.</b></p>' % lat['caught_up'] if lat['caught_up'] else ''
    copied_items = [obsidian_link(vn, it['dest'], base_name(it['dest'] or it['path'])) + ' <span class="muted">from %s</span>' % e(it['source']) for it in lat['copied']]
    private_items = ['%s <span class="muted">from %s</span>' % (e(base_name(it['path'])), e(it['source'])) for it in lat['private']]
    skipped_items = ['%s <span class="muted">%s</span>' % (e(base_name(it['path'])), e(it['reason'])) for it in lat['skipped']]
    error_items = [e(x) for x in lat['errors']]
    latest_html = '''<section class="card"><h2>Latest night: %s</h2><p class="sub">%d run(s), from wiki/_system/nightly/ %s. Last finished %s.</p>%s
<div class="grid"><div><h2>Copied into raw/</h2>%s</div><div><h2>Private, not copied</h2>%s</div><div><h2>Skipped</h2>%s</div><div><h2>Errors</h2>%s</div></div></section>''' % (
      e(fmt_day(lat['night'])), lat['runs'], e(lat['file']), e(fmt_when(lat['finished'])) if lat['finished'] else 'at an unknown time', caught,
      item_list(copied_items, 'None.'), item_list(private_items, 'None.'), item_list(skipped_items, 'None.'), item_list(error_items, 'None.'))
  else:
    latest_html = '<section class="card"><h2>Latest night</h2><p class="muted">No intake report yet in wiki/_system/nightly/. It appears after the first nightly run.</p></section>'

  f = data['filed']
  if f['entry']:
    ent = f['entry']
    when = fmt_when(ent['when']) if ent['when'] else fmt_day(ent['day'])
    vc = ', '.join('%s %d' % (k, v) for k, v in f['verb_counts'].items()) or 'no changes listed'
    notes = []
    for n in f['notes']:
      tags = ''.join('<span class="tag">#%s</span>' % e(t) for t in n['tags'])
      label = obsidian_link(vn, n['rel'], n['rel']) if n['exists'] else e(n['rel']) + ' <span class="muted">(no longer there)</span>'
      notes.append('%s %s %s' % (label, '<span class="muted">%s</span>' % e(n['type']) if n['type'] else '', tags))
    top_tags = sorted(f['tags'].items(), key=lambda kv: (-kv[1], kv[0]))[:20]
    tag_html = ''.join('<span class="tag">#%s %d</span>' % (e(t), k) for t, k in top_tags) or '<span class="muted">No tags on the notes written.</span>'
    maps = item_list([obsidian_link(vn, m, m) for m in f['maps']], 'No maps touched.')
    filed_html = '''<section class="card"><h2>What got filed</h2><p class="sub">Nightly review entry in wiki/log.md, %s: %s.</p>
<div class="grid"><div style="grid-column:span 2"><h2>Notes written</h2>%s</div><div><h2>Tags used</h2><p>%s</p><h2>Maps updated</h2>%s</div></div></section>''' % (
      e(when), e(vc), item_list(notes, 'No notes written.'), tag_html, maps)
  else:
    filed_html = '<section class="card"><h2>What got filed</h2><p class="muted">No nightly entry in wiki/log.md yet. The nightly review adds one each time it files something.</p></section>'

  src_rows = sorted(data['by_source'].items(), key=lambda kv: -(kv[1]['copied'] + kv[1]['private'] + kv[1]['skipped']))
  src_html = bars_table([(name, v['copied'] + v['private'] + v['skipped'], '<span class="muted">copied %d, private %d, skipped %d, last night %d</span>' % (v['copied'], v['private'], v['skipped'], v['latest'])) for name, v in src_rows],
                        ('Source', 'Items', 'Breakdown'))
  folder_rows = sorted(data['counts']['by_folder'].items(), key=lambda kv: (-kv[1], kv[0]))
  folder_html = bars_table([(name, val, '') for name, val in folder_rows[:25]], ('Top folder', 'Notes', ''))
  seen_html = ', '.join('%s %d' % (k, v) for k, v in sorted(data['seen_status'].items())) or 'no files handled yet'
  refresh = '<meta http-equiv="refresh" content="300">' if live else ''
  replay_total = len(data.get('vault_map', {}).get('events', ()))
  replay_status = 'Ready to replay' if replay_total else 'No recorded file arrivals to replay'
  attention = item_list([e(x) for x in calls], 'Nothing right now.', limit=3)
  recent = ''.join('<li>%s</li>' % obsidian_link(vn, n['rel'], base_name(n['rel'])) for n in f['notes'][:4] if n['exists'])
  return '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">%s
<meta http-equiv="Content-Security-Policy" content="%s">
<title>SecondBrain dashboard</title><style>%s</style></head><body><main>
<header class="dash-header"><h1>SecondBrain</h1>%s<p class="sub">%s</p></header>
<div class="vault-overview">%s
<aside class="intake-rail">
<section id="map-overview"><h2>Latest intake</h2><dl>
<div><dt>Files copied</dt><dd>%d</dd></div><div><dt>Chats summarized</dt><dd>%d</dd></div></dl></section>
<section id="map-tallies" hidden><h2>Intake replay</h2><dl>
<div><dt>Files replayed</dt><dd><span id="map-replayed">0</span> / %d</dd></div>
<div><dt>Vault locations reached</dt><dd id="map-count">0</dd></div>
<div><dt>Recorded links lit</dt><dd id="map-links">0</dd></div></dl></section>
<p id="map-replay-status" class="replay-status" role="status">%s</p>
<section class="rail-calls"><h2>Needs your call</h2>%s</section>
</aside></div>
<div class="dash-history">
<section class="trend-panel"><h2>Night by night</h2><p class="sub">Last %d recorded nights</p>%s</section>
<section class="recent-panel"><h2>What got filed</h2><ul class="plain" id="map-recent" data-map-items>%s</ul>
<p class="muted" id="map-recent-empty"%s>File arrivals appear here during the replay.</p></section>
</div>
<details class="dash-detail"><summary>Intake and vault details</summary>
<div class="kpis">%s</div>%s%s%s%s
<div class="grid"><section class="card"><h2>By source</h2><p class="sub">Every intake report so far.</p>%s</section>
<section class="card"><h2>Notes by top folder</h2><p class="sub">Counted with the vault standard's rule (leaves out raw/, wiki/_system/, templates, hidden folders). Total %d.</p>%s</section></div>
</details>
<footer>Outside files handled (seen.md): %s. %d intake report(s). Private files: %s mode. SecondBrain %s. All data stays on this computer.</footer>
</main><script>%s</script></body></html>
''' % (refresh, e(CSP), CSS, status, e(vn), render_vault_map(data), c['copied'], c.get('chats', 0), replay_total,
       e(replay_status), attention, HISTORY_NIGHTS, history_svg(data['history']), recent, ' hidden' if recent else '',
       kpi_html, calls_html, latest_html, filed_html, work_sections(data),
       src_html, data['counts']['total'], folder_html, e(seen_html), data['reports'], e(data['mode']), e(VERSION), VAULT_MAP_SCRIPT)


# ----------------------------------------------------------------- modes

def build(settings: dict[str, Any]) -> str:
  vault = settings['vault']
  if not os.path.isdir(vault):
    raise SystemExit('VAULT ERROR: vault folder not found: %s' % vault)
  out = os.path.join(vault, 'wiki', '_system', 'dashboard.html')
  atomic_write_text(out, render(collect(settings, include_map=True), live=False), vault)
  return out


def serve(settings: dict[str, Any], port: int) -> None:
  from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
  allowed_hosts = {'127.0.0.1:%d' % port, 'localhost:%d' % port}

  class Handler(BaseHTTPRequestHandler):
    server_version = 'SecondBrainDashboard/' + VERSION

    def log_message(self, fmt: str, *args: Any) -> None:
      return

    def _send(self, code: int, body: str, ctype: str) -> None:
      raw = body.encode('utf-8')
      self.send_response(code)
      self.send_header('Content-Type', ctype)
      self.send_header('Content-Length', str(len(raw)))
      self.send_header('Cache-Control', 'no-store')
      self.send_header('X-Content-Type-Options', 'nosniff')
      self.send_header('X-Frame-Options', 'DENY')
      self.send_header('Referrer-Policy', 'no-referrer')
      self.send_header('Content-Security-Policy', CSP)
      self.end_headers()
      if self.command != 'HEAD':
        self.wfile.write(raw)

    def do_GET(self) -> None:
      if self.client_address[0] != '127.0.0.1' or (self.headers.get('Host') or '') not in allowed_hosts:
        self._send(403, 'Local access only.', 'text/plain; charset=utf-8')
        return
      path = urllib.parse.urlparse(self.path).path
      if path == '/items.csv':
        self._send(200, items_csv(collect(settings)), 'text/csv; charset=utf-8')
      elif path == '/health':
        self._send(200, json.dumps({'app': APP_ID, 'version': VERSION}), 'application/json')
      elif path in ('/', '/index.html'):
        try:
          self._send(200, render(collect(settings, include_map=True), live=True), 'text/html; charset=utf-8')
        except Exception as ex:  # keep serving; show the problem instead of crashing
          self._send(500, 'Dashboard could not be built: %s' % ex, 'text/plain; charset=utf-8')
      else:
        self._send(404, 'Not found.', 'text/plain; charset=utf-8')

    do_HEAD = do_GET

  httpd = ThreadingHTTPServer(('127.0.0.1', port), Handler)
  httpd.daemon_threads = True
  print('Serving http://127.0.0.1:%d/ (this computer only). Press Control-C to stop.' % port, flush=True)
  try:
    httpd.serve_forever()
  except KeyboardInterrupt:
    pass
  finally:
    httpd.server_close()


def probe(port: int) -> str:
  import http.client
  try:
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=0.8)
    conn.request('GET', '/health', headers={'Host': '127.0.0.1:%d' % port})
    resp = conn.getresponse()
    body = resp.read(4096)
    conn.close()
    return 'ready' if resp.status == 200 and json.loads(body or b'{}').get('app') == APP_ID else 'other'
  except (OSError, ValueError):
    return 'absent'


def launch(settings: dict[str, Any], argv_settings: list[str], port: int) -> int:
  import webbrowser
  url = 'http://127.0.0.1:%d/' % port
  state = probe(port)
  if state == 'other':
    print('Port %d is used by another program. Pick another with --port.' % port, file=sys.stderr)
    return 1
  if state == 'absent':
    cmd = [sys.executable, os.path.abspath(__file__), '--serve', '--port', str(port)] + argv_settings
    kwargs: dict[str, Any] = {'stdin': subprocess.DEVNULL, 'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL, 'close_fds': True}
    if os.name == 'nt':
      kwargs['creationflags'] = 0x00000008 | 0x00000200 | 0x08000000  # detached, new group, no window
    else:
      kwargs['start_new_session'] = True
    subprocess.Popen(cmd, **kwargs)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and probe(port) != 'ready':
      time.sleep(0.2)
    if probe(port) != 'ready':
      print('The dashboard service did not start. Run with --serve in a terminal to see why.', file=sys.stderr)
      return 1
  webbrowser.open(url)
  print(url)
  return 0


def check(settings: dict[str, Any]) -> dict[str, Any]:
  d = collect(settings)
  lat = d['latest']
  return {'mode': 'check only, nothing written', 'version': VERSION, 'vault': d['vault'], 'reports': d['reports'],
          'last_run': fmt_when(d['last_run']) if d['last_run'] else None, 'stale': d['stale'],
          'latest_night': fmt_day(lat['night']) if lat else None, 'latest_counts': lat['counts'] if lat else None,
          'notes': d['counts']['total'], 'raw_files': d['counts']['raw'], 'untagged': d['counts']['untagged'],
          'by_folder': d['counts']['by_folder'], 'by_source': d['by_source'], 'filed_latest': d['filed']['verb_counts'],
          'needs_call': d['calls'], 'nights': [[fmt_day(k), v] for k, v in d['history']],
          'by_project': d['work']['by_project'], 'by_tool': d['work']['by_tool'], 'tools_to_projects': d['work']['matrix'],
          'health_status': d['health'].get('watchdog.json', {}).get('status'), 'last_run_status': d['health'].get('health.json', {}).get('status')}


def main(argv: list[str] | None = None) -> int:
  ap = argparse.ArgumentParser(description='SecondBrain nightly vault dashboard (local only)')
  mode = ap.add_mutually_exclusive_group()
  mode.add_argument('--build', action='store_true', help='write wiki/_system/dashboard.html inside the vault')
  mode.add_argument('--serve', action='store_true', help='serve the live dashboard on 127.0.0.1')
  mode.add_argument('--launch', action='store_true', help='open the live dashboard, starting --serve if needed')
  mode.add_argument('--check', action='store_true', help='print the numbers as JSON and write nothing')
  mode.add_argument('--version', action='store_true')
  ap.add_argument('--config', help='nightly script config (default: secondbrain_nightly.json next to this file)')
  ap.add_argument('--vault', help='vault folder (overrides the config)')
  ap.add_argument('--port', type=int, default=DEFAULT_PORT, help='local port for --serve and --launch (default %d)' % DEFAULT_PORT)
  ap.add_argument('--open', action='store_true', help='with --build, open the written page in the browser')
  args = ap.parse_args(argv)
  if args.version:
    print(VERSION)
    return 0
  if not 1024 <= args.port <= 65535:
    print('Use a port from 1024 to 65535.', file=sys.stderr)
    return 2
  settings = load_settings(args.config, args.vault)
  passthru: list[str] = []
  if args.config:
    passthru += ['--config', os.path.abspath(args.config)]
  if args.vault:
    passthru += ['--vault', settings['vault']]
  try:
    if args.serve:
      serve(settings, args.port)
      return 0
    if args.launch:
      return launch(settings, passthru, args.port)
    if args.check:
      print(json.dumps(check(settings), indent=2, default=str))
      return 0
    out = build(settings)
    print('WROTE %s' % out)
    if args.open:
      import webbrowser
      import pathlib
      webbrowser.open(pathlib.Path(out).as_uri())
    return 0
  except WriteDenied as ex:
    print('WRITE DENIED: %s' % ex, file=sys.stderr)
    return 1


if __name__ == '__main__':
  sys.exit(main())
