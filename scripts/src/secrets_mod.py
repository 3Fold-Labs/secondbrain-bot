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

def secret_hits(text: str, skip: set | None = None) -> set:
  out = set()
  for name, rx in SECRET_PATTERNS:
    if skip is not None and name in skip:
      continue
    for m in rx.finditer(text):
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
  for name, rx in SECRET_PATTERNS:
    def rep(m, name=name, rx=rx):
      if not _valid_hit(name, m):
        return m.group(0)
      names.add(name)
      if rx.groups and m.group(1):
        a, b = m.span(1)
        g = m.group(0)
        return g[:a - m.start()] + REDACT_FMT % name + g[b - m.start():]
      return REDACT_FMT % name
    s = rx.sub(rep, s)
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
