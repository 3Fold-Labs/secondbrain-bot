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
