# ----------------------------------------------------------------- AI chats: summary pages only, never raw copies
CHAT_FORMATS = ('codex', 'claude', 'cursor', 'grok', 'chatgpt-export', 'claude-export')
CHAT_INCLUDE = {
  'codex': r'\.jsonl$', 'claude': r'\.jsonl$', 'cursor': r'\.jsonl$', 'grok': r'(^|/)chat_history\.jsonl$|\.jsonl$',
  'chatgpt-export': r'(^|/)conversations\.json$', 'claude-export': r'(^|/)conversations\.json$',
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
  for sid, name in titles.items():
    if sid and sid in os.path.basename(path):
      return name
  if S.get('title'):
    return str(S['title'])
  if S.get('asks'):
    return cut(re.sub(r'\s+', ' ', redact(S['asks'][0])), 70)
  return os.path.splitext(os.path.basename(path))[0]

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
    if src['format'] not in ('codex', 'claude', 'cursor', 'grok'):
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
  body = ['', '# %s' % page_slug(it['title'], 200), '',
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
