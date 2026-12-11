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
  base = '%s chat - %s (%s)' % (page_slug(it['src']['tool'], 30), page_slug(it['title'], 80), now.strftime('%m-%d-%Y'))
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
  if not check:
    write_health(cfg, {'status': 'running', 'started': now.isoformat(timespec='seconds'), 'run_id': run_id, 'version': VERSION})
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
    tool = item.get('tool') or 'Plain file'
    prior = state['sha_index'].get(sha)
    if prior and os.path.exists(os.path.join(vault, prior)):
      dupes.append({**item, 'dest': prior})
      new_seen_lines.append(seen_line(item['path'], item['size'], mtime_s, 'duplicate', handled_date, prior))
      rows.append((item['path'], item['src'], tool, project, 'duplicate', prior))
      continue
    dest = pick_dest(raw_folder, item['name']) if os.path.isdir(raw_folder) else os.path.join(raw_folder, item['name'])
    dest_rel = os.path.relpath(dest, vault).replace('\\', '/')
    status = 'masked' if hits else 'copied'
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
  report_rel = 'wiki/_system/nightly/%s.md' % now.strftime('%Y-%m-%d')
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
      if src['format'] in ('chatgpt-export', 'claude-export'):
        for c in scan_export(it['path'], src['format'], cfg['max_chat_bytes']):
          old = state['chats'].get(c['key'])
          if old and old.get('version') == c['version']:
            continue
          convs.append({**c, 'path': it['path'], 'old': old})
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
    if src['format'] in ('chatgpt-export', 'claude-export') and not check:
      state['exports'][it['path']] = {'size': it['size'], 'mtime_ns': it['mtime_ns']}
  originals = redact_originals(cfg, state, check, now)
  wrap = chats_to_wrap_up(cfg, state, now)
  # ---- report
  report_name = now.strftime('%Y-%m-%d')
  report_path = os.path.join(nightly_dir, report_name + '.md')
  if not check and os.path.lexists(report_path):
    report_name = now.strftime('%Y-%m-%d-%H%M')
    report_path = os.path.join(nightly_dir, report_name + '.md')
    extra = 2
    while os.path.lexists(report_path) and extra < 1000:
      report_path = os.path.join(nightly_dir, '%s-%d.md' % (report_name, extra))
      extra += 1
  lines = [starter_header('nightly', handled_date).rstrip('\n'), 'generator: %s' % GENERATOR, 'version: %s' % VERSION, 'run_id: %s' % run_id, 'timezone: %s' % cfg['timezone_name'], 'finished: %s' % format_finished(local_now(tz)), 'kind: nightly', '', '# Nightly intake %s' % report_name, '']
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
    orig += ['- masked `%s`: %s' % (p, ', '.join(h)) for p, h in originals['redacted']]
    orig += ['- skipped `%s`: %s' % (p, w) for p, w in originals['skipped']]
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
  return {'copied': copied, 'private': private, 'skipped': skipped, 'errors': errors, 'unchanged': unchanged, 'backlog': backlog_remaining, 'nights': nights, 'report': body, 'report_path': report_path if not check else '', 'wrote': not check, 'counts': counts, 'wrapup': wrap}
