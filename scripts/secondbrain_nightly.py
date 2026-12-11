#!/usr/bin/env python3
from __future__ import annotations
import argparse
import datetime as dt
import errno
import hashlib
import html
import io
import json
import math
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import unicodedata
import zipfile
import zlib
from urllib.parse import unquote
from typing import Any
VERSION = '0.1.0'
GENERATOR = 'secondbrain-nightly'
SEEN_COLUMNS = 'path | size_bytes | mtime | status | date | detail'
DEFAULT_TOOL = 'Other AI'
AI_PATH_HINTS = (
  ('Codex', re.compile(r'(?:^|/)\.?codex(?:/|$)', re.I)),
  ('Claude', re.compile(r'(?:^|/)(?:\.claude|claude-code|claude)(?:/|$)|\.claude\.[A-Za-z0-9]+$', re.I)),
  ('Cursor', re.compile(r'(?:^|/)\.?cursor(?:/|$)', re.I)),
  ('Grok', re.compile(r'(?:^|/)\.?grok(?:-cli|-bot-chats[^/]*)?(?:/|$)|-grok-workspace(?:/|$)', re.I)),
  ('ChatGPT', re.compile(r'(?:^|/)(?:chatgpt|\.chatgpt-projects)(?:[ _-][^/]*)?(?:/|$)', re.I)),
)
DEFAULT_MAX_FILES = 50
DEFAULT_MAX_DEPTH = 1
DEFAULT_MAX_BYTES = 64 * 1024 * 1024
DOC_EXT = {'md', 'markdown', 'txt', 'pdf', 'docx', 'doc', 'rtf', 'html', 'htm', 'csv', 'json', 'xlsx', 'pptx', 'pages', 'key', 'png', 'jpg', 'jpeg', 'gif', 'webp', 'tif', 'tiff', 'svg', 'numbers', 'odt', 'ods', 'odp'}
SKIP_EXT = {'dmg', 'exe', 'msi', 'pkg', 'app', 'deb', 'rpm', 'iso', 'img', 'zip', 'tar', 'gz', 'tgz', '7z', 'rar', 'bz2', 'xz', 'mp3', 'mp4', 'mov', 'wav', 'aac', 'flac', 'mkv', 'avi', 'wmv', 'm4a', 'ogg'}
PRIVATE_EXT = {'pem', 'p12', 'pfx', 'key', 'kdbx', 'ovpn', 'ppk', 'gpg', 'asc', 'keychain', 'keystore', 'jks'}
PRUNE_DIRS = {'node_modules', '.git', '__pycache__', '.venv', 'venv', 'site-packages', 'dist', 'build', '.next', '.obsidian', '.trash', '.DS_Store'}
SYSTEM_NAMES = {'.ds_store', 'thumbs.db', 'desktop.ini', '.localized'}
PRIVATE_NAME_RX = ['password', 'passwd', 'secrets?', 'credential', '(?<![a-z])(ssn|itin)(?![a-z])', 'social.?security', 'passport', "driver'?s?.?licen", '(?<![a-z])w-?2(?![a-z0-9])', '(?<![a-z])w-?9(?![a-z0-9])', '(?<![a-z])1099(?![a-z0-9])', '(?<![a-z])1040', 'tax.?return', '(?<![a-z])tax(?![a-z])', 'bank.?statement', 'statement', 'chase', 'wells.?fargo', 'bank.of.america', '(?<![a-z])w-?2\\b', 'paystub', 'pay.?stub', 'private.?key', 'id_rsa', 'id_ed25519', 'id_ecdsa', 'id_dsa', 'api.?key', 'auth.?token', '(?<![a-z])nda(?![a-z])', 'attorney.?client', 'medical', 'hipaa', '(?<![a-z])phi(?![a-z])', '(?<![a-z])mrn(?![a-z])', 'health.?record', 'insurance.?card', 'birth.?certificate']
SKIP_NAME_RX = ['receipt', 'shipping[-_ ]?label', 'order[-_ ]?confirm', '(?<![a-z])memes?(?![a-z])']

class ConfigError(Exception):
  pass

class WriteDenied(Exception):
  pass

# ----------------------------------------------------------------- secret patterns
# Values are never printed or logged; reports name the pattern only.
SECRET_PATTERNS = [
  ('openai_or_anthropic_key', re.compile(r'(?<![A-Za-z0-9_\-])sk-(?:proj-|svcacct-|admin-|ant-(?:api|admin)\d\d-)?[A-Za-z0-9_]{20,}[A-Za-z0-9_\-]*')),
  ('xai_key', re.compile(r'xai-[A-Za-z0-9]{24,}')),
  ('github_token', re.compile(r'(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})')),
  ('aws_access_key', re.compile(r'(?<![A-Z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Z0-9])')),
  ('aws_secret_key', re.compile(r'(?i)aws.{0,20}secret.{0,20}?[:=]\s*["\']?([A-Za-z0-9/+=]{40})(?![A-Za-z0-9/+=])')),
  ('google_api_key', re.compile(r'AIza[0-9A-Za-z_\-]{35}')),
  ('google_oauth_client_secret', re.compile(r'GOCSPX-[A-Za-z0-9_\-]{20,}')),
  ('google_oauth_token', re.compile(r'ya29\.[0-9A-Za-z_\-]{20,}')),
  ('slack_token', re.compile(r'xox[baprse]-[A-Za-z0-9-]{10,}')),
  ('slack_webhook', re.compile(r'hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[A-Za-z0-9]{12,}')),
  ('stripe_key', re.compile(r'(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{20,}')),
  ('stripe_webhook_secret', re.compile(r'whsec_[A-Za-z0-9]{24,}')),
  ('npm_token', re.compile(r'npm_[A-Za-z0-9]{36}')),
  ('huggingface_token', re.compile(r'(?<![A-Za-z0-9_\-])hf_[A-Za-z0-9]{30,}(?![A-Za-z0-9_\-])')),
  ('netlify_token', re.compile(r'nfp_[A-Za-z0-9]{30,}')),
  ('sendgrid_key', re.compile(r'SG\.[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{20,}')),
  ('twilio_key', re.compile(r'(?<![A-Za-z0-9])SK[0-9a-f]{32}(?![A-Za-z0-9])')),
  ('telegram_bot_token', re.compile(r'(?<!\d)\d{8,10}:AA[A-Za-z0-9_\-]{33}')),
  ('discord_webhook', re.compile(r'discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_\-]{30,}')),
  ('private_key_block', re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----')),
  ('jwt', re.compile(r'eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}')),
  ('url_credentials', re.compile(r'://[^\s/:@"\'<>]{1,64}:([^\s/@"\'<>]{6,})@[A-Za-z0-9.\-]+')),
  ('password_assignment', re.compile(r'(?i)(?<![A-Za-z])(?:password|passwd|pwd|passphrase)["\']?\s*(?:=>|:=|[:=])\s*["\']?([^\s"\'<>{}()\[\],;`]{8,})')),
  ('password_phrase', re.compile(r'(?i)(?<![A-Za-z])(?:password|passcode|passwd|pwd|pw)\s+(?:is|was)\s*:?\s*["\'`*]{0,2}([^\s"\'`*<>{}()\[\],;|\\]{4,64})')),
  ('generic_secret_assignment', re.compile(r'(?i)(?:api[_\-]?key|apikey|secret|token|access[_\-]?key|auth[_\-]?key|private[_\-]?key|signing[_\-]?key|session[_\-]?key)[A-Za-z0-9_\-]{0,20}["\']?\s*(?:=>|:=|[:=])\s*["\']?([A-Za-z0-9_\-./+=]{16,})')),
  ('bearer_token', re.compile(r'(?i)\bbearer\s+[A-Za-z0-9._\-~+/]{24,}=*')),
  ('basic_auth_header', re.compile(r'(?i)authorization["\']?\s*[:=]\s*["\']?basic\s+[A-Za-z0-9+/]{16,}=*')),
  ('apps_script_exec_url', re.compile(r'script\.google\.com/macros/s/[A-Za-z0-9_-]{20,}/exec')),
]
PLACEHOLDER = re.compile(r'(?i)^(string|undefined|null|none|true|false|required|optional|process\.env.*|os\.environ.*|import\.meta\.env.*|env\..*|\$\{?[A-Za-z_]+\}?|<[^>]*>|x+|\*+|\.+|your[_\-].*|.*[_\-]here|password\d*|changeme|example.*|redacted.*|hidden|secret|\[redacted[^\]]*\]|placeholder.*|dummy.*|test[_\-]?(key|token|secret).*|fake.*|sample.*|xxx.*|todo|tbd|n/?a)$')
REDACT_FMT = '[REDACTED-KEY:%s]'
PRIVATE_KEY_BLOCK = re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----(?:[\s\S]{0,20000}?-----END [A-Z ]*PRIVATE KEY-----|(?:(?:\\[rn]|\r?\n)+(?:[A-Za-z0-9+/=]{1,200}|[A-Za-z\-]{1,40}: [^\n\\]{0,200}))*)')
ZW = dict.fromkeys(map(ord, '\u200b\u200c\u200d\u2060\ufeff\u00ad'), None)
_NEEDS_UNESCAPE = re.compile(r'\\(?:u[0-9a-fA-F]{4}|\\|/)')
_NEEDS_HTML = re.compile(r'&(?:#\d+|#x[0-9a-fA-F]+|[A-Za-z]{2,8});')
_NEEDS_PCT = re.compile(r'%[0-9A-Fa-f]{2}')

def _entropy(s: str) -> float:
  if not s:
    return 0.0
  n = len(s)
  return -sum(c / n * math.log2(c / n) for c in (s.count(ch) for ch in set(s)))

def _classes(s: str) -> int:
  return sum(bool(re.search(rx, s)) for rx in (r'[a-z]', r'[A-Z]', r'\d'))

def _valid_hit(name: str, m: re.Match) -> bool:
  tok = m.group(0)
  if name == 'openai_or_anthropic_key':
    body = re.sub(r'^sk-(?:proj-|svcacct-|admin-|ant-(?:api|admin)\d\d-)?', '', tok)
    return bool(re.search(r'\d', body) and re.search(r'[A-Z]', body) and re.search(r'[a-z]', body))
  if name == 'password_assignment':
    val = m.group(1)
    return not PLACEHOLDER.match(val) and bool(re.search(r'[\d!@#$%^&*+=?~]', val)) and not val.startswith(('$', 'process.', 'os.'))
  if name == 'password_phrase':
    val = m.group(1).rstrip('.,:;!?')
    if len(val) < 4 or PLACEHOLDER.match(val) or val.lower() in ('e.g', 'i.e', 'etc') or val.startswith(('$', 'process.', 'os.', 'env.')):
      return False
    if re.fullmatch(r'[A-Za-z][a-z]*', val):
      return False
    return bool(re.search(r'[\d._@!#$%^&*+=?~\-]', val) or (re.search(r'[a-z]', val) and re.search(r'[A-Z]', val)))
  if name == 'generic_secret_assignment':
    val = m.group(1).rstrip('.,')
    if PLACEHOLDER.match(val) or val.count('/') > 1 or val.count('.') > 2 or '://' in val:
      return False
    if re.fullmatch(r'[A-Za-z]+(?:[_\-.][A-Za-z]+)*', val) or not re.search(r'\d', val):
      return False
    return len(val) >= 16 and _classes(val) >= 2 and _entropy(val) >= 3.0
  if name == 'url_credentials':
    val = m.group(1)
    return not PLACEHOLDER.match(val) and not val.startswith('$') and val.lower() not in ('password', 'pass', 'passwd')
  if name == 'aws_secret_key':
    return _classes(m.group(1)) >= 2
  return True

# Cheap required substrings so a 50-80 MB line does not run every regex. Needles are necessary prefixes or
# keywords of a real match (OR within a pattern). Case-insensitive patterns use lowercase needles.
_SECRET_NEEDLES = {
  'openai_or_anthropic_key': (False, ('sk-',)),
  'xai_key': (False, ('xai-',)),
  'github_token': (False, ('ghp_', 'gho_', 'ghu_', 'ghs_', 'ghr_', 'github_pat_')),
  'aws_access_key': (False, ('AKIA', 'ASIA')),
  'aws_secret_key': (True, ('aws',)),
  'google_api_key': (False, ('AIza',)),
  'google_oauth_client_secret': (False, ('GOCSPX-',)),
  'google_oauth_token': (False, ('ya29.',)),
  'slack_token': (False, ('xox',)),
  'slack_webhook': (False, ('hooks.slack.com/services/',)),
  'stripe_key': (False, ('sk_live_', 'sk_test_', 'rk_live_', 'rk_test_')),
  'stripe_webhook_secret': (False, ('whsec_',)),
  'npm_token': (False, ('npm_',)),
  'huggingface_token': (False, ('hf_',)),
  'netlify_token': (False, ('nfp_',)),
  'sendgrid_key': (False, ('SG.',)),
  'twilio_key': (False, ('SK',)),
  'telegram_bot_token': (False, (':AA',)),
  'discord_webhook': (False, ('discord.com/api/webhooks/', 'discordapp.com/api/webhooks/')),
  'private_key_block': (False, ('PRIVATE KEY-----',)),
  'jwt': (False, ('eyJ',)),
  'url_credentials': (False, ('://',)),
  'password_assignment': (True, ('password', 'passwd', 'pwd', 'passphrase')),
  'password_phrase': (True, ('password', 'passcode', 'passwd', 'pwd', 'pw')),
  'generic_secret_assignment': (True, (
    'api_key', 'api-key', 'apikey', 'secret', 'token',
    'access_key', 'access-key', 'auth_key', 'auth-key',
    'private_key', 'private-key', 'signing_key', 'signing-key',
    'session_key', 'session-key')),
  'bearer_token': (True, ('bearer',)),
  'basic_auth_header': (True, ('authorization',)),
  'apps_script_exec_url': (False, ('script.google.com/macros/s/',)),
}
_CHUNK = 1 << 20          # 1 MiB windows for regex on huge strings
_OVERLAP = 64 << 10       # 64 KiB overlap (private-key block is capped at 20_000 chars)
HUGE_LINE_BYTES = 256 * 1024

def _needles_in(text, name, get_lower=None):
  spec = _SECRET_NEEDLES.get(name)
  if not spec:
    return True
  ignore_case, needles = spec
  if ignore_case:
    hay = get_lower() if get_lower is not None else text.lower()
    return any(n in hay for n in needles)
  return any(n in text for n in needles)

def _iter_pattern_matches(rx, text):
  """finditer over text, using overlapping chunks when the string is huge so a regex cannot go quadratic
  on a 50-80 MB JSONL payload."""
  n = len(text)
  if n <= _CHUNK + _OVERLAP:
    for m in rx.finditer(text):
      yield m, m.start(), m.end()
    return
  pos, seen = 0, set()
  while pos < n:
    end = min(n, pos + _CHUNK)
    window = text[pos:end]
    for m in rx.finditer(window):
      a, b = pos + m.start(), pos + m.end()
      if (a, b) in seen:
        continue
      seen.add((a, b))
      yield m, a, b
    if end == n:
      break
    pos = end - _OVERLAP

def secret_hits(text: str, skip: set | None = None) -> set:
  out = set()
  lower = None
  def get_lower():
    nonlocal lower
    if lower is None:
      lower = text.lower()
    return lower
  for name, rx in SECRET_PATTERNS:
    if skip is not None and name in skip:
      continue
    if not _needles_in(text, name, get_lower):
      continue
    for m, _a, _b in _iter_pattern_matches(rx, text):
      if _valid_hit(name, m):
        out.add(name)
        break
  return out

def _json_unescape(s: str) -> str:
  s = s.replace('\\\\', '\\')
  s = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), s)
  return s.replace('\\/', '/').replace('\\n', '\n').replace('\\t', '\t').replace('\\"', '"').replace("\\'", "'")

def scan_variants(text: str) -> list:
  out = [text]
  n = text if text.isascii() else unicodedata.normalize('NFKC', text).translate(ZW)
  if n != text:
    out.append(n)
  u = n
  for _ in range(2):
    if not _NEEDS_UNESCAPE.search(u):
      break
    u2 = _json_unescape(u)
    if u2 == u:
      break
    out.append(u2)
    u = u2
  if _NEEDS_HTML.search(n):
    h = html.unescape(n)
    if h != n:
      out.append(h)
  if _NEEDS_PCT.search(n):
    q = unquote(n)
    if q != n:
      out.append(q)
  return out

def scan_all(texts: list, skip: set | None = None) -> set:
  hits = set(skip or ())
  for t in texts:
    for v in scan_variants(t):
      hits |= secret_hits(v, skip=hits)
  return hits - set(skip or ())

def _redact_once(s: str, names: set) -> str:
  if 'PRIVATE KEY-----' in s:
    s2 = PRIVATE_KEY_BLOCK.sub(REDACT_FMT % 'private_key_block', s)
    if s2 != s:
      names.add('private_key_block')
      s = s2
  lower = None
  def get_lower():
    nonlocal lower
    if lower is None:
      lower = s.lower()
    return lower
  for name, rx in SECRET_PATTERNS:
    if not _needles_in(s, name, get_lower):
      continue
    parts, last, changed = [], 0, False
    for m, start, end in _iter_pattern_matches(rx, s):
      if not _valid_hit(name, m):
        continue
      # Chunk overlap can emit a second span that starts inside text already replaced.
      # Rewinding `last` would append the original bytes again, including the secret.
      if end <= last:
        continue
      names.add(name)
      if start < last:
        start = last
        repl = REDACT_FMT % name
      elif rx.groups and m.group(1):
        a, b = m.span(1)
        g = m.group(0)
        repl = g[:a - m.start()] + REDACT_FMT % name + g[b - m.start():]
      else:
        repl = REDACT_FMT % name
      parts.append(s[last:start])
      parts.append(repl)
      last = end
      changed = True
    if changed:
      parts.append(s[last:])
      s = ''.join(parts)
      lower = None
  return s

