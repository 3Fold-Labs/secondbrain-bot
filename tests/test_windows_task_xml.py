#!/usr/bin/env python3
"""Windows Task Scheduler XML templates are UTF-16 LE and parse."""
from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BOM = b"\xff\xfe"
FILES = (
    "templates/windows/SecondBrain-Health.xml",
    "templates/windows/SecondBrain-Nightly.xml",
    "templates/windows/SecondBrain-WakePing.xml",
)


class WindowsTaskXmlTests(unittest.TestCase):
    def test_utf16_le_bom_and_parse(self) -> None:
        for rel in FILES:
            raw = (REPO / rel).read_bytes()
            self.assertTrue(raw.startswith(BOM), rel)
            root = ET.fromstring(raw)
            self.assertEqual(root.tag, "{http://schemas.microsoft.com/windows/2004/02/mit/task}Task")


if __name__ == "__main__":
    unittest.main()
