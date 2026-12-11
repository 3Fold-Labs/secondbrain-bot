  app_dir = _norm(str(data.get('app_dir') or os.path.dirname(os.path.abspath(path))))
  for i, src in enumerate(sources):
    cleaned[i]['tool'] = str(src.get('tool') or 'Plain file')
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
  w = data.get('wrapup') or {}
  wrapup = {'age_hours': float(w.get('age_hours', 48)), 'used_within_hours': int(w.get('used_within_hours', 24)), 'max_bytes': int(w.get('max_bytes', 1024 ** 3)), 'retired_title_prefixes': [str(x) for x in w.get('retired_title_prefixes', ['OLD-'])]}
  hc = data.get('health') or {}
  health = {'due_time': str(hc.get('due_time') or '23:00'), 'grace_minutes': int(hc.get('grace_minutes', 60)), 'stale_hours': float(hc.get('stale_hours', 1))}
  if not re.fullmatch(r'\d{1,2}:\d{2}', health['due_time']):
    raise ConfigError('health.due_time must look like 23:00')
  extra = {'app_dir': app_dir, 'chat_sources': chat_sources, 'secret_policy': policy, 'projects': projects, 'originals': originals, 'wrapup': wrapup, 'health': health,
           'chat_settle_minutes': int(data.get('chat_settle_minutes', 10)), 'max_chat_pages': int(data.get('max_chat_pages_per_run', 75)),
           'max_chat_bytes': int(data.get('max_chat_bytes', 64 * 1024 ** 3)), 'page_empty_chats': bool(data.get('page_empty_chats', False))}
