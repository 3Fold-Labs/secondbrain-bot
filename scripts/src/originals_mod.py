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
  """True when another process has the file open. Fails closed (True) when it cannot tell."""
  if sys.platform == 'darwin' or (os.name != 'nt' and not os.path.isdir('/proc')):
    lsof = '/usr/sbin/lsof' if os.path.exists('/usr/sbin/lsof') else shutil.which('lsof')
    if not lsof:
      return True
    try:
      r = subprocess.run([lsof, '-t', '--', path], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
      return True
    return bool(r.stdout.strip()) or r.returncode not in (0, 1)
  if os.name == 'nt':
    return False  # Windows refuses the final replace of a file another program holds open; that error leaves it untouched
  real = os.path.realpath(path)
  me = str(os.getpid())
  try:
    pids = [p for p in os.listdir('/proc') if p.isdigit() and p != me]
  except OSError:
    return True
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

def redact_jsonl_line(raw: bytes) -> tuple:
  """Mask one JSONL line. JSON lines stay valid JSON. Raises ValueError when a clean result cannot be guaranteed."""
  body = raw.rstrip(b'\r\n')
  nl = raw[len(body):]
  line = body.decode('utf-8', 'surrogateescape')
  if not scan_all([line]):
    return raw, set()
  names: set = set()
  def walk(o: Any) -> Any:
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
    new = json.dumps(walk(obj), ensure_ascii=False, separators=(',', ':'))
    if scan_all([new]):
      t, n = redact_text(new)
      if t is None or not _json_ok(t) or scan_all([t]):
        raise ValueError('JSON line could not be masked cleanly')
      names.update(n)
      new = t
  else:
    new, n = redact_text(line)
    names.update(n)
    if new is None:
      raise ValueError('line could not be masked cleanly')
  if scan_all([new]):
    raise ValueError('line still has a secret pattern after masking')
  try:
    enc = new.encode('utf-8', 'surrogateescape')
  except UnicodeEncodeError:
    if not is_json:
      raise ValueError('line cannot be re-encoded')
    new = json.dumps(json.loads(new), ensure_ascii=True, separators=(',', ':'))
    enc = new.encode('ascii')
  return enc + nl, names

def scan_original(path: str) -> tuple:
  h = hashlib.sha256()
  hits: set = set()
  with open(path, 'rb') as fh:
    st = os.fstat(fh.fileno())
    for raw in iter(lambda: fh.readline(256 * 1024 * 1024), b''):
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

def redact_original_in_place(path: str, want_sha: str, want_ident: tuple) -> set:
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
        for raw in iter(lambda: fh.readline(256 * 1024 * 1024), b''):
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
      for raw in iter(lambda: vf.readline(256 * 1024 * 1024), b''):
        if scan_all([raw.decode('utf-8', 'surrogateescape')]):
          raise ValueError('masked copy still has a secret pattern')
    if file_is_open(path):
      raise ChangedWhileReading('original was opened during masking')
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
  res = {'enabled': o['enabled'], 'scanned': 0, 'cached_clean': 0, 'hits': [], 'redacted': [], 'skipped': [], 'errors': [], 'backup': '', 'note': ''}
  if not o['enabled']:
    res['note'] = 'off (redact_originals.enabled is false)'
    return res
  cache = state.setdefault('originals_clean', {})
  todo = []
  errs: list = []
  for src in cfg['chat_sources']:
    if src['format'] not in ('codex', 'claude', 'cursor', 'grok'):
      continue
    for it in chat_files(src, errs):
      p = it['path']
      ident = [it['size'], it['mtime_ns']]
      if time.time() - it['mtime'] < o['min_age_hours'] * 3600:
        continue
      if cache.get(p) == ident:
        res['cached_clean'] += 1
        continue
      try:
        hits, sha, ident2 = scan_original(p)
      except (OSError, ChangedWhileReading) as e:
        res['skipped'].append((p, 'not scanned: %s' % type(e).__name__))
        continue
      res['scanned'] += 1
      if not hits:
        if not check:
          cache[p] = list(ident2)
        continue
      res['hits'].append((p, sorted(hits)))
      if file_is_open(p):
        res['skipped'].append((p, 'open in another program'))
        continue
      todo.append({'path': p, 'sha': sha, 'ident': ident2, 'hits': hits})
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
    try:
      names = redact_original_in_place(p, it['sha'], it['ident'])
      st = os.stat(p)
    except ChangedWhileReading as e:
      res['skipped'].append((p, str(e)))
      continue
    except Exception as e:
      res['errors'].append((p, 'masking failed, original untouched: %s' % str(e)[:120]))
      continue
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
    save_json_private(app_file(cfg, 'alert-state.json'), {'fingerprint': fp, 'result': result})
  elif not issue and old.get('fingerprint'):
    save_json_private(app_file(cfg, 'alert-state.json'), {})
  print('HEALTH ' + json.dumps(result, sort_keys=True))
  return 1 if issue else 0