def redact_text(s: str) -> tuple:
  """(clean_text, pattern_names). clean_text has no hit in any scan variant, or is None (caller holds it back)."""
  names: set = set()
  if not s:
    return s, names
  out = _redact_once(s, names)
  if not scan_all([out]):
    return out, names
  v = out
  for f in (lambda t: unicodedata.normalize('NFKC', t).translate(ZW), lambda t: _json_unescape(_json_unescape(t)), html.unescape, unquote):
    v = _redact_once(f(v), names)
    if not scan_all([v]):
      return v, names
  return None, names

def redact(s: str) -> str:
  if not s:
    return s
  t, _ = redact_text(s)
  return t if t is not None else REDACT_FMT % 'withheld'

def cut(s: str, n: int) -> str:
  """Shorten without leaving half a token (a half secret would no longer match its pattern)."""
  if not s or len(s) <= n:
    return s
  t = s[:n]
  if not s[n].isspace():
    t = re.sub(r'\S+$', '', t)
  return t.rstrip() + '...'

# ----------------------------------------------------------------- hard excludes (never opened, never listed as private)
HARD_EXCLUDE_RX = [re.compile(p, re.I) for p in [
  r'(^|/)\.env(?!\.example$)(\.[^/]*)?$', r'(^|/)auth\.json[^/]*$', r'(^|/)\.claude\.json$', r'(^|/)mcp_auth\.json$',
  r'(^|/)id_(rsa|ed25519|ecdsa|dsa)[^/]*$', r'(^|/)\.(last-token|netrc|npmrc|pypirc|git-credentials)$',
  r'(^|/)(Login Data|Cookies|Trust Tokens|Web Data)[^/]*$', r'(^|/)\.(ssh|gnupg|aws|kube|docker)(/|$)',
  r'\.(sqlite[^/]*|db|kdbx|keychain|keystore|jks|ppk|ovpn|p12|pfx|pem|lock|log)$',
  r'(^|/)(?![^/]*\.(?:md|markdown|html?|pdf|docx?|rtf|pages|pptx)$)[^/]*(secret|credential|(?<![a-z])oauth)[^/]*$',
]]

def hard_excluded(path: str) -> str:
  p = unicodedata.normalize('NFC', path.replace('\\', '/'))
  for rx in HARD_EXCLUDE_RX:
    if rx.search(p):
      return rx.pattern
  return ''

# ----------------------------------------------------------------- document scanning (same bytes are scanned and copied)
TEXT_EXT = {'md', 'markdown', 'txt', 'csv', 'json', 'html', 'htm', 'rtf', 'svg', 'xml', 'yaml', 'yml', 'tsv'}
ZIP_EXT = {'docx', 'xlsx', 'pptx', 'odt', 'ods', 'odp', 'pages', 'numbers', 'key'}
ZIP_TEXT_PART = re.compile(r'(\.xml|\.rels|\.txt|\.json|\.svg|\.html?)$|^\[Content_Types\]\.xml$', re.I)
PDF_STREAM = re.compile(rb'(?<!end)stream\r?\n')

def decode_text(raw: bytes) -> str | None:
  for enc in ('utf-8-sig', 'utf-16'):
    try:
      t = raw.decode(enc)
      if '\x00' not in t:
        return t
    except UnicodeDecodeError:
      continue
  return None

def _zip_texts(raw: bytes) -> list:
  out = []
  total = 0
  with zipfile.ZipFile(io.BytesIO(raw)) as z:
    infos = z.infolist()
    if len(infos) > 5000:
      raise ValueError('too many parts')
    for zi in infos:
      if zi.flag_bits & 0x1:
        raise ValueError('encrypted part')
      if not ZIP_TEXT_PART.search(zi.filename):
        continue
      if zi.file_size > 50 * 1024 * 1024 or (zi.compress_size and zi.file_size / max(1, zi.compress_size) > 200):
        raise ValueError('part too large or a zip bomb')
      total += zi.file_size
      if total > 100 * 1024 * 1024:
        raise ValueError('parts too large in total')
      data = z.read(zi)
      t = data.decode('utf-8', 'replace')
      out.append(t)
      out.append(re.sub(r'<[^>]+>', '', t))
  return out

def _pdf_texts(raw: bytes) -> list:
  if b'/Encrypt' in raw[:200000] or b'/Encrypt' in raw[-20000:]:
    raise ValueError('encrypted PDF')
  out = [raw.decode('latin-1')]
  budget = 100 * 1024 * 1024
  for m in PDF_STREAM.finditer(raw):
    start = m.end()
    end = raw.find(b'endstream', start)
    if end < 0:
      break
    chunk = raw[start:end]
    try:
      d = zlib.decompressobj().decompress(chunk, budget)
    except zlib.error:
      continue
    budget -= len(d)
    if budget <= 0:
      raise ValueError('PDF streams too large')
    out.append(d.decode('latin-1'))
  tool = shutil.which('pdftotext')
  if tool:
    try:
      r = subprocess.run([tool, '-q', '-', '-'], input=raw, capture_output=True, timeout=120)
      if r.returncode == 0:
        out.append(r.stdout.decode('utf-8', 'replace'))
    except (OSError, subprocess.SubprocessError):
      pass
  return out

def scan_document(ext: str, raw: bytes) -> tuple:
  """(kind, hits, text_or_None, note). kind is text, zip, pdf, binary or unscannable."""
  if ext in TEXT_EXT:
    t = decode_text(raw)
    if t is None:
      return ('unscannable', set(), None, 'text file in an unknown encoding')
    return ('text', scan_all([t]), t, '')
  if ext in ZIP_EXT and raw[:2] == b'PK':
    try:
      return ('zip', scan_all(_zip_texts(raw)), None, '')
    except (zipfile.BadZipFile, ValueError, RuntimeError) as e:
      return ('unscannable', set(), None, str(e)[:80])
  if ext == 'pdf':
    try:
      return ('pdf', scan_all(_pdf_texts(raw)), None, '')
    except ValueError as e:
      return ('unscannable', set(), None, str(e)[:80])
  if ext in ('doc',):
    return ('binary', scan_all([raw.decode('latin-1'), raw.decode('utf-16-le', 'replace')]), None, '')
  return ('binary', set(), None, '')

# ----------------------------------------------------------------- projects and AI tools
def tool_for_path(src: dict, path: str) -> str:
  """The AI tool behind a file: the source's own path rules, then its named tool, then folder names that
  identify a tool, then Other AI. Only the path text is used; the file is never opened."""
  norm = path.replace('\\', '/')
  for rx, tool in src.get('tool_rules') or []:
    if rx.search(norm):
      return tool
  if src.get('tool'):
    return src['tool']
  for tool, rx in AI_PATH_HINTS:
    if rx.search(norm):
      return tool
  return DEFAULT_TOOL

def assign_project(cfg: dict, paths: list, tags: list, text: str) -> tuple:
  """(project, basis). Folder rules first (longest prefix), then tags, then keyword score in title and first text."""
  best = None
  for proj in cfg['projects']:
    for pre in proj['folders']:
      for p in paths:
        if p and (p == pre or p.startswith(pre.rstrip('/\\') + os.sep) or p.replace('\\', '/').startswith(pre.replace('\\', '/').rstrip('/') + '/')):
          if not best or len(pre) > len(best[1]):
            best = (proj['name'], pre)
  if best:
    return best[0], 'folder ' + best[1]
  low_tags = {t.lower() for t in tags}
  hit = [p['name'] for p in cfg['projects'] if low_tags & {t.lower() for t in p['tags']}]
  if len(hit) == 1:
    return hit[0], 'tag'
  head = (text or '')[:2000]
  scores = []
  for proj in cfg['projects']:
    n = sum(len(rx.findall(head)) for rx in proj['keyword_rx'])
    if n:
      scores.append((n, proj['name']))
  scores.sort(reverse=True)
  if scores and (len(scores) == 1 or scores[0][0] >= 2 * scores[1][0]):
    return scores[0][1], 'keywords'
  if scores:
    return 'Multiple projects', 'keywords: ' + ', '.join(n for _, n in scores[:3])
  return '', 'unassigned'

# ----------------------------------------------------------------- AI chats: summary pages only, never raw copies
SESSION_FORMATS = ('codex', 'claude', 'cursor', 'grok', 'generic-jsonl')
EXPORT_FORMATS = ('chatgpt-export', 'claude-export', 'generic-json')
MARKDOWN_FORMATS = ('generic-markdown',)
CHAT_FORMATS = SESSION_FORMATS + EXPORT_FORMATS + MARKDOWN_FORMATS
CHAT_INCLUDE = {
  'codex': r'\.jsonl$', 'claude': r'\.jsonl$', 'cursor': r'\.jsonl$', 'grok': r'(^|/)chat_history\.jsonl$|\.jsonl$',
  'generic-jsonl': r'\.jsonl$',
  'chatgpt-export': r'(^|/)conversations\.json$', 'claude-export': r'(^|/)conversations\.json$',
  'generic-json': r'\.json$',
  'generic-markdown': r'\.(md|markdown|txt)$',
}
SKIP_ASK = re.compile(r'^\s*(<environment_context|<user_instructions|<permissions|<collaboration|# AGENTS\.md|<command-|<local-command|Caveat:|<system-reminder|\[Request interrupted)', re.I)
DECISION_RX = re.compile(r'(?i)\b(decided|decision|we will|i will|going with|chose|next steps?|recommend|shipped|deployed|done:|blocked|root cause|fixed)\b')
WRAPPER_RX = re.compile(r'(?is)<(user_info|rules|agent_skills|system[_-]reminder|timestamp|open_and_recently_viewed_files|git_status|attached_files|cursor_commands|environment_context|user_instructions|available_skills|manually_attached_skills|agent_transcripts|mcp_[a-z_]+)>.*?</\1>')
REVIEWER_RX = re.compile(r'^\s*The following is the Codex agent history', re.I)
LINE_LIMIT = 8 * 1024 * 1024

def new_summary() -> dict:
  return {'title': None, 'cwd': None, 'first_ts': None, 'last_ts': None, 'asks': [], 'files': [], 'decisions': [], 'n_user': 0, 'n_asst': 0, 'final': None, 'reviewer': False}

def _texts(content: Any) -> list:
  if isinstance(content, str):
    return [content]
  out = []
  if isinstance(content, list):
    for c in content:
      if isinstance(c, dict):
        if c.get('type') in ('tool_result', 'tool_use', 'image', 'function_call_output'):
          continue
        if isinstance(c.get('text'), str):
          out.append(c['text'])
      elif isinstance(c, str):
        out.append(c)
  return out

def _add_file(S: dict, f: str) -> None:
  if f not in S['files'] and len(S['files']) < 40:
    S['files'].append(f)

def _files_from_input(obj: Any, S: dict) -> None:
  if isinstance(obj, str):
    for m in re.finditer(r'\*\*\* (?:Update|Add|Delete) File: (.+)', obj):
      _add_file(S, m.group(1).strip())
    try:
      obj = json.loads(obj)
    except ValueError:
      return
  if isinstance(obj, dict):
    for k in ('file_path', 'path', 'notebook_path', 'target_file', 'filePath'):
      v = obj.get(k)
      if isinstance(v, str) and len(v) < 300 and ('/' in v or '\\' in v):
        _add_file(S, v)
    for k in ('input', 'arguments', 'patch'):
      if k in obj:
        _files_from_input(obj[k], S)

def _ts(value: Any, S: dict) -> None:
  if isinstance(value, (int, float)) and value > 0:
    value = dt.datetime.fromtimestamp(value, dt.timezone.utc).isoformat(timespec='seconds')
  if isinstance(value, str) and value:
    S['first_ts'] = S['first_ts'] or value
    S['last_ts'] = value

def clean_ask(t: str) -> str:
  t = WRAPPER_RX.sub(' ', t)
  m = re.search(r'(?is)<user_query>(.*?)</user_query>', t)
  if m:
    t = m.group(1)
  else:
    t = re.sub(r'(?is)<([a-z][a-z0-9_\-]*)>.*?</\1>', ' ', t)
  t = re.sub(r'<[^>]{1,60}>', ' ', t)
  return re.sub(r'\s+', ' ', t).strip()

def _user(S: dict, texts: list) -> None:
  for t in texts:
    if not t or SKIP_ASK.search(t):
      continue
    if REVIEWER_RX.search(t):
      S['reviewer'] = True
      continue
    t = clean_ask(t)
    if not t:
      continue
    S['n_user'] += 1
    if len(S['asks']) < 4:
      S['asks'].append(cut(t, 1200))
    break

def _asst(S: dict, texts: list) -> None:
  S['n_asst'] += 1
  for t in texts:
    for ln in t.splitlines():
      if len(S['decisions']) < 8 and DECISION_RX.search(ln) and 20 < len(ln.strip()) < 400:
        S['decisions'].append(ln.strip())
    S['final'] = cut(t, 2000)

def transcript_line(fmt: str, o: dict, S: dict) -> None:
  _ts(o.get('timestamp'), S)
  if fmt == 'claude':
    if o.get('cwd') and not S['cwd']:
      S['cwd'] = o['cwd']
    if o.get('type') == 'summary' and o.get('summary'):
      S['title'] = S['title'] or o['summary']
    msg = o.get('message') if isinstance(o.get('message'), dict) else None
    if o.get('type') == 'user' and msg and not o.get('isMeta'):
      _user(S, _texts(msg.get('content')))
    elif o.get('type') == 'assistant' and msg:
      _asst(S, _texts(msg.get('content')))
      for c in msg.get('content') or []:
        if isinstance(c, dict) and c.get('type') == 'tool_use':
          _files_from_input(c.get('input'), S)
  elif fmt == 'codex':
    pl = o.get('payload') if isinstance(o.get('payload'), dict) else {}
    if o.get('type') == 'session_meta':
      S['cwd'] = pl.get('cwd') or S['cwd']
      S['session_id'] = pl.get('id') or S.get('session_id')
    elif o.get('type') == 'response_item':
      if pl.get('type') == 'message' and pl.get('role') == 'user':
        _user(S, _texts(pl.get('content')))
      elif pl.get('type') == 'message' and pl.get('role') == 'assistant':
        _asst(S, _texts(pl.get('content')))
      elif pl.get('type') in ('function_call', 'custom_tool_call'):
        _files_from_input(pl.get('arguments') or pl.get('input'), S)
    elif o.get('type') == 'event_msg' and pl.get('type') == 'task_complete' and pl.get('last_agent_message'):
      S['final'] = cut(str(pl['last_agent_message']), 2000)
  elif fmt == 'cursor':
    msg = o.get('message') if isinstance(o.get('message'), dict) else {}
    if o.get('role') == 'user':
      _user(S, _texts(msg.get('content')))
    elif o.get('role') == 'assistant':
      _asst(S, _texts(msg.get('content')))
      for c in msg.get('content') or []:
        if isinstance(c, dict) and c.get('type') == 'tool_use':
          _files_from_input(c.get('input'), S)
  elif fmt == 'grok':
    if o.get('type') == 'user':
      _user(S, _texts(o.get('content')))
    elif o.get('type') == 'assistant':
      _asst(S, _texts(o.get('content')))
      for tc in o.get('tool_calls') or []:
        if isinstance(tc, dict):
          _files_from_input(tc.get('arguments'), S)
  else:
    generic_transcript_line(o, S)


def _role_of(o: dict) -> str:
  role = o.get('role') or o.get('type') or o.get('sender') or o.get('author') or o.get('from') or ''
  if isinstance(role, dict):
    role = role.get('role') or role.get('type') or role.get('name') or ''
  return str(role).strip().lower()

def _content_of(o: dict) -> Any:
  for k in ('content', 'text', 'message', 'parts', 'value'):
    if k in o and o[k] not in (None, ''):
      return o[k]
  return ''

def generic_transcript_line(o: dict, S: dict) -> None:
  """Best-effort parse of a single JSONL event from any assistant export."""
  for k in ('timestamp', 'time', 'created_at', 'createdAt', 'create_time', 'datetime', 'ts', 'date'):
    if o.get(k):
      _ts(o[k], S)
      break
  if o.get('cwd') and not S['cwd']:
    S['cwd'] = o['cwd']
  if o.get('title') and not S['title']:
    S['title'] = str(o['title'])
  if o.get('summary') and not S['title']:
    S['title'] = str(o['summary'])
  role = _role_of(o)
  msg = o.get('message') if isinstance(o.get('message'), dict) else None
  content = _content_of(msg) if msg and not o.get('content') else _content_of(o)
  texts = _texts(content)
  if not texts and isinstance(o.get('parts'), list):
    texts = [p for p in o['parts'] if isinstance(p, str)]
  user_roles = ('user', 'human', 'prompt', 'question', 'customer', 'prompter')
  asst_roles = ('assistant', 'ai', 'model', 'bot', 'gpt', 'claude', 'grok', 'gemini', 'copilot', 'perplexity', 'system', 'tool')
  if role in user_roles or (role == 'user' or (o.get('type') == 'user')):
    _user(S, texts)
  elif role in asst_roles or o.get('type') in ('assistant', 'ai'):
    _asst(S, texts)
    for tc in o.get('tool_calls') or []:
      if isinstance(tc, dict):
        _files_from_input(tc.get('arguments') or tc.get('input'), S)
  elif texts and not role:
    # some exports are alternating records without a role
    if S['n_user'] <= S['n_asst']:
      _user(S, texts)
    else:
      _asst(S, texts)

