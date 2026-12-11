#!/usr/bin/env python3
"""Check that the dashboard routes intake using recorded vault relationships."""

import base64
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import tempfile
import unittest


DASHBOARD = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts' / 'secondbrain_dashboard.py'))
TICK = chr(96)


class VaultMapTests(unittest.TestCase):
  def setUp(self):
    self.tmp = tempfile.TemporaryDirectory()
    self.addCleanup(self.tmp.cleanup)
    self.root = Path(self.tmp.name)
    self.vault = self.root / 'Vault'
    self.settings = {'vault': str(self.vault), 'tz': dt.timezone.utc, 'timezone_name': 'UTC',
                     'sources': [], 'app_dir': str(self.root / 'app')}

  def write(self, relative, text='Fixture'):
    path = self.vault / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path

  def report(self, contents):
    self.write('wiki/_system/nightly/2026-12-10.md', 'finished: 12/10/26 01:40 PM\n\n# Nightly intake\n\n' + contents)

  def graph(self):
    return DASHBOARD['collect'](self.settings, include_map=True)['vault_map']

  def test_copy_reaches_every_note_that_cites_it_and_lights_recorded_links(self):
    self.write('raw/brief.pdf', 'The graph should never read this payload.')
    self.write('wiki/maps/Planning.md')
    self.write('wiki/ref/Reference guide.md')
    self.write('wiki/notes/Common.md')
    self.write('wiki/other/Common.md')
    self.write('wiki/other/Fenced.md')
    self.write('wiki/notes/Idea.md', '''---
project: Research
source: "[[raw/brief.pdf]]"
---
[[wiki/maps/Planning|Plan]] and [Guide](../ref/Reference%20guide.md).
[[Common]] is ambiguous.
''' + ("\n%s\n[[Fenced]]\n%s\n" % (TICK * 3, TICK * 3)))
    self.write('wiki/notes/Decision.md', '''---
source: "[Copy](../../raw/brief.pdf)"
---
[[Idea]]
''')
    self.write('wiki/sources/Chat.md', '[[wiki/maps/Planning]]')
    self.write('wiki/log.md', '## 12/10/26 01:45 PM nightly\n- wrote wiki/notes/Idea.md\n- wrote wiki/notes/Decision.md\n')
    self.report('''## Items
| item | source | tool | project | status | vault path |
| --- | --- | --- | --- | --- | --- |
| /outside/brief.pdf | Downloads | Codex | Research | copied | raw/brief.pdf |
| a chat | ChatGPT | ChatGPT | Research | new page | wiki/sources/Chat.md |
| /outside/private.pdf | Downloads | Other AI | Unassigned | held-back | |
''')
    graph = self.graph()
    paths = [node['path'] for node in graph['nodes']]
    self.assertEqual(len(graph['events']), 2)
    self.assertEqual(graph['events'][0][1], 'Codex')
    self.assertEqual({paths[index] for index in graph['events'][0][0]}, {'wiki/notes/Idea.md', 'wiki/notes/Decision.md'})
    self.assertEqual([paths[index] for index in graph['events'][1][0]], ['wiki/sources/Chat.md'])
    self.assertNotIn('raw/brief.pdf', paths)
    self.assertNotIn('wiki/other/Fenced.md', paths)
    self.assertFalse(any(path.endswith('Common.md') for path in paths))
    links = {frozenset((paths[a], paths[b])) for a, b in graph['edges']}
    self.assertEqual(links, {
      frozenset(('wiki/notes/Idea.md', 'wiki/maps/Planning.md')),
      frozenset(('wiki/notes/Idea.md', 'wiki/ref/Reference guide.md')),
      frozenset(('wiki/notes/Idea.md', 'wiki/notes/Decision.md')),
      frozenset(('wiki/sources/Chat.md', 'wiki/maps/Planning.md')),
    })
    self.assertNotIn('/outside/', json.dumps(graph))

  def test_older_receipts_and_unavailable_destinations(self):
    name = 'brief|draft.pdf' if os.name != 'nt' else 'brief.pdf'
    table_path = 'raw/' + name.replace('|', '/')
    self.write('raw/' + name)
    self.write('wiki/sources/Chat.md')
    self.report('''## Copied
- {tick}/outside/{name}{tick} -> {tick}raw/{name}{tick} (30 bytes)

## Chats
- Grok: Sample -> {tick}wiki/sources/Chat.md{tick} (new page)

## Items
| item | source | tool | project | status | vault path |
| --- | --- | --- | --- | --- | --- |
| /outside/brief.pdf | Downloads | Claude | Design | copied | {table_path} |
| missing | Downloads | Codex | Unassigned | copied | raw/missing.pdf |
'''.format(tick=TICK, name=name, table_path=table_path))
    graph = self.graph()
    self.assertEqual(len(graph['events']), 2)
    self.assertEqual(graph['unmapped'], 1)
    self.assertEqual({node['path'] for node in graph['nodes']}, {'raw/' + name, 'wiki/sources/Chat.md'})
    self.assertEqual([event[1] for event in graph['events']], ['Claude', 'Grok'])

  def test_vault_path_resolution_rejects_symlinks_and_system_paths(self):
    safe = self.write('wiki/source/Receipt.md')
    self.write('wiki/_system/secret.md')
    outside = self.root / 'outside'
    outside.mkdir()
    (outside / 'private.md').write_text('Outside fixture', encoding='utf-8')
    try:
      (self.vault / 'external').symlink_to(outside, target_is_directory=True)
      (self.vault / 'alias').symlink_to(safe.parent, target_is_directory=True)
    except OSError:
      self.skipTest('This host does not allow test symlinks')
    resolve = DASHBOARD['vault_file']
    self.assertEqual(resolve(str(self.vault), str(safe)), 'wiki/source/Receipt.md')
    for path in ('external/private.md', 'alias/Receipt.md', 'wiki/_system/secret.md', '../outside/private.md'):
      with self.subTest(path=path):
        self.assertEqual(resolve(str(self.vault), path), '')

  def test_map_payload_uses_local_destinations_and_authorized_script(self):
    # Angle brackets are legal in macOS/Linux names but not NTFS names.
    if os.name == 'nt':
      self.skipTest('This host does not allow angle brackets in file names')
    self.write('raw/Brief <rough>.pdf')
    self.report('## Copied\n- {0}/outside/Brief <rough>.pdf{0} -> {0}raw/Brief <rough>.pdf{0} (40 bytes)\n'.format(TICK))
    result = DASHBOARD['render'](DASHBOARD['collect'](self.settings, include_map=True))
    payload = re.search(r'id="vault-map-data" type="application/json">(.*?)</script>', result, re.S)[1]
    script = re.search(r'<script>(.*?)</script>', result, re.S)[1]
    self.assertNotIn('<', payload)
    self.assertEqual(json.loads(payload)['nodes'][0]['path'], 'raw/Brief <rough>.pdf')
    expected = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    self.assertIn("'sha256-%s'" % expected, DASHBOARD['CSP'])
    self.assertNotIn('vault_map', DASHBOARD['collect'](self.settings))


if __name__ == '__main__':
  unittest.main()
