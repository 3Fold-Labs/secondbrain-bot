#!/usr/bin/env python3
"""sha256 values cited in docs/ and skills/ match the files they name."""
from __future__ import annotations

import hashlib
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HEX = re.compile(r"[0-9a-f]{64}")
PATH = re.compile(r"(?:docs|scripts|skills|templates|tests)/[A-Za-z0-9_./-]+")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class PinnedHashTests(unittest.TestCase):
    def test_cited_sha256_matches_file(self) -> None:
        files = list((REPO / "docs").rglob("*.md")) + list((REPO / "skills").rglob("*.md"))
        self.assertTrue(files)
        for md in files:
            text = md.read_text(encoding="utf-8")
            for match in HEX.finditer(text):
                window = text[max(0, match.start() - 800) : match.start()]
                paths = list(PATH.finditer(window))
                rel_md = md.relative_to(REPO)
                self.assertTrue(paths, "%s has a sha256 with no file path before it" % rel_md)
                rel = paths[-1].group(0)
                target = REPO / rel
                self.assertTrue(target.is_file(), "%s cites missing %s" % (rel_md, rel))
                self.assertEqual(match.group(0), sha256(target), "%s cites %s" % (rel_md, rel))


if __name__ == "__main__":
    unittest.main()