def generic_conversation(c: dict, path: str) -> dict | None:
  """Summarize one conversation object from a generic JSON export."""
  if not isinstance(c, dict):
    return None
  S = new_summary()
  cid = str(c.get('conversation_id') or c.get('id') or c.get('uuid') or c.get('name') or c.get('title') or 'conversation')
  S['title'] = c.get('title') or c.get('name') or c.get('conversation_title')
  version = str(c.get('update_time') or c.get('updated_at') or c.get('updateTime') or c.get('created_at') or c.get('create_time') or '')
  messages = []
  if isinstance(c.get('mapping'), dict):
    nodes = [n.get('message') for n in c['mapping'].values() if isinstance(n, dict) and isinstance(n.get('message'), dict)]
    nodes.sort(key=lambda m: m.get('create_time') or m.get('created_at') or 0)
    messages = nodes
  elif isinstance(c.get('chat_messages'), list):
    messages = [m for m in c['chat_messages'] if isinstance(m, dict)]
  elif isinstance(c.get('messages'), list):
    messages = [m for m in c['messages'] if isinstance(m, dict)]
  elif isinstance(c.get('turns'), list):
    messages = [m for m in c['turns'] if isinstance(m, dict)]
  elif _role_of(c) or c.get('content') or c.get('text'):
    messages = [c]
  for m in messages:
    if not isinstance(m, dict):
      continue
    generic_transcript_line(m, S)
    # ChatGPT-style author.role + content.parts
    if not _role_of(m) and isinstance(m.get('author'), dict):
      _ts(m.get('create_time') or m.get('created_at'), S)
      role = (m.get('author') or {}).get('role')
      parts = [p for p in ((m.get('content') or {}).get('parts') or []) if isinstance(p, str)]
      if role == 'user':
        _user(S, parts)
      elif role == 'assistant' and parts:
        _asst(S, parts)
  blob = json.dumps(c, ensure_ascii=False)
  hits = scan_all([blob])
  return {'key': '%s#%s' % (path, cid), 'version': version, 'S': S, 'hits': hits, 'sha': hashlib.sha256(blob.encode('utf-8', 'surrogatepass')).hexdigest(), 'size': len(blob)}

def iter_generic_json_conversations(data: Any) -> list:
  if isinstance(data, list):
    if data and all(isinstance(x, dict) and (x.get('mapping') or x.get('chat_messages') or x.get('messages') or x.get('title') or x.get('name')) for x in data[:3]):
      return data
    if data and all(isinstance(x, dict) for x in data[:3]):
      # a flat list of messages: wrap as one conversation
      return [{'id': 'messages', 'title': '', 'messages': data}]
    return []
  if not isinstance(data, dict):
    return []
  for k in ('conversations', 'chats', 'threads', 'items', 'data', 'chat_history', 'history'):
    v = data.get(k)
    if isinstance(v, list):
      return v
  if isinstance(data.get('messages'), list):
    return [data]
  if data.get('mapping') or data.get('chat_messages'):
    return [data]
  return []

MD_SPEAKER = re.compile(r'(?i)^(?:#{1,6}\s*)?(?:\*\*)?(user|human|assistant|ai|model|chatgpt|claude|gemini|grok|copilot|perplexity|bot|system)(?:\*\*)?\s*:\s*(.*)$')

def scan_markdown_chat(path: str, max_bytes: int) -> dict:
  if os.path.getsize(path) > max_bytes:
    raise ValueError('larger than max_chat_bytes')
  with open(path, 'rb') as fh:
    raw = fh.read()
  text = raw.decode('utf-8', 'replace')
  hits = scan_all([text])
  S = new_summary()
  title = Path_stem_title(path)
  for line in text.splitlines()[:20]:
    s = line.strip()
    if s.startswith('# ') and not s.lower().startswith('# user') and not s.lower().startswith('# assistant'):
      title = s[2:].strip()
      break
  S['title'] = title
  cur_role = None
  buf: list[str] = []
  def flush() -> None:
    nonlocal cur_role, buf
    body = '\n'.join(buf).strip()
    buf = []
    if not body or not cur_role:
      return
    if cur_role in ('user', 'human'):
      _user(S, [body])
    else:
      _asst(S, [body])
  for line in text.splitlines():
    m = MD_SPEAKER.match(line.strip())
    if m:
      flush()
      cur_role = m.group(1).lower()
      rest = m.group(2).strip()
      buf = [rest] if rest else []
    else:
      buf.append(line)
  flush()
  sha = hashlib.sha256(raw).hexdigest()
  st = os.stat(path)
  return {'key': path, 'version': str(st.st_mtime_ns), 'S': S, 'hits': hits, 'sha': sha, 'size': st.st_size, 'path': path, 'mtime_ns': st.st_mtime_ns}

def Path_stem_title(path: str) -> str:
  name = os.path.splitext(os.path.basename(path))[0]
  return name.replace('_', ' ').replace('-', ' ')

def scan_transcript(path: str, fmt: str, max_bytes: int) -> tuple:
  """One streaming pass: sha256, secret scan of every byte, extractive summary. Bounded memory."""
  st = os.stat(path)
  if st.st_size > max_bytes:
    raise ValueError('larger than max_chat_bytes')
  h = hashlib.sha256()
  hits: set = set()
  S = new_summary()
  total = 0
  tail = ''
  with open(path, 'rb') as fh:
    while True:
      raw = fh.readline(LINE_LIMIT)
      if not raw:
        break
      total += len(raw)
      h.update(raw)
      line = raw.decode('utf-8', 'replace')
      hits |= scan_all([tail + line], skip=hits)
      complete = raw.endswith(b'\n') or len(raw) < LINE_LIMIT
      if not complete:
        tail = line[-4096:]
        continue
      if tail:
        tail = ''
        continue
      try:
        o = json.loads(line)
      except ValueError:
        continue
      if isinstance(o, dict):
        transcript_line(fmt, o, S)
    st2 = os.fstat(fh.fileno())
  if (st2.st_size, st2.st_mtime_ns) != (st.st_size, st.st_mtime_ns) or total != st.st_size:
    raise ChangedWhileReading('changed while reading')
  return h.hexdigest(), S, hits, st

class ChangedWhileReading(Exception):
  pass

def scan_export(path: str, fmt: str, max_bytes: int) -> list:
  """ChatGPT or Claude.ai data export (conversations.json). One summary per conversation."""
  if os.path.getsize(path) > max_bytes:
    raise ValueError('larger than max_chat_bytes')
  with open(path, 'rb') as fh:
    raw = fh.read()
  data = json.loads(raw.decode('utf-8'))
  if fmt == 'generic-json':
    out = []
    for c in iter_generic_json_conversations(data):
      item = generic_conversation(c, path)
      if item:
        out.append(item)
    return out
  convs = data if isinstance(data, list) else data.get('conversations', []) if isinstance(data, dict) else []
  out = []
  for c in convs:
    if not isinstance(c, dict):
      continue
    S = new_summary()
    if fmt == 'chatgpt-export':
      cid = str(c.get('conversation_id') or c.get('id') or c.get('title'))
      S['title'] = c.get('title')
      version = str(c.get('update_time') or c.get('create_time') or '')
      nodes = [n.get('message') for n in (c.get('mapping') or {}).values() if isinstance(n, dict) and isinstance(n.get('message'), dict)]
      nodes.sort(key=lambda m: m.get('create_time') or 0)
      for m in nodes:
        _ts(m.get('create_time'), S)
        role = (m.get('author') or {}).get('role')
        parts = [p for p in ((m.get('content') or {}).get('parts') or []) if isinstance(p, str)]
        if role == 'user':
          _user(S, parts)
        elif role == 'assistant' and parts:
          _asst(S, parts)
    else:
      cid = str(c.get('uuid') or c.get('name'))
      S['title'] = c.get('name')
      version = str(c.get('updated_at') or c.get('created_at') or '')
      for m in c.get('chat_messages') or []:
        if not isinstance(m, dict):
          continue
        _ts(m.get('created_at'), S)
        texts = [m['text']] if isinstance(m.get('text'), str) else _texts(m.get('content'))
        if m.get('sender') == 'human':
          _user(S, texts)
        elif m.get('sender') == 'assistant':
          _asst(S, texts)
    blob = json.dumps(c, ensure_ascii=False)
    hits = scan_all([blob])
    out.append({'key': '%s#%s' % (path, cid), 'version': version, 'S': S, 'hits': hits, 'sha': hashlib.sha256(blob.encode('utf-8', 'surrogatepass')).hexdigest(), 'size': len(blob)})
  return out

def codex_titles(src_path: str) -> dict:
  """Codex keeps thread names in session_index.jsonl next to sessions/. Maps session id -> title."""
  out = {}
  for base in (src_path, os.path.dirname(src_path.rstrip('/\\'))):
    p = os.path.join(base, 'session_index.jsonl')
    if os.path.isfile(p) and not os.path.islink(p):
      try:
        with open(p, encoding='utf-8', errors='replace') as fh:
          for line in fh:
            try:
              o = json.loads(line)
            except ValueError:
              continue
            if isinstance(o, dict) and o.get('id') and o.get('thread_name'):
              out[str(o['id'])] = str(o['thread_name'])
      except OSError:
        pass
      break
  return out

def title_for(S: dict, path: str, titles: dict) -> str:
  raw = ''
  for sid, name in titles.items():
    if sid and sid in os.path.basename(path):
      raw = name
      break
  if not raw and S.get('title'):
    raw = str(S['title'])
  if not raw and S.get('asks'):
    raw = S['asks'][0]
  if not raw:
    raw = os.path.splitext(os.path.basename(path))[0]
  clean = re.sub(r'\[REDACTED-KEY:[a-z_]+\]', '(key)', redact(re.sub(r'\s+', ' ', str(raw))))
  return cut(clean, 70) or 'chat'

def chat_files(src: dict, errors: list) -> list:
  inc = re.compile(src.get('include') or CHAT_INCLUDE[src['format']], re.I)
  root = src['path']
  out = []
  if not os.path.isdir(root):
    errors.append('chat folder missing: %s' % root)
    return out
  def onerror(exc: OSError) -> None:
    errors.append('cannot read %s: %s' % (getattr(exc, 'filename', root), exc))
  for dp, dn, fn in os.walk(root, followlinks=False, onerror=onerror):
    dn[:] = [d for d in dn if d not in PRUNE_DIRS and not d.startswith('.') and not os.path.islink(os.path.join(dp, d)) and not hard_excluded(os.path.join(dp, d) + '/')]
    for f in fn:
      p = os.path.join(dp, f)
      rel = os.path.relpath(p, root).replace('\\', '/')
      if not inc.search(rel) or hard_excluded(p):
        continue
      try:
        st = os.lstat(p)
      except OSError as e:
        errors.append('cannot stat %s: %s' % (p, e))
        continue
      if stat.S_ISREG(st.st_mode):
        out.append({'src': src, 'path': p, 'rel': rel, 'size': st.st_size, 'mtime': st.st_mtime, 'mtime_ns': st.st_mtime_ns, 'st': st})
  return out

def first_timestamp(path: str) -> float | None:
  try:
    with open(path, 'rb') as fh:
      for _ in range(50):
        raw = fh.readline(1024 * 1024)
        if not raw:
          break
        try:
          o = json.loads(raw)
        except ValueError:
          continue
        if not isinstance(o, dict):
          continue
        t = o.get('timestamp')
        if not t and isinstance(o.get('payload'), dict):
          t = o['payload'].get('timestamp')
        if isinstance(t, str):
          try:
            return dt.datetime.fromisoformat(t.replace('Z', '+00:00')).timestamp()
          except ValueError:
            continue
  except OSError:
    return None
  return None

def chats_to_wrap_up(cfg: dict, state: dict, now: dt.datetime) -> list:
  """Chats used for more than age_hours and touched in the last used_within_hours, or bigger than max_bytes."""
  w = cfg['wrapup']
  out = []
  errs: list = []
  nowts = now.timestamp()
  for src in cfg['chat_sources']:
    if src['format'] not in SESSION_FORMATS:
      continue
    titles = codex_titles(src['path']) if src['format'] == 'codex' else {}
    for it in chat_files(src, errs):
      rec = state.get('chats', {}).get(it['path'], {})
      started = rec.get('started') or first_timestamp(it['path']) or getattr(it['st'], 'st_birthtime', None) or it['st'].st_ctime
      age_h = (nowts - started) / 3600.0
      used_recent = nowts - it['mtime'] <= w['used_within_hours'] * 3600
      reasons = []
      if age_h >= w['age_hours'] and used_recent:
        reasons.append('open %.0f hours and used in the last %d hours' % (age_h, w['used_within_hours']))
      if it['size'] >= w['max_bytes']:
        reasons.append('%.2f GB' % (it['size'] / 1e9))
      if not reasons:
        continue
      title = rec.get('title') or title_for({}, it['path'], titles)
      if any(title.startswith(p) for p in w['retired_title_prefixes']):
        continue
      out.append({'tool': src['tool'], 'title': title, 'path': it['path'], 'size': it['size'], 'age_hours': round(age_h, 1), 'last_used': dt.datetime.fromtimestamp(it['mtime'], now.tzinfo).isoformat(timespec='minutes'), 'reason': '; '.join(reasons)})
  out.sort(key=lambda r: -r['size'])
  return out

def yq(s: Any) -> str:
  return json.dumps(str(s if s is not None else ''), ensure_ascii=False)

def page_slug(s: str, limit: int = 90) -> str:
  s = re.sub(r'[\\/:*?"<>|#^\[\]\x00-\x1f]+', ' ', s)
  s = re.sub(r'\s+', ' ', s).strip(' .')
  return (s[:limit].rstrip(' .') or 'chat')

def render_chat_page(it: dict, created: str, run_id: str, report_rel: str, updated: str = '') -> str:
  S, src = it['S'], it['src']
  asks = [cut(redact(re.sub(r'\s+', ' ', a)), 280) for a in S['asks']]
  tags = ['source', 'chat', re.sub(r'[^a-z0-9-]+', '-', src['tool'].lower()).strip('-') or 'ai']
  if it.get('project') and it['project'] != 'Multiple projects':
    tags.append(re.sub(r'[^a-z0-9-]+', '-', it['project'].lower()).strip('-'))
  fm = ['---', 'type: source', 'status: summary', 'tags:'] + ['  - ' + t for t in tags if t] + [
    'created: %s' % created, 'tool: %s' % yq(src['tool']), 'project: %s' % yq(it.get('project') or ''),
    'source_path: %s' % yq(it['display_path']), 'session_start: %s' % yq(S['first_ts'] or ''), 'session_end: %s' % yq(S['last_ts'] or ''),
    'cwd: %s' % yq(redact(S['cwd'] or '')), 'generator: %s' % GENERATOR, 'nightly_run: %s' % yq(run_id), 'sha256: %s' % it['sha']]
  if updated:
    fm.append('updated: %s' % updated)
  if it['hits']:
    fm.append('secrets_masked: [%s]' % ', '.join(sorted(it['hits'])))
  fm.append('---')
  body = ['', '# %s' % page_slug(redact(it['title']), 200), '',
    '> Summary of a %s chat. The chat itself is never copied into the vault. Built from the chat file without AI, so treat the key lines as unverified.' % src['tool'], '',
    '## Where it came from', '', '- `%s` (%d KB)' % (it['display_path'].replace('`', "'"), max(1, it['size'] // 1024)),
    '- Working folder: `%s`' % redact(S['cwd'] or 'unknown').replace('`', "'"),
    '- Messages: %d from the owner, %d from the assistant' % (S['n_user'], S['n_asst']),
    '- Project: %s (%s)' % (it.get('project') or 'not assigned', it.get('project_basis') or 'unassigned')]
  if updated:
    body.append('- Updated on %s: the chat grew since this page was first written.' % updated)
  if it['hits']:
    body.append('- Secrets masked in this page: %s. Values are replaced with `[REDACTED-KEY:<pattern>]`.' % ', '.join(sorted(it['hits'])))
  body += ['', '## Summary', '', '**First asks:**', ''] + (['- ' + a for a in asks] or ['- (none found)'])
  if S.get('final'):
    body += ['', '**Last assistant message (excerpt):** ' + cut(redact(re.sub(r'\s+', ' ', S['final'])), 500)]
  if S['files']:
    body += ['', '**Files touched:**', ''] + ['- `%s`' % redact(f).replace('`', "'") for f in S['files'][:25]]
  if S['decisions']:
    body += ['', '## Key lines (unverified)', ''] + ['- ' + cut(redact(d), 300) for d in S['decisions']]
  body += ['', '## Related', '', '[[%s]]' % report_rel[:-3] if report_rel.endswith('.md') else report_rel, '']
  return '\n'.join(fm + body)

def split_related(text: str) -> tuple:
  i = text.find('\n## Related')
  return (text, '') if i < 0 else (text[:i], text[i:])

def text_sha(s: str) -> str:
  return hashlib.sha256(s.encode('utf-8', 'surrogatepass')).hexdigest()

# ----------------------------------------------------------------- redact secrets in finished chat ORIGINALS (opt-in)
# Order is fixed: encrypted backup first, checked, then each original is rewritten atomically. Any doubt leaves the
# original untouched. Needs openssl and a public recipient certificate; the private key never sits on this computer
# in a place the job reads.
ENVELOPED_OID = bytes.fromhex('06092a864886f70d010703')
AES256CBC_OID = bytes.fromhex('060960864801650304012a')

def find_openssl(cfg: dict) -> str:
  o = cfg['originals']
  if o.get('openssl'):
    return o['openssl'] if os.path.isfile(o['openssl']) else ''
  for c in ('/usr/bin/openssl', '/opt/homebrew/bin/openssl', '/usr/local/bin/openssl'):
    if os.path.isfile(c):
      return c
  return shutil.which('openssl') or ''

def cert_serial(openssl: str, cert: str) -> tuple:
  if not os.path.isfile(cert) or os.path.islink(cert):
    return None, 'recipient certificate missing: %s' % cert
  try:
    r = subprocess.run([openssl, 'x509', '-in', cert, '-noout', '-serial', '-checkend', '0'], capture_output=True, text=True, timeout=60)
  except (OSError, subprocess.SubprocessError) as e:
    return None, 'openssl x509 failed: %s' % type(e).__name__
  m = re.search(r'serial=([0-9A-Fa-f]+)', r.stdout)
  if r.returncode != 0 or not m:
    return None, 'recipient certificate expired or unreadable'
  hx = m.group(1)
  if len(hx) % 2:
    hx = '0' + hx
  return bytes.fromhex(hx), ''

def check_cms(path: str, serial: bytes) -> list:
  probs = []
  with open(path, 'rb') as fh:
    head = fh.read(8192)
  if ENVELOPED_OID not in head[:64]:
    probs.append('not CMS EnvelopedData')
  if serial.lstrip(b'\x00') not in head:
    probs.append('recipient serial not found')
  if AES256CBC_OID not in head:
    probs.append('content cipher is not AES-256-CBC')
  return probs

def file_is_open(path: str) -> bool:
  """True when another process has the file open. Informational only: unknown is False, not a skip."""
  if sys.platform == 'darwin' or (os.name != 'nt' and not os.path.isdir('/proc')):
    lsof = '/usr/sbin/lsof' if os.path.exists('/usr/sbin/lsof') else shutil.which('lsof')
    if not lsof:
      return False
    try:
      r = subprocess.run([lsof, '-t', '--', path], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
      return False
    if r.returncode not in (0, 1):
      return False
    return bool(r.stdout.strip())
  if os.name == 'nt':
    return False  # Windows refuses the final replace of a file another program holds open; that error leaves it untouched
  real = os.path.realpath(path)
  me = str(os.getpid())
  try:
    pids = [p for p in os.listdir('/proc') if p.isdigit() and p != me]
  except OSError:
    return False
  for pid in pids:
    fd_dir = '/proc/%s/fd' % pid
    try:
      for fd in os.listdir(fd_dir):
        try:
          if os.readlink(os.path.join(fd_dir, fd)) == real:
            return True
        except OSError:
          continue
    except OSError:
      continue
  return False

def _json_ok(t: str) -> bool:
  try:
    json.loads(t)
    return True
  except ValueError:
    return False

def _hit_values(text):
  """(pattern, literal) for every validated hit in any scan variant of text. Pattern names only leave this module."""
  out = set()
  for v in scan_variants(text):
    lower = None
    def get_lower(v=v):
      nonlocal lower
      if lower is None:
        lower = v.lower()
      return lower
    for name, rx in SECRET_PATTERNS:
      if not _needles_in(v, name, get_lower):
        continue
      for m, _a, _b in _iter_pattern_matches(rx, v):
        if not _valid_hit(name, m):
          continue
        val = m.group(1) if rx.groups and m.group(1) else m.group(0)
        for piece in [val] + val.split('\\'):             # a value seen through an escape view may carry a backslash
          if len(piece) >= 4:
            out.add((name, piece))
  return out

def _mask_json_residual(obj, names):
  """v2.3.1: a hit that only shows in the serialized line (e.g. a key/value pair split across two strings, or
  escaped JSON nested in a string whose own variants do not unescape it). Masks the hit values inside the decoded
  strings and re-serializes with json.dumps, so the result is always valid JSON. Last resort: withhold any string
  value that still hits in its own or its escaped form."""
  def sub(o, hv):
    if isinstance(o, str):
      for name, val in hv:
        if val in o:
          o = o.replace(val, REDACT_FMT % name)
          names.add(name)
      return o
    if isinstance(o, list):
      return [sub(x, hv) for x in o]
    if isinstance(o, dict):
      return {sub(k, hv): sub(v, hv) for k, v in o.items()}
    return o
  def dump(o):
    return json.dumps(o, ensure_ascii=False, separators=(',', ':'))
  for _ in range(4):
    ser = dump(obj)
    hv = sorted(_hit_values(ser), key=lambda x: -len(x[1]))
    if not hv:
      return ser
    nxt = sub(obj, hv)
    if nxt == obj:
      break
    obj = nxt
  def withhold(o):
    if isinstance(o, str):
      if scan_all([o]) or scan_all([dump(o)]):
        names.add('withheld')
        return REDACT_FMT % 'withheld'
      return o
    if isinstance(o, list):
      return [withhold(x) for x in o]
    if isinstance(o, dict):
      return {k: withhold(v) for k, v in o.items()}
    return o
  return dump(withhold(obj))

def redact_jsonl_line(raw):
  """Redact one JSONL line (bytes, newline kept). Returns (new_bytes, names) or (raw, empty set) when clean.
  A JSON line is parsed and every string (keys too) is masked, then re-serialized compactly; the result must parse
  and re-scan clean. Raises ValueError when that cannot be guaranteed. Huge lines parse first and mask
  strings individually so a 50-80 MB payload is not run through every regex as one blob."""
  body = raw.rstrip(b'\r\n')
  nl = raw[len(body):]
  line = body.decode('utf-8', 'surrogateescape')
  if len(line) < HUGE_LINE_BYTES and not scan_all([line]):
    return raw, set()
  names = set()
  def walk(o):
    if isinstance(o, str):
      if not scan_all([o]):
        return o
      t, n = redact_text(o)
      names.update(n)
      if t is None:
        names.add('withheld')
        return REDACT_FMT % 'withheld'
      return t
    if isinstance(o, list):
      return [walk(x) for x in o]
    if isinstance(o, dict):
      return {walk(k): walk(v) for k, v in o.items()}
    return o
  try:
    obj = json.loads(line)
    is_json = True
  except ValueError:
    is_json = False
  if is_json:
    obj = walk(obj)
    if len(line) >= HUGE_LINE_BYTES and not names:
      return raw, set()
    new = json.dumps(obj, ensure_ascii=False, separators=(',', ':'))
    if scan_all([new]):
      # v2.3.1 (10/29/2026): the old whole-line redact_text pass is kept only when its result still parses
      # and scans clean. It can unescape \n into raw newlines (json.loads then fails with 'Invalid control
      # character' and the original stayed unmasked), so otherwise mask inside the decoded values instead.
      t, n = redact_text(new)
      if t is not None and _json_ok(t) and not scan_all([t]):
        names.update(n)
        new = t
      else:
        new = _mask_json_residual(obj, names)
    json.loads(new)
  else:
    new, n = redact_text(line)
    names.update(n)
    if new is None:
      raise ValueError('non-JSON line could not be redacted reliably')
  if scan_all([new]):
    raise ValueError('line still has a secret-pattern hit after redaction')
  try:
    enc = new.encode('utf-8', 'surrogateescape')
  except UnicodeEncodeError:                         # lone surrogates from \ud83d-style escapes: keep them escaped
    if not is_json:
      raise ValueError('line cannot be re-encoded')
    new = json.dumps(json.loads(new), ensure_ascii=True, separators=(',', ':'))
    if scan_all([new]):
      raise ValueError('line still has a secret-pattern hit after redaction')
    enc = new.encode('ascii')
  return enc + nl, names

class TooLarge(Exception):
  pass

class OriginalTimeout(Exception):
  """A single originals file exceeded originals_file_timeout_s."""

def _deadline_hit(deadline):
  if deadline is not None and time.time() >= deadline:
    raise OriginalTimeout('originals file exceeded the per-file time limit')

def _run_with_deadline(seconds, fn, *args, **kwargs):
  """Run fn, aborting after seconds. SIGALRM is best-effort (a C regex may not stop until it returns);
  scan_original / redact_original_in_place also check the deadline between lines."""
  if not seconds or seconds <= 0:
    return fn(*args, **kwargs)
  deadline = time.time() + seconds
  kwargs = dict(kwargs)
  kwargs['deadline'] = deadline
  if hasattr(signal, 'setitimer') and hasattr(signal, 'SIGALRM'):
    def _on_alrm(signum, frame):
      raise OriginalTimeout('originals file exceeded %ss' % seconds)
    prev = signal.getsignal(signal.SIGALRM)
    try:
      signal.signal(signal.SIGALRM, _on_alrm)
      signal.setitimer(signal.ITIMER_REAL, seconds)
      try:
        return fn(*args, **kwargs)
      finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    finally:
      signal.signal(signal.SIGALRM, prev)
  return fn(*args, **kwargs)

def _iter_lines(fh, max_line: int):
  """Yield one line at a time (newline kept). Raises TooLarge when a single line exceeds max_line."""
  while True:
    raw = fh.readline(max_line + 1)
    if not raw:
      return
    if len(raw) > max_line:
      raise TooLarge('line over redact_originals.max_line_bytes')
    yield raw

def _original_precheck(path: str, o: dict):
  """Return (kinds, reason) to skip, or None. kinds is a list of 'too_large' and/or 'in_use'.
  'in_use' means recently modified (mtime within redact_originals.in_use_minutes). Open handles are not a skip."""
  try:
    st = os.lstat(path)
  except OSError as e:
    return (['in_use'], 'not readable: %s' % type(e).__name__)
  kinds, parts = [], []
  if not stat.S_ISREG(st.st_mode):
    return (['in_use'], 'not a regular file')
  if st.st_size > o['max_file_bytes']:
    kinds.append('too_large')
    parts.append('too large (%.1f MB, cap %d MB)' % (st.st_size / (1024 * 1024), o['max_file_bytes'] // (1024 * 1024)))
  age_s = time.time() - st.st_mtime
  if age_s < o['in_use_minutes'] * 60:
    kinds.append('in_use')
    parts.append('modified %.0f minutes ago (in-use window %d min)' % (age_s / 60, int(o['in_use_minutes'])))
  if not kinds:
    return None
  return (kinds, '; '.join(parts))

def _record_orig_skip(res: dict, path: str, kinds: list, reason: str) -> None:
  res['skipped'].append((path, reason))
  for k, key in (('too_large', 'skipped_too_large'), ('in_use', 'skipped_in_use'), ('timeout', 'skipped_timed_out')):
    if k in kinds:
      res[key].append((path, reason))

def scan_original(path: str, max_line: int = 2 * 1024 * 1024 * 1024, deadline=None) -> tuple:
  h = hashlib.sha256()
  hits: set = set()
  with open(path, 'rb') as fh:
    st = os.fstat(fh.fileno())
    for raw in _iter_lines(fh, max_line):
      _deadline_hit(deadline)
      h.update(raw)
      hits |= scan_all([raw.decode('utf-8', 'surrogateescape')], skip=hits)
    st2 = os.fstat(fh.fileno())
  if (st.st_size, st.st_mtime_ns) != (st2.st_size, st2.st_mtime_ns):
    raise ChangedWhileReading('changed while scanning')
  return hits, h.hexdigest(), (st.st_size, st.st_mtime_ns)

class _HashReader:
  def __init__(self, fh: Any) -> None:
    self.fh, self.h, self.n = fh, hashlib.sha256(), 0
  def read(self, n: int = -1) -> bytes:
    b = self.fh.read(n)
    self.h.update(b)
    self.n += len(b)
    return b

def encrypt_backup(todo: list, openssl: str, cert: str, serial: bytes, out_dir: str, date_name: str) -> tuple:
  os.makedirs(out_dir, mode=0o700, exist_ok=True)
  out = os.path.join(out_dir, '%s.enc' % date_name)
  n = 2
  while os.path.exists(out):
    out = os.path.join(out_dir, '%s-%d.enc' % (date_name, n))
    n += 1
  proc = subprocess.Popen([openssl, 'cms', '-encrypt', '-binary', '-aes256', '-outform', 'DER', '-out', out, cert], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
  archived: dict = {}
  manifest = []
  try:
    with tarfile.open(fileobj=proc.stdin, mode='w|') as tar:
      for it in todo:
        with open(it['path'], 'rb') as fh:
          st = os.fstat(fh.fileno())
          ti = tarfile.TarInfo('originals/%04d-%s' % (len(manifest), os.path.basename(it['path'])))
          ti.size, ti.mtime, ti.mode = st.st_size, int(st.st_mtime), 0o600
          rd = _HashReader(fh)
          tar.addfile(ti, rd)
          st2 = os.fstat(fh.fileno())
        sha = rd.h.hexdigest()
        if (st2.st_size, st2.st_mtime_ns) == it['ident'] and rd.n == st.st_size and sha == it['sha']:
          archived[it['path']] = sha
          manifest.append({'path': it['path'], 'member': ti.name, 'sha256': sha, 'size': st.st_size, 'patterns': sorted(it['hits'])})
      mb = json.dumps({'generator': GENERATOR, 'version': VERSION, 'files': manifest}, indent=1).encode('utf-8')
      ti = tarfile.TarInfo('manifest.json')
      ti.size, ti.mtime, ti.mode = len(mb), int(time.time()), 0o600
      tar.addfile(ti, io.BytesIO(mb))
    proc.stdin.close()
    err = proc.stderr.read()
    rc = proc.wait(timeout=3600)
  except BaseException:
    proc.kill()
    proc.wait()
    raise
  if rc != 0:
    raise RuntimeError('openssl cms failed (exit %d): %s' % (rc, err.decode('utf-8', 'replace')[:160]))
  probs = check_cms(out, serial)
  if probs:
    raise RuntimeError('backup check failed: ' + '; '.join(probs))
  if os.path.getsize(out) < sum(os.path.getsize(p) for p in archived):
    raise RuntimeError('backup is smaller than the files in it')
  return out, archived

def redact_original_in_place(path: str, want_sha: str, want_ident: tuple, max_line: int = 2 * 1024 * 1024 * 1024, deadline=None) -> set:
  d, base = os.path.dirname(path), os.path.basename(path)
  tmp = os.path.join(d, '.%s.sb-redact-%d.tmp' % (base[:80], os.getpid()))
  names: set = set()
  flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)
  with open(path, 'rb') as fh:
    st = os.fstat(fh.fileno())
    if (st.st_size, st.st_mtime_ns) != want_ident:
      raise ChangedWhileReading('original changed since the backup')
    tfd = os.open(tmp, flags, 0o600)
    h = hashlib.sha256()
    try:
      with os.fdopen(tfd, 'wb') as out:
        for raw in _iter_lines(fh, max_line):
          _deadline_hit(deadline)
          h.update(raw)
          new, n = redact_jsonl_line(raw)
          names |= n
          out.write(new)
        out.flush()
        os.fsync(out.fileno())
    except BaseException:
      os.unlink(tmp)
      raise
  try:
    if h.hexdigest() != want_sha:
      raise ChangedWhileReading('original differs from the backed-up bytes')
    with open(tmp, 'rb') as vf:
      for raw in _iter_lines(vf, max_line):
        _deadline_hit(deadline)
        if scan_all([raw.decode('utf-8', 'surrogateescape')]):
          raise ValueError('masked copy still has a secret pattern')
    # Open handles (lsof) are informational only: a long-lived VM or app handle is not someone editing the chat.
    # Size and mtime are checked right before the swap instead.
    st3 = os.stat(path, follow_symlinks=False)
    if (st3.st_size, st3.st_mtime_ns) != want_ident:
      raise ChangedWhileReading('original changed during masking')
    try:
      os.chmod(tmp, stat.S_IMODE(st.st_mode) or 0o600)
    except OSError:
      pass
    os.replace(tmp, path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
  except BaseException:
    try:
      os.unlink(tmp)
    except OSError:
      pass
    raise
  return names

def redact_originals(cfg: dict, state: dict, check: bool, now: dt.datetime) -> dict:
  o = cfg['originals']
  res = {'enabled': o['enabled'], 'scanned': 0, 'cached_clean': 0, 'hits': [], 'redacted': [], 'skipped': [], 'errors': [], 'backup': '', 'note': '',
         'skipped_too_large': [], 'skipped_in_use': [], 'skipped_timed_out': [], 'open_handles': 0, 'elapsed': []}
  if not o['enabled']:
    res['note'] = 'off (redact_originals.enabled is false)'
    return res
  cache = state.setdefault('originals_clean', {})
  todo = []
  errs: list = []
  for src in cfg['chat_sources']:
    if src['format'] not in SESSION_FORMATS:
      continue
    for it in chat_files(src, errs):
      p = it['path']
      ident = [it['size'], it['mtime_ns']]
      if time.time() - it['mtime'] < o['min_age_hours'] * 3600:
        continue
      if cache.get(p) == ident:
        res['cached_clean'] += 1
        continue
      if file_is_open(p):
        res['open_handles'] += 1
      pre = _original_precheck(p, o)
      if pre:
        _record_orig_skip(res, p, pre[0], pre[1])
        continue
      t_scan = time.time()
      try:
        hits, sha, ident2 = _run_with_deadline(o['file_timeout_s'], scan_original, p, o['max_line_bytes'])
      except OriginalTimeout:
        _record_orig_skip(res, p, ['timeout'], 'time limit (%ss) during scan' % o['file_timeout_s'])
        continue
      except TooLarge as e:
        _record_orig_skip(res, p, ['too_large'], 'too large: %s' % str(e)[:80])
        continue
      except (OSError, ChangedWhileReading) as e:
        res['skipped'].append((p, 'not scanned: %s' % type(e).__name__))
        continue
      except Exception as e:
        res['errors'].append((p, 'scan failed: %s' % type(e).__name__))
        continue
      res['scanned'] += 1
      if not hits:
        if not check:
          cache[p] = list(ident2)
        continue
      res['hits'].append((p, sorted(hits)))
      pre = _original_precheck(p, o)
      if pre:
        _record_orig_skip(res, p, pre[0], pre[1])
        continue
      todo.append({'path': p, 'sha': sha, 'ident': ident2, 'hits': hits, 'scan_s': time.time() - t_scan})
  if check or not todo:
    res['note'] = 'check mode: nothing backed up or changed' if check else 'nothing to mask'
    return res
  openssl = find_openssl(cfg)
  if not openssl:
    res['errors'].append(('openssl', 'openssl not found; originals left untouched'))
    return res
  serial, why = cert_serial(openssl, o['recipient_cert'])
  if serial is None:
    res['errors'].append((o['recipient_cert'], 'no backup possible, originals left untouched: ' + why))
    return res
  try:
    out, archived = encrypt_backup(todo, openssl, o['recipient_cert'], serial, o['backup_dir'], now.strftime('%m-%d-%Y'))
  except Exception as e:
    res['errors'].append((o['backup_dir'], 'encrypted backup failed, originals left untouched: %s' % str(e)[:160]))
    return res
  res['backup'] = out
  for it in todo:
    p = it['path']
    if p not in archived:
      res['skipped'].append((p, 'changed before it could be backed up; next run retries'))
      continue
    pre = _original_precheck(p, o)
    if pre:
      _record_orig_skip(res, p, pre[0], pre[1])
      continue
    t_redact = time.time()
    try:
      names = _run_with_deadline(o['file_timeout_s'], redact_original_in_place, p, it['sha'], it['ident'], o['max_line_bytes'])
      st = os.stat(p)
    except OriginalTimeout:
      _record_orig_skip(res, p, ['timeout'], 'time limit (%ss) during masking, original untouched' % o['file_timeout_s'])
      continue
    except TooLarge as e:
      _record_orig_skip(res, p, ['too_large'], 'too large: %s' % str(e)[:80])
      continue
    except ChangedWhileReading as e:
      res['skipped'].append((p, str(e)))
      continue
    except Exception as e:
      res['errors'].append((p, 'masking failed, original untouched: %s' % str(e)[:120]))
      continue
    res['elapsed'].append((p, round(float(it.get('scan_s') or 0) + (time.time() - t_redact), 2)))
    cache[p] = [st.st_size, st.st_mtime_ns]
    rec = state.setdefault('chats', {}).get(p)
    if rec:
      rec['size'], rec['mtime_ns'] = st.st_size, st.st_mtime_ns
    res['redacted'].append((p, sorted(names)))
  return res

# ----------------------------------------------------------------- health watchdog
def app_file(cfg: dict, name: str) -> str:
  return os.path.join(cfg['app_dir'], name)

def save_json_private(path: str, obj: Any) -> None:
  d = os.path.dirname(path)
  os.makedirs(d, exist_ok=True)
  fd, tmp = tempfile.mkstemp(prefix='.sb-', suffix='.tmp', dir=d)
  try:
    with os.fdopen(fd, 'w', encoding='utf-8') as fh:
      json.dump(obj, fh, indent=1, sort_keys=True)
      fh.flush()
      os.fsync(fh.fileno())
    os.replace(tmp, path)
  except BaseException:
    try:
      os.unlink(tmp)
    except OSError:
      pass
    raise

def load_json(path: str, default: Any) -> Any:
  try:
    with open(path, encoding='utf-8') as fh:
      return json.load(fh)
  except (OSError, ValueError):
    return default

def write_health(cfg: dict, rec: dict) -> None:
  save_json_private(app_file(cfg, 'health.json'), rec)
  rows = ['# SecondBrain nightly health', '', 'Status: %s' % rec.get('status'), 'Started: %s' % rec.get('started', 'unknown'), 'Finished: %s' % rec.get('finished', 'unknown'), '']
  counts = rec.get('counts')
  rows += ['%s: %s' % (k, v) for k, v in sorted((counts or {}).items())] or ['Counts: unknown (run not finished).']
  rows += ['', 'Failures: %s' % ('; '.join(rec.get('failures', [])) or 'none'), '']
  with open(app_file(cfg, 'health.md'), 'w', encoding='utf-8') as fh:
    fh.write('\n'.join(rows))

def tz_mismatch(cfg: dict) -> str:
  local = dt.datetime.now().astimezone()
  conf = dt.datetime.now(cfg['tz'])
  if local.utcoffset() != conf.utcoffset():
    return 'computer clock zone (UTC%s) differs from config timezone %s; scheduled times follow the computer' % (local.strftime('%z'), cfg['timezone_name'])
  return ''

def notify(title: str, text: str) -> str:
  try:
    if sys.platform == 'darwin' and os.path.exists('/usr/bin/osascript'):
      r = subprocess.run(['/usr/bin/osascript', '-e', 'on run argv\n display notification (item 1 of argv) with title (item 2 of argv)\nend run', text, title], capture_output=True, timeout=10)
      return 'macOS notification exit %d' % r.returncode
    if os.name == 'nt':
      msg = shutil.which('msg')
      if msg:
        r = subprocess.run([msg, os.environ.get('USERNAME', '*'), '/TIME:600', '%s: %s' % (title, text)], capture_output=True, timeout=10)
        return 'msg exit %d' % r.returncode
      return 'no notifier on this Windows edition; see health.md'
    ns = shutil.which('notify-send')
    if ns:
      r = subprocess.run([ns, title, text], capture_output=True, timeout=10)
      return 'notify-send exit %d' % r.returncode
    return 'no notifier found; see health.md'
  except (OSError, subprocess.SubprocessError) as e:
    return 'notification failed: %s' % type(e).__name__

def check_health(cfg: dict, do_notify: bool) -> int:
  """Hourly watchdog. No discovery or intake. Flags a missed, failed or stuck run after the grace period."""
  h = cfg['health']
  now = dt.datetime.now(cfg['tz'])
  hh, mm = [int(x) for x in h['due_time'].split(':')]
  due = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
  while now < due + dt.timedelta(minutes=h['grace_minutes']):
    due -= dt.timedelta(days=1)
  r = load_json(app_file(cfg, 'health.json'), {})
  issue = ''
  when = None
  if r.get('started'):
    try:
      when = dt.datetime.fromisoformat(r['started'])
    except ValueError:
      issue = 'unreadable-health-record'
  if not issue:
    if r.get('status') == 'failed':
      issue = 'failed'
    elif r.get('status') == 'running' and when and now - when > dt.timedelta(hours=h['stale_hours']):
      issue = 'stuck-running'
    elif when is None or when < due:
      issue = 'missed'
    elif (r.get('counts') or {}).get('errors'):
      issue = 'finished-with-errors'
  tzn = tz_mismatch(cfg)
  result = {'checked': now.isoformat(timespec='seconds'), 'due': due.isoformat(timespec='seconds'), 'status': issue or 'on-track', 'run_status': r.get('status', 'never-run'), 'counts': r.get('counts'), 'timezone_note': tzn}
  save_json_private(app_file(cfg, 'watchdog.json'), result)
  old = load_json(app_file(cfg, 'alert-state.json'), {})
  fp = '%s:%s:%s' % (due.isoformat(), issue, r.get('run_id', r.get('started', '')))
  if issue and old.get('fingerprint') != fp:
    with open(app_file(cfg, 'alerts.jsonl'), 'a', encoding='utf-8') as fh:
      fh.write(json.dumps(result) + '\n')
    if do_notify:
      result['notification'] = notify('SecondBrain nightly', 'Nightly intake %s. See %s' % (issue, app_file(cfg, 'health.md')))
    if cfg['health'].get('wake_on_problem'):
      result['wake'] = wake_bot_on_problem(cfg, issue, result)
    save_json_private(app_file(cfg, 'alert-state.json'), {'fingerprint': fp, 'result': result})
  elif not issue and old.get('fingerprint'):
    save_json_private(app_file(cfg, 'alert-state.json'), {})
  print('HEALTH ' + json.dumps(result, sort_keys=True))
  return 1 if issue else 0

def _norm(path: str) -> str:
  return os.path.abspath(os.path.expanduser(path))

def under(path: str, root: str) -> bool:
  path = os.path.abspath(path)
  root = os.path.abspath(root)
  if path == root:
    return True
  prefix = root if root.endswith(os.sep) else root + os.sep
  return path.startswith(prefix)

def compile_rx(patterns: list[str]) -> list[re.Pattern[str]]:
  out: list[re.Pattern[str]] = []
  for p in patterns:
    try:
      out.append(re.compile(p, re.I))
    except re.error as e:
      raise ConfigError('invalid regex %r: %s' % (p, e))
  return out

def file_ext(name: str) -> str:
  if name.startswith('.') and name.count('.') == 1:
    return name[1:].lower()
  if '.' not in name:
    return ''
  return name.rsplit('.', 1)[-1].lower()

def local_now(tz: dt.tzinfo) -> dt.datetime:
  return dt.datetime.now(tz)

def format_mtime(ts: float, tz: dt.tzinfo) -> str:
  return dt.datetime.fromtimestamp(ts, tz).isoformat(timespec='seconds')

def format_date(when: dt.datetime) -> str:
  return when.strftime('%m/%d/%y')

def format_finished(when: dt.datetime) -> str:
  return when.strftime('%m/%d/%y %I:%M %p')

def format_raw_dir(when: dt.datetime) -> str:
  return when.strftime('%m-%d-%y')

def parse_finished(text: str, tz: dt.tzinfo) -> dt.datetime | None:
  for line in text.splitlines():
    raw = line.strip()
    if raw.lower().startswith('finished:'):
      value = raw.split(':', 1)[1].strip()
      for fmt in ('%m/%d/%y %I:%M %p', '%m/%d/%Y %I:%M %p'):
        try:
          naive = dt.datetime.strptime(value, fmt)
          return naive.replace(tzinfo=tz)
        except ValueError:
          continue
  return None

def parse_created(text: str) -> str | None:
  in_fm = False
  for line in text.splitlines():
    if line.strip() == '---':
      in_fm = not in_fm
      continue
    if line.strip().startswith('created:'):
      return line.split(':', 1)[1].strip()
  return None

def starter_header(kind: str, created: str) -> str:
  return '---\ntype: reference\ntags:\n  - secondbrain\ncreated: %s\n---\n' % created

def assert_write_ok(dest: str, vault: str) -> str:
  vault_lex = _norm(vault)
  dest_lex = _norm(dest)
  if not under(dest_lex, vault_lex):
    raise WriteDenied('lexical path is outside the vault: %s' % dest_lex)
  if os.name == 'nt':
    drive, tail = os.path.splitdrive(dest_lex)
    walk = drive + os.sep
    rest = [p for p in tail.split(os.sep) if p]
  else:
    walk = os.sep
    rest = [p for p in dest_lex.split(os.sep) if p]
  for comp in rest:
    nxt = os.path.join(walk, comp)
    if os.path.lexists(nxt) and os.path.islink(nxt):
      real = os.path.realpath(nxt)
      vault_real = os.path.realpath(vault_lex)
      if not under(real, vault_real):
        raise WriteDenied('symlink in write path escapes the vault: %s' % nxt)
      raise WriteDenied('refusing to write through a symlink: %s' % nxt)
    walk = nxt
  parent = os.path.dirname(dest_lex)
  probe = parent
  while probe and (not os.path.lexists(probe)):
    nxt = os.path.dirname(probe)
    if nxt == probe:
      break
    probe = nxt
  if probe and os.path.lexists(probe):
    vault_real = os.path.realpath(vault_lex)
    remaining = os.path.relpath(dest_lex, probe)
    would_be = os.path.abspath(os.path.join(os.path.realpath(probe), remaining))
    if not under(would_be, vault_real):
      raise WriteDenied('resolved write path escapes the vault: %s' % would_be)
  if os.path.lexists(dest_lex) and os.path.islink(dest_lex):
    raise WriteDenied('refusing to write through a symlink: %s' % dest_lex)
  return dest_lex

def safe_makedirs(path: str, vault: str) -> None:
  path = _norm(path)
  if os.name == 'nt':
    drive, tail = os.path.splitdrive(path)
    walk = drive + os.sep
    rest = [p for p in tail.split(os.sep) if p]
  else:
    walk = os.sep
    rest = [p for p in path.split(os.sep) if p]
  vault_lex = _norm(vault)
  for comp in rest:
    nxt = os.path.join(walk, comp)
    if os.path.lexists(nxt):
      if os.path.islink(nxt):
        raise WriteDenied('refusing to write through a symlink: %s' % nxt)
      if not os.path.isdir(nxt):
        raise WriteDenied('write path component is not a directory: %s' % nxt)
    else:
      if nxt != vault_lex and (not under(nxt, vault_lex)):
        raise WriteDenied('refusing to create a directory outside the vault: %s' % nxt)
      os.mkdir(nxt)
    walk = nxt

def atomic_write_text(path: str, text: str, vault: str) -> None:
  path = _norm(path)
  assert_write_ok(path, vault)
  parent = os.path.dirname(path)
  safe_makedirs(parent, vault)
  fd, tmp = tempfile.mkstemp(prefix='.sb-', suffix='.tmp', dir=parent)
  try:
    try:
      with os.fdopen(fd, 'w', encoding='utf-8') as fh:
        fd = -1
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    finally:
      if fd >= 0:
        os.close(fd)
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

def exclusive_copy(src: str, dest: str, vault: str, max_bytes: int) -> str:
  dest = _norm(dest)
  assert_write_ok(dest, vault)
  parent = os.path.dirname(dest)
  safe_makedirs(parent, vault)
  flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
  if hasattr(os, 'O_NOFOLLOW'):
    flags |= os.O_NOFOLLOW
  if hasattr(os, 'O_CLOEXEC'):
    flags |= os.O_CLOEXEC
  digest = hashlib.sha256()
  total = 0
  out_fd = os.open(dest, flags, 420)
  try:
    with os.fdopen(out_fd, 'wb') as out:
      out_fd = -1
      with open(src, 'rb') as inn:
        while True:
          chunk = inn.read(1024 * 1024)
          if not chunk:
            break
          total += len(chunk)
          if total > max_bytes:
            raise WriteDenied('file larger than max_doc_bytes (%d)' % max_bytes)
          digest.update(chunk)
          out.write(chunk)
      out.flush()
      os.fsync(out.fileno())
  except Exception:
    if out_fd >= 0:
      try:
        os.close(out_fd)
      except OSError:
        pass
    try:
      os.unlink(dest)
    except OSError:
      pass
    raise
  return digest.hexdigest()

def pick_dest(folder: str, basename: str) -> str:
  stem, ext = os.path.splitext(basename)
  n = 1
  while n < 10000:
    name = basename if n == 1 else '%s-%d%s' % (stem, n, ext)
    dest = os.path.join(folder, name)
    if not os.path.lexists(dest):
      return dest
    n += 1
  raise WriteDenied('too many name collisions for %s' % basename)

class RunLock:

  def __init__(self, path: str) -> None:
    self.path = path
    self.fd = -1

  def acquire(self) -> bool:
    parent = os.path.dirname(self.path)
    os.makedirs(parent, exist_ok=True)
    flags = os.O_RDWR | os.O_CREAT
    if hasattr(os, 'O_NOFOLLOW'):
      flags |= os.O_NOFOLLOW
    if hasattr(os, 'O_CLOEXEC'):
      flags |= os.O_CLOEXEC
    try:
      self.fd = os.open(self.path, flags, 384)
    except OSError as e:
      if e.errno in (errno.ELOOP, getattr(errno, 'ELOOP', -1)):
        raise WriteDenied('lock file is a symlink: %s' % self.path)
      raise
    st = os.fstat(self.fd)
    if not stat.S_ISREG(st.st_mode):
      os.close(self.fd)
      self.fd = -1
      raise WriteDenied('lock file is not a regular file')
    try:
      if os.name == 'nt':
        import msvcrt
        msvcrt.locking(self.fd, msvcrt.LK_NBLCK, 1)
      else:
        import fcntl
        fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, OSError):
      os.close(self.fd)
      self.fd = -1
      return False
    try:
      os.ftruncate(self.fd, 0)
      os.lseek(self.fd, 0, os.SEEK_SET)
      os.write(self.fd, ('%d\n' % os.getpid()).encode('ascii'))
    except OSError:
      pass
    return True

  def release(self) -> None:
    if self.fd < 0:
      return
    try:
      if os.name == 'nt':
        import msvcrt
        try:
          os.lseek(self.fd, 0, os.SEEK_SET)
          msvcrt.locking(self.fd, msvcrt.LK_UNLCK, 1)
        except OSError:
          pass
      else:
        import fcntl
        fcntl.flock(self.fd, fcntl.LOCK_UN)
    finally:
      try:
        os.close(self.fd)
      except OSError:
        pass
      self.fd = -1

def load_config(path: str) -> dict[str, Any]:
  try:
    raw = open(path, encoding='utf-8').read()
  except OSError as e:
    raise ConfigError('cannot read config %s: %s' % (path, e))
  try:
    data = json.loads(raw)
  except json.JSONDecodeError as e:
    raise ConfigError('config is not valid JSON: %s' % e)
  if not isinstance(data, dict):
    raise ConfigError('config must be a JSON object')
  vault = data.get('vault')
  if not vault or not isinstance(vault, str):
    raise ConfigError('config.vault must be a path string')
  tz_name = data.get('timezone') or 'UTC'
  try:
    from zoneinfo import ZoneInfo, available_timezones
  except ImportError:
    raise ConfigError('Python 3.9 or newer is required (zoneinfo is missing)')
  try:
    tz = ZoneInfo(tz_name)
  except Exception as e:
    if available_timezones():
      raise ConfigError('config.timezone is not a valid IANA timezone: %s' % e)
    tz = dt.datetime.now().astimezone().tzinfo
  sources = data.get('sources')
  if not isinstance(sources, list) or not sources:
    raise ConfigError('config.sources must be a non-empty list')
  cleaned = []
  for i, src in enumerate(sources):
    if not isinstance(src, dict) or not src.get('path'):
      raise ConfigError('sources[%d] must have a path' % i)
    rules = []
    for j, rule in enumerate(src.get('tool_rules') or []):
      if not isinstance(rule, dict) or not rule.get('match') or not rule.get('tool'):
        raise ConfigError('sources[%d].tool_rules[%d] needs a match pattern and a tool' % (i, j))
      try:
        rules.append((re.compile(str(rule['match'])), str(rule['tool'])))
      except re.error as e:
        raise ConfigError('sources[%d].tool_rules[%d].match is not a valid pattern: %s' % (i, j, e))
    cleaned.append({'name': str(src.get('name') or os.path.basename(src['path']) or 'source'), 'path': _norm(str(src['path'])), 'tool_rules': rules})
  extra_exclude = data.get('exclude_patterns') or []
  extra_private = data.get('private_name_patterns') or []
  if not isinstance(extra_exclude, list) or not isinstance(extra_private, list):
    raise ConfigError('exclude_patterns and private_name_patterns must be lists')
  max_files = int(data.get('max_files_per_run') or DEFAULT_MAX_FILES)
  if not 1 <= max_files <= 500:
    raise ConfigError('max_files_per_run must be between 1 and 500')
  max_depth = data.get('max_depth', DEFAULT_MAX_DEPTH)
  if max_depth is None:
    max_depth = 1000
  max_depth = int(max_depth)
  if max_depth < 0:
    raise ConfigError('max_depth must be >= 0')
  settle = int(data.get('settle_seconds') or 0)
  if settle < 0 or settle > 86400:
    raise ConfigError('settle_seconds must be between 0 and 86400')
  max_bytes = int(data.get('max_doc_bytes') or DEFAULT_MAX_BYTES)
  if max_bytes < 1:
    raise ConfigError('max_doc_bytes must be positive')
  doc_ext = set(DOC_EXT)
  if data.get('doc_extensions'):
    doc_ext |= {str(x).lower().lstrip('.') for x in data['doc_extensions']}
  app_dir = _norm(str(data.get('app_dir') or os.path.dirname(os.path.abspath(path))))
  for i, src in enumerate(sources):
    cleaned[i]['tool'] = str(src.get('tool') or '')
    if src.get('max_depth') is not None:
      cleaned[i]['max_depth'] = int(src['max_depth'])
  chat_sources = []
  for i, src in enumerate(data.get('chat_sources') or []):
    if not isinstance(src, dict) or not src.get('path') or src.get('format') not in CHAT_FORMATS:
      raise ConfigError('chat_sources[%d] needs a path and a format (%s)' % (i, ', '.join(CHAT_FORMATS)))
    chat_sources.append({'name': str(src.get('name') or src['format']), 'tool': str(src.get('tool') or src['format'].split('-')[0].title()), 'path': _norm(str(src['path'])), 'format': src['format'], 'include': src.get('include') or ''})
  policy = data.get('secret_policy') or 'redact'
  if policy not in ('redact', 'hold-back'):
    raise ConfigError('secret_policy must be redact or hold-back')
  projects = []
  for i, p in enumerate(data.get('projects') or []):
    if not isinstance(p, dict) or not p.get('name'):
      raise ConfigError('projects[%d] needs a name' % i)
    kws = [str(k) for k in p.get('keywords') or []]
    projects.append({'name': str(p['name']), 'folders': [_norm(str(f)) for f in p.get('folders') or []], 'tags': [str(t) for t in p.get('tags') or []], 'keyword_rx': [re.compile(r'(?<![A-Za-z0-9])%s(?![A-Za-z0-9])' % re.escape(k), re.I) for k in kws]})
  o = data.get('redact_originals') or {}
  if not isinstance(o, dict):
    raise ConfigError('redact_originals must be an object')
  originals = {'enabled': bool(o.get('enabled')), 'min_age_hours': float(o.get('min_age_hours', 24)), 'backup_dir': _norm(str(o.get('backup_dir') or os.path.join(app_dir, 'originals-backups'))), 'recipient_cert': _norm(str(o.get('recipient_cert') or os.path.join(app_dir, 'recipient-cert.pem'))), 'openssl': o.get('openssl') or ''}
  if originals['enabled'] and under(originals['backup_dir'], _norm(str(vault))):
    raise ConfigError('redact_originals.backup_dir must be outside the vault')
  originals['max_file_bytes'] = o.get('max_file_bytes', 4 * 1024 ** 3)
  if type(originals['max_file_bytes']) is not int or not 1024 ** 2 <= originals['max_file_bytes'] <= 8 * 1024 ** 3:
    raise ConfigError('redact_originals.max_file_bytes must be an integer between 1 MiB and 8 GiB')
  originals['max_line_bytes'] = o.get('max_line_bytes', 2 * 1024 ** 3)
  if type(originals['max_line_bytes']) is not int or not 4096 <= originals['max_line_bytes'] <= 4 * 1024 ** 3:
    raise ConfigError('redact_originals.max_line_bytes must be an integer between 4 KiB and 4 GiB')
  originals['file_timeout_s'] = o.get('file_timeout_s', 14400)
  if type(originals['file_timeout_s']) is not int or not 30 <= originals['file_timeout_s'] <= 14400:
    raise ConfigError('redact_originals.file_timeout_s must be an integer between 30 and 14400')
  originals['in_use_minutes'] = o.get('in_use_minutes', 30)
  if not isinstance(originals['in_use_minutes'], (int, float)) or isinstance(originals['in_use_minutes'], bool) or not 1 <= originals['in_use_minutes'] <= 24 * 60:
    raise ConfigError('redact_originals.in_use_minutes must be between 1 and 1440')
  w = data.get('wrapup') or {}
  wrapup = {'age_hours': float(w.get('age_hours', 48)), 'used_within_hours': int(w.get('used_within_hours', 24)), 'max_bytes': int(w.get('max_bytes', 1024 ** 3)), 'retired_title_prefixes': [str(x) for x in w.get('retired_title_prefixes', ['OLD-'])]}
  hc = data.get('health') or {}
  health = {'due_time': str(hc.get('due_time') or '23:00'), 'grace_minutes': int(hc.get('grace_minutes', 60)), 'stale_hours': float(hc.get('stale_hours', 1)), 'wake_config': str(hc.get('wake_config') or ''), 'wake_script': str(hc.get('wake_script') or ''), 'wake_on_problem': bool(hc.get('wake_on_problem', False))}
  if health['wake_config']:
    health['wake_config'] = _norm(health['wake_config'])
  if health['wake_script']:
    health['wake_script'] = _norm(health['wake_script'])
  if not re.fullmatch(r'\d{1,2}:\d{2}', health['due_time']):
    raise ConfigError('health.due_time must look like 23:00')
  backup_dir = data.get('vault_backup_dir') or ''
  extra = {'app_dir': app_dir, 'chat_sources': chat_sources, 'secret_policy': policy, 'projects': projects, 'originals': originals, 'wrapup': wrapup, 'health': health,
           'chat_settle_minutes': int(data.get('chat_settle_minutes', 10)), 'max_chat_pages': int(data.get('max_chat_pages_per_run', 75)),
           'max_chat_bytes': int(data.get('max_chat_bytes', 64 * 1024 ** 3)), 'page_empty_chats': bool(data.get('page_empty_chats', False)),
           'vault_backup_dir': _norm(str(backup_dir)) if backup_dir else '',
           'update_repo': str(data.get('update_repo') or '3Fold-Labs/secondbrain-bot'),
           'extra_private_patterns': [str(x) for x in (data.get('private_name_patterns') or [])]}
  return {**extra, 'vault': _norm(str(vault)), 'timezone_name': str(tz_name), 'tz': tz, 'sources': cleaned, 'exclude_rx': compile_rx(SKIP_NAME_RX + [str(x) for x in extra_exclude]), 'private_rx': compile_rx(PRIVATE_NAME_RX + [str(x) for x in extra_private]), 'max_files': max_files, 'max_depth': max_depth, 'settle_seconds': settle, 'max_bytes': max_bytes, 'doc_ext': doc_ext, 'path': path}

def read_text(path: str) -> str:
  try:
    with open(path, encoding='utf-8') as fh:
      return fh.read()
  except OSError:
    return ''

def parse_seen(text: str) -> list[dict[str, str]]:
  rows: list[dict[str, str]] = []
  for line in text.splitlines():
    stripped = line.strip()
    if not stripped or stripped == '---':
      continue
    if stripped.startswith('type:') or stripped.startswith('tags:') or stripped.startswith('created:'):
      continue
    if stripped.startswith('- ') and (not stripped.startswith('- /')) and (' | ' not in stripped):
      continue
    if stripped == SEEN_COLUMNS:
      continue
    if ' | ' not in stripped:
      continue
    parts = [p.strip() for p in stripped.split('|')]
    if len(parts) < 6:
      continue
    rows.append({'path': parts[0], 'size': parts[1], 'mtime': parts[2], 'status': parts[3], 'date': parts[4], 'detail': '|'.join(parts[5:]).strip(), 'raw': stripped})
  return rows

def latest_seen(rows: list[dict[str, str]]) -> dict[str, dict[str, str]]:
  out: dict[str, dict[str, str]] = {}
  for row in rows:
    out[row['path']] = row
  return out

def seen_line(path: str, size: int, mtime: str, status: str, date: str, detail: str) -> str:
  return '%s | %d | %s | %s | %s | %s' % (path, size, mtime, status, date, detail)

def classify(path: str, name: str, ext: str, cfg: dict[str, Any]) -> tuple[str, str]:
  lowered = name.lower()
  if lowered.endswith('.icloud'):
    return ('skip', 'icloud-placeholder')
  if lowered in SYSTEM_NAMES or name.startswith('._'):
    return ('ignore', 'system-file')
  haystack = path.replace('\\', '/')
  for rx in cfg['private_rx']:
    if rx.search(name) or rx.search(haystack):
      return ('private', 'private-looking (%s)' % rx.pattern)
  if ext in PRIVATE_EXT:
    return ('private', 'private-looking extension (.%s)' % ext)
  for rx in cfg['exclude_rx']:
    if rx.search(name) or rx.search(haystack):
      return ('skip', 'excluded (%s)' % rx.pattern)
  if ext in SKIP_EXT:
    return ('skip', 'skipped type (.%s)' % ext)
  if ext in cfg['doc_ext']:
    return ('copy', 'document')
  return ('skip', 'not a document')

def walk_source(src: dict[str, str], cfg: dict[str, Any], errors: list[str]) -> list[dict[str, Any]]:
  root = src['path']
  found: list[dict[str, Any]] = []
  vault = cfg['vault']
  if not os.path.isdir(root):
    errors.append('source missing: %s' % root)
    return found
  try:
    if os.path.islink(root):
      errors.append('source root is a symlink (skipped): %s' % root)
      return found
  except OSError as e:
    errors.append('cannot stat source %s: %s' % (root, e))
    return found

  def onerror(exc: OSError) -> None:
    errors.append('cannot read %s: %s' % (getattr(exc, 'filename', root), exc))
  max_depth = src.get('max_depth', cfg['max_depth'])
  for dirpath, dirnames, filenames in os.walk(root, followlinks=False, onerror=onerror):
    rel_dir = os.path.relpath(dirpath, root)
    depth = 0 if rel_dir == '.' else rel_dir.count(os.sep) + 1
    keep = []
    for d in dirnames:
      full = os.path.join(dirpath, d)
      if d in PRUNE_DIRS or d.startswith('.'):
        continue
      try:
        if os.path.islink(full):
          continue
        if os.path.isdir(os.path.join(full, '.obsidian')):
          continue
      except OSError:
        continue
      if depth >= max_depth or hard_excluded(full + '/') or any(under(full, c['path']) for c in cfg['chat_sources']):
        continue
      keep.append(d)
    dirnames[:] = keep
    if depth > max_depth:
      continue
    for name in filenames:
      path = os.path.join(dirpath, name)
      if under(path, vault) or any(under(path, c['path']) for c in cfg['chat_sources']):
        continue
      try:
        if os.path.islink(path):
          try:
            st = os.stat(path)
          except OSError as e:
            errors.append('cannot read symlink target %s: %s' % (path, e))
            continue
          if not stat.S_ISREG(st.st_mode):
            continue
          target = os.path.realpath(path)
          kind_path = path + ' ' + target
        else:
          st = os.lstat(path)
          if not stat.S_ISREG(st.st_mode):
            continue
          target = path
          kind_path = path
      except PermissionError as e:
        errors.append('permission denied: %s (%s)' % (path, e))
        continue
      except OSError as e:
        errors.append('cannot stat %s: %s' % (path, e))
        continue
      if cfg['settle_seconds'] and time.time() - st.st_mtime < cfg['settle_seconds']:
        continue
      ext = file_ext(name)
      hx = hard_excluded(path)
      kind, reason = ('skip', 'hard-excluded credential store (never opened)') if hx else classify(kind_path, name, ext, cfg)
      if kind == 'ignore':
        continue
      found.append({'src': src['name'], 'path': path, 'name': name, 'ext': ext, 'size': st.st_size, 'mtime': st.st_mtime, 'kind': kind, 'reason': reason, 'target': target, 'tool': tool_for_path(src, path)})
  return found

def missed_nights(last: dt.datetime | None, now: dt.datetime) -> int:
  if last is None:
    return 0
  delta = (now.date() - last.date()).days
  return max(0, delta - 1)

def ensure_seen_text(existing: str, created: str) -> str:
  if existing.strip():
    text = existing
    if not text.endswith('\n'):
      text += '\n'
    return text
  return starter_header('seen', created) + SEEN_COLUMNS + '\n'

def write_report(path: str, vault: str, body: str) -> None:
  atomic_write_text(path, body, vault)

def exclusive_write_bytes(dest: str, data: bytes, vault: str) -> None:
  dest = _norm(dest)
  assert_write_ok(dest, vault)
  safe_makedirs(os.path.dirname(dest), vault)
  flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_CLOEXEC', 0) | getattr(os, 'O_BINARY', 0)
  fd = os.open(dest, flags, 420)
  try:
    with os.fdopen(fd, 'wb') as out:
      fd = -1
      out.write(data)
      out.flush()
      os.fsync(out.fileno())
  except BaseException:
    if fd >= 0:
      os.close(fd)
    try:
      os.unlink(dest)
    except OSError:
      pass
    raise

def read_snapshot(path: str, max_bytes: int) -> bytes:
  with open(path, 'rb') as fh:
    st = os.fstat(fh.fileno())
    if st.st_size > max_bytes:
      raise WriteDenied('file larger than max_doc_bytes (%d)' % max_bytes)
    raw = fh.read(max_bytes + 1)
    st2 = os.fstat(fh.fileno())
  if len(raw) > max_bytes:
    raise WriteDenied('file larger than max_doc_bytes (%d)' % max_bytes)
  if (st.st_size, st.st_mtime_ns) != (st2.st_size, st2.st_mtime_ns) or len(raw) != st.st_size:
    raise ChangedWhileReading('changed while reading; next run retries')
  return raw

def md_cell(s: Any) -> str:
  return str(s).replace('|', '/').replace('\n', ' ')

def collect_chat_items(cfg: dict, state: dict, now: dt.datetime, last_dt: dt.datetime | None, errors: list) -> tuple:
  """(new_items, older_items, unchanged). Items are unscanned file records; exports expand later."""
  new_items, older_items, unchanged = [], [], 0
  settle = cfg['chat_settle_minutes'] * 60
  chats = state.get('chats', {})
  for src in cfg['chat_sources']:
    if under(src['path'], cfg['vault']):
      errors.append('chat folder sits inside the vault and was skipped: %s' % src['path'])
      continue
    for it in chat_files(src, errors):
      if time.time() - it['mtime'] < settle:
        continue
      rec = chats.get(it['path']) or state.get('exports', {}).get(it['path'])
      if rec and rec.get('size') == it['size'] and rec.get('mtime_ns') == it['mtime_ns']:
        unchanged += 1
        continue
      if last_dt is None or dt.datetime.fromtimestamp(it['mtime'], cfg['tz']) > last_dt or rec:
        new_items.append(it)
      else:
        older_items.append(it)
  return new_items, older_items, unchanged

def write_chat_page(cfg: dict, state: dict, it: dict, now: dt.datetime, run_id: str, report_rel: str) -> tuple:
  """(status, vault_rel). Updates the page this job wrote when its text above ## Related is unchanged since then;
  otherwise writes a new page, so the owner's edits are never overwritten."""
  vault = cfg['vault']
  pages = state.setdefault('pages', {})
  created = format_date(now)
  prev = it.get('prev_page')
  if prev:
    full = os.path.join(vault, prev)
    cur = read_text(full)
    if cur:
      top, rel_part = split_related(cur)
      if pages.get(prev) == text_sha(top):
        m = re.search(r'^created: (.+)$', cur, re.M)
        new = render_chat_page(it, m.group(1).strip() if m else created, run_id, report_rel, updated=created)
        ntop, _ = split_related(new)
        atomic_write_text(full, ntop + (rel_part or split_related(new)[1]), vault)
        pages[prev] = text_sha(ntop)
        return 'updated', prev
  base = '%s chat - %s (%s)' % (page_slug(it['src']['tool'], 30), page_slug(redact(it['title']), 80), now.strftime('%m-%d-%Y'))
  if prev:
    base = base[:-1] + ' updated)'
  folder = os.path.join(vault, 'wiki', 'sources')
  dest = pick_dest(folder, base + '.md')
  text = render_chat_page(it, created, run_id, report_rel)
  exclusive_write_bytes(dest, text.encode('utf-8'), vault)
  rel = os.path.relpath(dest, vault).replace('\\', '/')
  pages[rel] = text_sha(split_related(text)[0])
  return ('new page (chat grew, earlier page was edited)' if prev else 'new page'), rel

def run(cfg: dict[str, Any], check: bool, backlog: bool, max_files: int | None) -> dict[str, Any]:
  vault = cfg['vault']
  tz = cfg['tz']
  now = local_now(tz)
  run_id = now.strftime('%Y%m%dT%H%M%S')
  cap = max_files if max_files is not None else cfg['max_files']
  last_path = os.path.join(vault, 'wiki', '_system', 'last-run.md')
  seen_path = os.path.join(vault, 'wiki', '_system', 'seen.md')
  nightly_dir = os.path.join(vault, 'wiki', '_system', 'nightly')
  state_path = app_file(cfg, 'secondbrain_state.json')
  state = load_json(state_path, {})
  for k in ('chats', 'exports', 'pages', 'sha_index', 'originals_clean'):
    state.setdefault(k, {})
  prev_health = load_json(app_file(cfg, 'health.json'), {})
  resumed = (not check) and prev_health.get('status') == 'running'
  if not check:
    write_health(cfg, {'status': 'running', 'started': now.isoformat(timespec='seconds'), 'run_id': run_id, 'version': VERSION, 'resumed_from': prev_health.get('run_id') if resumed else ''})
  def save_state() -> None:
    if not check:
      save_json_private(state_path, state)
  last_text = read_text(last_path)
  last_dt = parse_finished(last_text, tz) if last_text else None
  created = parse_created(last_text) or format_date(now)
  seen_text = read_text(seen_path)
  seen_map = latest_seen(parse_seen(seen_text))
  errors: list[str] = []
  candidates: list[dict[str, Any]] = []
  for src in cfg['sources']:
    if under(src['path'], vault):
      errors.append('source sits inside the vault and was skipped: %s' % src['path'])
      continue
    candidates.extend(walk_source(src, cfg, errors))
  def is_seen(item: dict[str, Any]) -> bool:
    row = seen_map.get(item['path'])
    return bool(row) and row['size'] == str(item['size']) and row['mtime'] == format_mtime(item['mtime'], tz)
  new_items: list[dict[str, Any]] = []
  older_items: list[dict[str, Any]] = []
  unchanged = 0
  for item in candidates:
    if is_seen(item):
      unchanged += 1
    elif last_dt is None or dt.datetime.fromtimestamp(item['mtime'], tz) > last_dt:
      new_items.append(item)
    else:
      older_items.append(item)
  nights = missed_nights(last_dt, now)
  include_older = backlog or nights >= 1
  queue = list(new_items) + (older_items if include_older else [])
  queue.sort(key=lambda it: it['mtime'], reverse=True)
  work, leftover = queue[:cap], queue[cap:]
  backlog_remaining = len(leftover) + (0 if include_older else len(older_items))
  copied: list = []
  private: list = []
  skipped: list = []
  masked: list = []
  dupes: list = []
  rows: list = []
  run_shas: dict = {}
  new_seen_lines: list[str] = []
  raw_folder = os.path.join(vault, 'raw', format_raw_dir(now))
  handled_date = format_date(now)
  for item in work:
    mtime_s = format_mtime(item['mtime'], tz)
    if item['kind'] == 'private':
      private.append(item)
      new_seen_lines.append(seen_line(item['path'], item['size'], mtime_s, 'held-back', handled_date, 'private'))
      continue
    if item['kind'] == 'skip':
      skipped.append(item)
      new_seen_lines.append(seen_line(item['path'], item['size'], mtime_s, 'skipped', handled_date, item['reason']))
      continue
    try:
      raw = read_snapshot(item['target'], cfg['max_bytes'])
    except ChangedWhileReading as e:
      errors.append('%s: %s' % (item['path'], e))
      continue
    except (WriteDenied, OSError) as e:
      skipped.append({**item, 'reason': str(e)[:120]})
      new_seen_lines.append(seen_line(item['path'], item['size'], mtime_s, 'skipped', handled_date, str(e)[:120]))
      continue
    kind, hits, text, note = scan_document(item['ext'], raw)
    reason = ''
    if kind == 'unscannable':
      reason = 'could not be scanned for secrets (%s)' % note
    elif hits and (cfg['secret_policy'] == 'hold-back' or kind != 'text'):
      reason = 'secret pattern found (%s)' % ', '.join(sorted(hits))
    elif hits:
      clean, _names = redact_text(text)
      if clean is None:
        reason = 'secret pattern found and could not be masked cleanly (%s)' % ', '.join(sorted(hits))
      else:
        raw = clean.encode('utf-8')
    if reason:
      private.append({**item, 'reason': reason})
      new_seen_lines.append(seen_line(item['path'], item['size'], mtime_s, 'held-back', handled_date, reason))
      continue
    sha = hashlib.sha256(raw).hexdigest()
    project, basis = assign_project(cfg, [item['path']], [], item['name'] + '\n' + (text or ''))
    tool = item.get('tool') or DEFAULT_TOOL
    prior = state['sha_index'].get(sha) or run_shas.get(sha)
    if prior and (os.path.exists(os.path.join(vault, prior)) or sha in run_shas):
      dupes.append({**item, 'dest': prior})
      new_seen_lines.append(seen_line(item['path'], item['size'], mtime_s, 'duplicate', handled_date, prior))
      rows.append((item['path'], item['src'], tool, project, 'duplicate', prior))
      continue
    dest = pick_dest(raw_folder, item['name']) if os.path.isdir(raw_folder) else os.path.join(raw_folder, item['name'])
    dest_rel = os.path.relpath(dest, vault).replace('\\', '/')
    status = 'masked' if hits else 'copied'
    run_shas[sha] = dest_rel
    if not check:
      try:
        dest = pick_dest(raw_folder, item['name'])
        exclusive_write_bytes(dest, raw, vault)
        dest_rel = os.path.relpath(dest, vault).replace('\\', '/')
        state['sha_index'][sha] = dest_rel
        save_state()
      except (WriteDenied, OSError) as e:
        errors.append('%s: %s' % (item['path'], e))
        continue
    rec = {**item, 'dest': dest_rel, 'sha256': '' if check else sha, 'project': project, 'tool': tool, 'patterns': sorted(hits)}
    copied.append(rec)
    if hits:
      masked.append(rec)
    new_seen_lines.append(seen_line(item['path'], item['size'], mtime_s, status, handled_date, dest_rel + (' masked: ' + ', '.join(sorted(hits)) if hits else '')))
    rows.append((item['path'], item['src'], tool, project, status, dest_rel))
  # ---- AI chats
  chat_new, chat_older, chat_unchanged = collect_chat_items(cfg, state, now, last_dt, errors)
  chat_queue = chat_new + (chat_older if include_older else [])
  chat_queue.sort(key=lambda it: it['mtime'], reverse=True)
  chat_backlog = max(0, len(chat_queue) - cfg['max_chat_pages']) + (0 if include_older else len(chat_older))
  report_name = now.strftime('%Y-%m-%d')
  report_path = os.path.join(nightly_dir, report_name + '.md')
  if not check and os.path.lexists(report_path):
    report_name = now.strftime('%Y-%m-%d-%H%M')
    report_path = os.path.join(nightly_dir, report_name + '.md')
    extra = 2
    while os.path.lexists(report_path) and extra < 1000:
      report_path = os.path.join(nightly_dir, '%s-%d.md' % (report_name, extra))
      extra += 1
  report_rel = os.path.relpath(report_path, vault).replace('\\', '/')
  chat_done: list = []
  chat_skipped: list = []
  pages_left = cfg['max_chat_pages']
  titles_cache: dict = {}
  for it in chat_queue:
    if pages_left <= 0:
      break
    src = it['src']
    convs = []
    try:
      if src['format'] in EXPORT_FORMATS:
        for c in scan_export(it['path'], src['format'], cfg['max_chat_bytes']):
          old = state['chats'].get(c['key'])
          if old and old.get('version') == c['version']:
            continue
          convs.append({**c, 'path': it['path'], 'old': old})
      elif src['format'] in MARKDOWN_FORMATS:
        c = scan_markdown_chat(it['path'], cfg['max_chat_bytes'])
        old = state['chats'].get(c['key'])
        if old and old.get('sha') == c['sha']:
          continue
        convs.append({**c, 'old': old})
      else:
        sha, S, hits, st = scan_transcript(it['path'], src['format'], cfg['max_chat_bytes'])
        old = state['chats'].get(it['path'])
        if old and old.get('sha') == sha:
          old['size'], old['mtime_ns'] = st.st_size, st.st_mtime_ns
          continue
        convs.append({'key': it['path'], 'version': '', 'S': S, 'hits': hits, 'sha': sha, 'size': st.st_size, 'path': it['path'], 'old': old, 'mtime_ns': st.st_mtime_ns})
    except (OSError, ValueError, ChangedWhileReading) as e:
      chat_skipped.append((it['path'], 'not read: %s' % str(e)[:100]))
      continue
    if src['format'] == 'codex' and src['path'] not in titles_cache:
      titles_cache[src['path']] = codex_titles(src['path'])
    for c in convs:
      S = c['S']
      title = title_for(S, c['path'], titles_cache.get(src['path'], {}))
      rec = {'size': c['size'], 'mtime_ns': c.get('mtime_ns', it['mtime_ns']), 'sha': c['sha'], 'version': c['version'], 'title': title, 'tool': src['tool'], 'page': (c['old'] or {}).get('page', '')}
      if S['first_ts']:
        try:
          rec['started'] = dt.datetime.fromisoformat(str(S['first_ts']).replace('Z', '+00:00')).timestamp()
        except ValueError:
          pass
      if (S['n_user'] == 0 or S['reviewer']) and not cfg['page_empty_chats']:
        chat_skipped.append((c['key'], 'automated review run' if S['reviewer'] else 'no messages from the owner'))
        state['chats'][c['key']] = rec
        continue
      paths = [S['cwd'] or '', c['path']] + list(S['files'])
      project, basis = assign_project(cfg, paths, [], title + '\n' + '\n'.join(S['asks']))
      disp = c['key'] if '#' in c['key'] else c['path']
      page_item = {'S': S, 'src': src, 'title': title, 'hits': c['hits'], 'sha': c['sha'], 'size': c['size'], 'display_path': disp, 'project': project, 'project_basis': basis, 'prev_page': rec['page']}
      if check:
        status, rel = ('would update' if rec['page'] else 'would write'), rec['page'] or 'wiki/sources/(new page)'
      else:
        try:
          status, rel = write_chat_page(cfg, state, page_item, now, run_id, report_rel)
        except (WriteDenied, OSError) as e:
          errors.append('%s: %s' % (c['key'], e))
          continue
        rec['page'] = rel
        state['chats'][c['key']] = rec
        save_state()
      pages_left -= 1
      chat_done.append({'key': disp, 'tool': src['tool'], 'project': project, 'status': status, 'page': rel, 'patterns': sorted(c['hits']), 'title': title})
      rows.append((disp, src['name'], src['tool'], project, 'chat ' + status, rel))
    if src['format'] in EXPORT_FORMATS and not check:
      state['exports'][it['path']] = {'size': it['size'], 'mtime_ns': it['mtime_ns']}
  originals = redact_originals(cfg, state, check, now)
  wrap = chats_to_wrap_up(cfg, state, now)
  # ---- report
  lines = [starter_header('nightly', handled_date).rstrip('\n'), 'generator: %s' % GENERATOR, 'version: %s' % VERSION, 'run_id: %s' % run_id, 'timezone: %s' % cfg['timezone_name'], 'finished: %s' % format_finished(local_now(tz)), 'kind: nightly', '', '# Nightly intake %s' % report_name, '']
  if resumed:
    lines += ['Resumed after an interrupted run (previous run_id %s). Files already copied were left in place and not recopied.' % (prev_health.get('run_id') or 'unknown'), '']
  if nights >= 1:
    lines += ['Caught up on %d missed nights.' % nights, '']
  if check:
    lines += ['Mode: check (no files written).', '']
  tzn = tz_mismatch(cfg)
  if tzn:
    lines += ['Warning: %s.' % tzn, '']
  lines += ['Copied: %d. Private: %d. Skipped: %d. Unchanged: %d. Errors: %d. Backlog remaining: %d.' % (len(copied), len(private), len(skipped), unchanged, len(errors), backlog_remaining),
            'Masked: %d. Duplicates: %d. Chats summarized: %d. Chats skipped: %d. Chats unchanged: %d. Chat backlog: %d. Originals masked: %d. Chats to wrap up: %d.' % (len(masked), len(dupes), len(chat_done), len(chat_skipped), chat_unchanged, chat_backlog, len(originals['redacted']), len(wrap)), '']
  def section(title: str, items: list) -> None:
    lines.extend(['## ' + title, ''] + (items or ['- none']) + [''])
  section('Copied', ['- `%s` -> `%s` (%d bytes%s)' % (it['path'], it['dest'], it['size'], ' sha256:%s' % it['sha256'] if it.get('sha256') else '') for it in copied])
  section('Masked secrets', ['- `%s` -> `%s`: %s' % (it['path'], it['dest'], ', '.join(it['patterns'])) for it in masked])
  section('Private', ['- `%s` (%d bytes, %s)' % (it['path'], it['size'], it['reason']) for it in private])
  section('Skipped', ['- `%s` (%s)' % (it['path'], it['reason']) for it in skipped])
  section('Duplicates', ['- `%s` is the same as `%s`' % (it['path'], it['dest']) for it in dupes])
  section('Chats', ['- %s: %s -> `%s` (%s%s)' % (c['tool'], c['title'], c['page'], c['status'], '; masked: ' + ', '.join(c['patterns']) if c['patterns'] else '') for c in chat_done] + ['- skipped `%s`: %s' % (p, w) for p, w in chat_skipped])
  orig = []
  if not originals['enabled']:
    orig.append('- step is %s' % originals['note'])
  else:
    orig.append('- Scanned %d finished chat(s); %d already clean; %d with secrets; %d masked; %d skipped; %d error(s).%s' % (originals['scanned'], originals['cached_clean'], len(originals['hits']), len(originals['redacted']), len(originals['skipped']), len(originals['errors']), (' Encrypted backup: `%s`.' % originals['backup']) if originals['backup'] else ''))
    if originals['note']:
      orig.append('- Note: %s.' % originals['note'])
    if check:
      orig += ['- would mask `%s`: %s' % (p, ', '.join(h)) for p, h in originals['hits']]
    if originals.get('open_handles'):
      orig.append('- %d finished original(s) had an open handle; open handles are not a skip reason.' % originals['open_handles'])
    times = dict(originals.get('elapsed') or [])
    for p, h in originals['redacted']:
      extra = ' (%.2fs)' % times[p] if p in times else ''
      orig.append('- masked `%s`: %s%s' % (p, ', '.join(h), extra))
    need = []
    for key in ('skipped_too_large', 'skipped_in_use', 'skipped_timed_out'):
      for item in originals.get(key) or []:
        if item not in need:
          need.append(item)
    if need:
      orig += ['', '### Skipped, needs the owner', '',
               'These chat originals were left untouched (over the size cap, modified inside the in-use window, or timed out).']
      orig += ['- `%s`: %s' % (p, w) for p, w in need]
    orig += ['- skipped `%s`: %s' % (p, w) for p, w in originals['skipped'] if (p, w) not in need]
    orig += ['- ERROR `%s`: %s' % (p, w) for p, w in originals['errors']]
  section('Chat originals masked in place', orig)
  section('Chats to wrap up', ['- %s: %s (%s), `%s`, last used %s' % (w['tool'], w['title'], w['reason'], w['path'], w['last_used']) for w in wrap])
  section('Items', (['| item | source | tool | project | status | vault path |', '| --- | --- | --- | --- | --- | --- |'] + ['| %s |' % ' | '.join(md_cell(x) for x in r) for r in rows]) if rows else [])
  errors += ['%s: %s' % (p, w) for p, w in originals['errors']]
  section('Errors', ['- %s' % e for e in errors])
  lines += ['## Backlog remaining', '', str(backlog_remaining), '']
  body = '\n'.join(lines)
  counts = {'copied': len(copied), 'masked': len(masked), 'private': len(private), 'skipped': len(skipped), 'duplicates': len(dupes), 'chats': len(chat_done), 'chats_skipped': len(chat_skipped), 'originals_masked': len(originals['redacted']), 'wrapup': len(wrap), 'errors': len(errors), 'backlog': backlog_remaining + chat_backlog}
  if not check:
    write_report(report_path, vault, body)
    write_report(os.path.join(nightly_dir, 'latest.md'), vault, body)
    seen_out = ensure_seen_text(seen_text, created)
    if new_seen_lines:
      atomic_write_text(seen_path, seen_out + '\n'.join(new_seen_lines) + '\n', vault)
    if not leftover and chat_backlog == 0:
      last_out = '---\ntype: reference\ntags:\n  - secondbrain\ncreated: %s\n---\nfinished: %s\ntimezone: %s\nkind: nightly\n' % (created, format_finished(now), cfg['timezone_name'])
      atomic_write_text(last_path, last_out, vault)
    save_state()
    fin = local_now(tz).isoformat(timespec='seconds')
    write_health(cfg, {'status': 'success', 'started': now.isoformat(timespec='seconds'), 'finished': fin, 'run_id': run_id, 'version': VERSION, 'counts': counts, 'report': os.path.relpath(report_path, vault).replace('\\', '/'), 'failures': errors[:20]})
    with open(app_file(cfg, 'run-log.jsonl'), 'a', encoding='utf-8') as fh:
      fh.write(json.dumps({'run_id': run_id, 'finished': fin, 'counts': counts, 'wrapup': wrap, 'originals_backup': originals['backup']}) + '\n')
    write_run_manifest(cfg, vault, now, run_id, report_rel, last_text, seen_text, new_seen_lines, copied, chat_done, counts, resumed)
  return {'copied': copied, 'private': private, 'skipped': skipped, 'errors': errors, 'unchanged': unchanged, 'backlog': backlog_remaining, 'nights': nights, 'report': body, 'report_path': report_path if not check else '', 'wrote': not check, 'counts': counts, 'wrapup': wrap, 'resumed': resumed}


def manifest_dir(vault: str) -> str:
  return os.path.join(vault, 'wiki', '_system', 'nightly', 'manifests')

def write_run_manifest(cfg: dict, vault: str, now: dt.datetime, run_id: str, report_rel: str, last_text: str, seen_text: str, new_seen_lines: list, copied: list, chat_done: list, counts: dict, resumed: bool) -> str:
  folder = manifest_dir(vault)
  safe_makedirs(folder, vault)
  name = now.strftime('%Y-%m-%d-%H%M%S') + '.json'
  path = os.path.join(folder, name)
  extra = 2
  while os.path.lexists(path) and extra < 1000:
    path = os.path.join(folder, now.strftime('%Y-%m-%d-%H%M%S') + '-%d.json' % extra)
    extra += 1
  new_pages = [c for c in chat_done if str(c.get('status') or '').startswith('new page') and not str(c.get('status')).startswith('would')]
  updated_pages = [c for c in chat_done if 'update' in str(c.get('status') or '')]
  rec = {
    'generator': GENERATOR,
    'version': VERSION,
    'run_id': run_id,
    'finished': format_finished(now),
    'report': report_rel,
    'resumed': resumed,
    'counts': counts,
    'last_run_before': last_text,
    'seen_before': seen_text,
    'seen_lines_added': list(new_seen_lines),
    'copied': [{'path': it['path'], 'dest': it['dest'], 'sha256': it.get('sha256', ''), 'size': it['size']} for it in copied],
    'chat_pages_new': [{'page': c['page'], 'key': c['key'], 'title': c.get('title', '')} for c in new_pages],
    'chat_pages_updated': [{'page': c['page'], 'key': c['key'], 'title': c.get('title', '')} for c in updated_pages],
  }
  atomic_write_text(path, json.dumps(rec, indent=1), vault)
  return os.path.relpath(path, vault).replace('\\', '/')

def latest_manifest(vault: str) -> tuple[str, dict] | tuple[None, None]:
  folder = manifest_dir(vault)
  if not os.path.isdir(folder):
    return None, None
  names = sorted(n for n in os.listdir(folder) if n.endswith('.json') and not n.endswith('.undone.json'))
  if not names:
    return None, None
  path = os.path.join(folder, names[-1])
  try:
    rec = json.loads(read_text(path))
  except ValueError:
    return path, None
  if not isinstance(rec, dict):
    return path, None
  return path, rec

def undo_last_run(cfg: dict, check: bool) -> int:
  """Reverse vault-side artifacts from the last intake run. Never touches outside originals."""
  vault = cfg['vault']
  path, rec = latest_manifest(vault)
  if not path or rec is None:
    print('UNDO ERROR: no run manifest found')
    return 1
  if rec.get('undone'):
    print('UNDO ERROR: last manifest was already undone: %s' % path)
    return 1
  planned = []
  errors = []
  for it in rec.get('copied') or []:
    dest = it.get('dest') or ''
    full = os.path.join(vault, dest) if dest and not os.path.isabs(dest) else dest
    if dest and under(full, os.path.join(vault, 'raw')):
      planned.append(('remove copy', dest))
    else:
      errors.append('refusing to touch path outside raw/: %s' % dest)
  for c in rec.get('chat_pages_new') or []:
    page = c.get('page') or ''
    full = os.path.join(vault, page) if page and not os.path.isabs(page) else page
    if page and under(full, os.path.join(vault, 'wiki', 'sources')):
      planned.append(('remove new chat page', page))
    else:
      errors.append('refusing to touch chat page outside wiki/sources/: %s' % page)
  if rec.get('seen_before') is not None:
    planned.append(('restore seen.md', 'wiki/_system/seen.md'))
  if rec.get('last_run_before') is not None:
    planned.append(('restore last-run.md', 'wiki/_system/last-run.md'))
  updated = rec.get('chat_pages_updated') or []
  if updated:
    planned.append(('leave updated chat pages (content not restored)', ', '.join(c.get('page', '') for c in updated)))
  print('UNDO %s %s' % ('PLAN' if check else 'APPLY', path))
  for action, target in planned:
    print('- %s: %s' % (action, target))
  for e in errors:
    print('UNDO ERROR: %s' % e)
  if check:
    return 1 if errors else 0
  if errors:
    return 1
  for it in rec.get('copied') or []:
    dest = it.get('dest') or ''
    full = os.path.join(vault, dest)
    try:
      if os.path.isfile(full) and not os.path.islink(full):
        os.remove(full)
    except OSError as e:
      print('UNDO ERROR: could not remove %s: %s' % (dest, e))
      return 1
  for c in rec.get('chat_pages_new') or []:
    page = c.get('page') or ''
    full = os.path.join(vault, page)
    try:
      if os.path.isfile(full) and not os.path.islink(full):
        os.remove(full)
    except OSError as e:
      print('UNDO ERROR: could not remove %s: %s' % (page, e))
      return 1
  seen_path = os.path.join(vault, 'wiki', '_system', 'seen.md')
  last_path = os.path.join(vault, 'wiki', '_system', 'last-run.md')
  atomic_write_text(seen_path, rec.get('seen_before') or '', vault)
  if rec.get('last_run_before'):
    atomic_write_text(last_path, rec['last_run_before'], vault)
  rec['undone'] = True
  rec['undone_at'] = format_finished(local_now(cfg['tz']))
  atomic_write_text(path, json.dumps(rec, indent=1), vault)
  print('UNDO OK run_id=%s' % rec.get('run_id'))
  return 0

def print_status(cfg: dict) -> int:
  """Local status only. Writes nothing. Costs no AI usage."""
  vault = cfg['vault']
  health = load_json(app_file(cfg, 'health.json'), {})
  watchdog = load_json(app_file(cfg, 'watchdog.json'), {})
  last = read_text(os.path.join(vault, 'wiki', '_system', 'last-run.md'))
  latest = read_text(os.path.join(vault, 'wiki', '_system', 'nightly', 'latest.md'))
  counts = health.get('counts') or {}
  print('STATUS')
  print('script_version: %s' % VERSION)
  print('run_status: %s' % (health.get('status') or 'never-run'))
  print('run_id: %s' % (health.get('run_id') or ''))
  print('started: %s' % (health.get('started') or ''))
  print('finished: %s' % (health.get('finished') or ''))
  print('errors: %s' % (counts.get('errors') if counts else (len(health.get('failures') or []) or 0)))
  print('backlog: %s' % (counts.get('backlog') if counts else ''))
  print('copied: %s' % (counts.get('copied') if counts else ''))
  print('private: %s' % (counts.get('private') if counts else ''))
  print('watchdog: %s' % (watchdog.get('status') or 'not-checked'))
  print('watchdog_checked: %s' % (watchdog.get('checked') or ''))
  fin = ''
  for line in last.splitlines():
    if line.strip().lower().startswith('finished:'):
      fin = line.split(':', 1)[1].strip()
  print('last_run_finished: %s' % fin)
  if latest:
    for line in latest.splitlines():
      if line.startswith('Caught up') or line.startswith('Resumed') or line.startswith('Copied:'):
        print('report: %s' % line)
        break
  return 0 if health.get('status') in ('success', '', None, 'never-run') and (watchdog.get('status') in ('on-track', None, '')) else 1

def backup_vault(cfg: dict, check: bool) -> int:
  dest_root = cfg.get('vault_backup_dir') or os.path.join(os.path.expanduser('~'), 'SecondBrain-backups')
  vault = cfg['vault']
  if under(dest_root, vault):
    print('BACKUP ERROR: vault_backup_dir must be outside the vault')
    return 1
  stamp = local_now(cfg['tz']).strftime('%Y-%m-%d-%H%M%S')
  dest = os.path.join(dest_root, stamp)
  if check:
    print('BACKUP PLAN %s -> %s' % (vault, dest))
    return 0
  os.makedirs(dest_root, exist_ok=True)
  def ignore(dirpath: str, names: list[str]) -> list[str]:
    skip = []
    for n in names:
      if n in ('.trash', '.git', '.DS_Store') or n.endswith('.tmp'):
        skip.append(n)
    return skip
  try:
    shutil.copytree(vault, dest, ignore=ignore, symlinks=False)
  except OSError as e:
    print('BACKUP ERROR: %s' % e)
    return 1
  print('BACKUP OK %s' % dest)
  return 0

def list_unused_attachments(cfg: dict, check: bool) -> int:
  vault = cfg['vault']
  attach = ''
  app = os.path.join(vault, '.obsidian', 'app.json')
  try:
    data = json.loads(read_text(app) or '{}')
    attach = str(data.get('attachmentFolderPath') or '')
  except ValueError:
    attach = ''
  candidates = []
  if attach and attach not in ('.', './'):
    folder = attach if os.path.isabs(attach) else os.path.join(vault, attach)
    if os.path.isdir(folder):
      candidates.append(folder)
  for name in ('attachments', 'Attachments', 'assets', 'Assets', 'files'):
    folder = os.path.join(vault, name)
    if os.path.isdir(folder) and folder not in candidates:
      candidates.append(folder)
  if not candidates:
    print('UNUSED ATTACHMENTS: no attachments folder found')
    return 0
  notes = []
  for root, dirs, files in os.walk(vault):
    dirs[:] = [d for d in dirs if d not in ('.obsidian', '.trash', '.git', 'raw') and not d.startswith('.')]
    if os.path.abspath(root) == os.path.abspath(os.path.join(vault, 'wiki', '_system')):
      continue
    for fn in files:
      if fn.lower().endswith(('.md', '.markdown', '.canvas')):
        notes.append(os.path.join(root, fn))
  blob = []
  for n in notes:
    try:
      blob.append(read_text(n))
    except OSError:
      continue
  hay = '\n'.join(blob)
  unused = []
  for folder in candidates:
    for root, dirs, files in os.walk(folder):
      dirs[:] = [d for d in dirs if not d.startswith('.')]
      for fn in files:
        if fn.startswith('.'):
          continue
        rel = os.path.relpath(os.path.join(root, fn), vault).replace('\\', '/')
        if fn in hay or rel in hay or os.path.splitext(fn)[0] in hay:
          continue
        unused.append(rel)
  unused.sort()
  print('UNUSED ATTACHMENTS: %d' % len(unused))
  for rel in unused:
    print('- %s' % rel)
  if not check:
    lines = [starter_header('reference', format_date(local_now(cfg['tz']))), 'kind: unused-attachments', '', '# Unused attachments', '', 'Listed only. Nothing was deleted.', '']
    lines += ['- `%s`' % rel for rel in unused] or ['- none']
    atomic_write_text(os.path.join(vault, 'wiki', '_system', 'unused-attachments.md'), '\n'.join(lines) + '\n', vault)
  return 0

def print_private_list(cfg: dict) -> int:
  vault = cfg['vault']
  pref = read_text(os.path.join(vault, 'wiki', '_system', 'preferences.md'))
  custom = read_text(os.path.join(vault, 'wiki', '_system', 'private-paths.md'))
  print('PRIVATE LIST')
  mode = 'redact'
  for line in pref.splitlines():
    if line.strip().startswith('private_files:'):
      mode = line.split(':', 1)[1].strip()
  print('mode: %s' % mode)
  extras = cfg.get('extra_private_patterns') or []
  print('extra_name_patterns: %s' % (', '.join(extras) if extras else '(none)'))
  held = []
  for row in parse_seen(read_text(os.path.join(vault, 'wiki', '_system', 'seen.md'))):
    if row.get('status') == 'held-back':
      held.append(row.get('path', ''))
  print('held_back: %d' % len(held))
  for path in held:
    print('- %s' % path)
  if custom.strip():
    print('private-paths.md:')
    print(custom.rstrip())
  else:
    print('private-paths.md: (missing; the bot can create this list when the owner names files to keep private)')
  return 0

def check_for_update(cfg: dict) -> int:
  """Compare this script version to tags on the public GitHub repo. Writes nothing."""
  import urllib.error
  import urllib.request
  repo = cfg.get('update_repo') or '3Fold-Labs/secondbrain-bot'
  url = 'https://api.github.com/repos/%s/tags?per_page=10' % repo
  req = urllib.request.Request(url, headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'secondbrain-nightly'})
  try:
    with urllib.request.urlopen(req, timeout=20) as r:
      data = json.loads(r.read().decode('utf-8'))
  except urllib.error.HTTPError as e:
    if e.code in (404, 403, 401):
      print('UPDATE: could not read tags (GitHub refused the request). HTTP %s' % e.code)
      return 0
    print('UPDATE ERROR: HTTP %s' % e.code)
    return 1
  except (OSError, ValueError) as e:
    print('UPDATE ERROR: %s' % type(e).__name__)
    return 1
  names = [str(t.get('name') or '') for t in data if isinstance(t, dict)]
  current = 'v' + VERSION
  print('UPDATE current=%s' % current)
  if not names:
    print('UPDATE: no tags found')
    return 0
  print('UPDATE latest=%s' % names[0])
  if names[0] != current and names[0] not in ('v' + VERSION, VERSION):
    print('UPDATE: a newer tag may be available. Ask the owner before fetching it, then check sha256 against SHA256SUMS at that tag.')
    return 0
  print('UPDATE: this version matches the newest listed tag')
  return 0

def wake_bot_on_problem(cfg: dict, issue: str, result: dict) -> str:
  """Ping the bot only when a new missed or failed run is found. Not used on ordinary days."""
  wake_cfg = cfg['health'].get('wake_config')
  wake_script = cfg['health'].get('wake_script')
  if not wake_cfg or not os.path.isfile(wake_cfg):
    return 'wake skipped: no wake_config'
  if not wake_script:
    guess = os.path.join(os.path.dirname(wake_cfg), 'secondbrain_wake_ping.py')
    wake_script = guess if os.path.isfile(guess) else ''
  if not wake_script or not os.path.isfile(wake_script):
    return 'wake skipped: wake script missing'
  try:
    r = subprocess.run([sys.executable, '-I', wake_script, '--config', wake_cfg, '--problem', issue], capture_output=True, text=True, timeout=40)
    return 'wake exit %d: %s' % (r.returncode, (r.stdout or r.stderr or '').strip()[:200])
  except (OSError, subprocess.SubprocessError) as e:
    return 'wake failed: %s' % type(e).__name__

def probe_access(cfg: dict[str, Any]) -> int:
  ok = True
  for src in cfg['sources']:
    path = src['path']
    try:
      names = os.listdir(path)
      print('PROBE OK %s (%s): %d entries' % (src['name'], path, len(names)))
    except PermissionError as e:
      ok = False
      print('PROBE DENIED %s (%s): %s' % (src['name'], path, e))
    except FileNotFoundError:
      ok = False
      print('PROBE MISSING %s (%s)' % (src['name'], path))
    except OSError as e:
      ok = False
      print('PROBE ERROR %s (%s): %s' % (src['name'], path, e))
  print('PROBE', 'PASS' if ok else 'FAIL')
  return 0 if ok else 1

def default_config_path() -> str:
  return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'secondbrain_nightly.json')

def main(argv: list[str] | None=None) -> int:
  ap = argparse.ArgumentParser(description='SecondBrain nightly intake')
  ap.add_argument('--config', default=None, help='JSON config path')
  ap.add_argument('--check', action='store_true', help='plan the run and write nothing')
  ap.add_argument('--backlog', action='store_true', help='process older unseen files within the cap')
  ap.add_argument('--max-files', type=int, default=None, help='override max_files_per_run')
  ap.add_argument('--probe-access', action='store_true', help='report source permission errors')
  ap.add_argument('--check-health', action='store_true', help='hourly local watchdog: flag a missed, failed or stuck run; no intake and no AI')
  ap.add_argument('--notify', action='store_true', help='with --check-health: show a desktop notification for a new problem')
  ap.add_argument('--chats-to-wrap-up', action='store_true', help='print chats to wrap up as JSON; writes nothing')
  ap.add_argument('--status', action='store_true', help='print last run, errors and backlog; write nothing')
  ap.add_argument('--undo-last', action='store_true', help='reverse vault-side copies from the last run using its manifest')
  ap.add_argument('--backup-vault', action='store_true', help='copy the vault to vault_backup_dir (or ~/SecondBrain-backups)')
  ap.add_argument('--list-unused-attachments', action='store_true', help='list unused attachments; never delete them')
  ap.add_argument('--private-list', action='store_true', help='print the private-files list and held-back paths')
  ap.add_argument('--check-update', action='store_true', help='compare this version to published tags; write nothing')
  ap.add_argument('--version', action='store_true')
  args = ap.parse_args(argv)
  if args.version:
    print(VERSION)
    return 0
  cfg_path = args.config or default_config_path()
  try:
    cfg = load_config(cfg_path)
  except ConfigError as e:
    print('CONFIG ERROR: %s' % e, file=sys.stderr)
    return 2
  if args.probe_access:
    return probe_access(cfg)
  if args.check_health:
    return check_health(cfg, args.notify)
  if args.status:
    return print_status(cfg)
  if args.private_list:
    return print_private_list(cfg)
  if args.check_update:
    return check_for_update(cfg)
  if args.backup_vault:
    return backup_vault(cfg, args.check)
  if args.list_unused_attachments:
    return list_unused_attachments(cfg, args.check)
  if args.undo_last:
    return undo_last_run(cfg, args.check)
  if args.chats_to_wrap_up:
    rows = chats_to_wrap_up(cfg, load_json(app_file(cfg, 'secondbrain_state.json'), {}), local_now(cfg['tz']))
    print(json.dumps(rows, indent=1))
    return 0
  lock_path = os.path.join(os.path.dirname(os.path.abspath(cfg_path)), 'secondbrain_nightly.lock')
  lock = RunLock(lock_path)
  try:
    got = True if args.check else lock.acquire()
  except WriteDenied as e:
    print('LOCK ERROR: %s' % e, file=sys.stderr)
    return 1
  if not got:
    print('another run holds the lock; exiting')
    return 75
  try:
    result = run(cfg, check=args.check, backlog=args.backlog, max_files=args.max_files)
  except Exception as e:
    print('FAILED: %s: %s' % (type(e).__name__, e), file=sys.stderr)
    if not args.check:
      try:
        rec = load_json(app_file(cfg, 'health.json'), {})
        rec.update({'status': 'failed', 'finished': local_now(cfg['tz']).isoformat(timespec='seconds'), 'failures': ['fatal %s (see the job log)' % type(e).__name__]})
        write_health(cfg, rec)
        check_health(cfg, True)
      except Exception as he:
        print('HEALTH RECORD FAILED: %s' % type(he).__name__, file=sys.stderr)
    return 1
  finally:
    lock.release()
  c = result['counts']
  print('OK copied=%d masked=%d private=%d skipped=%d unchanged=%d chats=%d originals_masked=%d wrapup=%d errors=%d backlog=%d nights=%d check=%s' % (c['copied'], c['masked'], c['private'], c['skipped'], result['unchanged'], c['chats'], c['originals_masked'], c['wrapup'], c['errors'], c['backlog'], result['nights'], 'yes' if args.check else 'no'))
  if args.check:
    sys.stdout.write(result['report'])
    if not result['report'].endswith('\n'):
      sys.stdout.write('\n')
  elif result['errors']:
    check_health(cfg, True)
  return 1 if result['errors'] else 0

if __name__ == '__main__':
  sys.exit(main())
