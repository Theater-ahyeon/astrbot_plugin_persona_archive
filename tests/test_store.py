import tempfile
import unittest
from pathlib import Path

from persona_archive.store import EvidenceStore


class EvidenceStoreTest(unittest.TestCase):
    def test_add_and_timeline(self):
        with tempfile.TemporaryDirectory() as d:
            with EvidenceStore(Path(d) / "evidence.db") as s:
                first = s.add("她", "今天发朋友圈说周末去爬山", source="朋友圈", note="配山景图")
                second = s.add("她", "聊天里提到最近在准备考试", source="聊天")
                s.add("别人", "无关数据", source="manual")

                self.assertEqual(s.count("她"), 2)
                self.assertEqual(s.count(), 3)
                self.assertCountEqual(s.persons(), ["她", "别人"])
                self.assertEqual(s.get(first.id).text, "今天发朋友圈说周末去爬山")

                rows = s.timeline("她", limit=10)
                self.assertEqual(len(rows), 2)
                texts = {r.text for r in rows}
                self.assertTrue(any("爬山" in t for t in texts))
                self.assertTrue(any("准备考试" in t for t in texts))
                # newest first
                self.assertEqual(rows[0].id, second.id)
                # source and note survive round trip
                self.assertEqual(s.get(first.id).source, "朋友圈")
                self.assertEqual(s.get(first.id).note, "配山景图")

    def test_rejects_empty(self):
        with tempfile.TemporaryDirectory() as d:
            with EvidenceStore(Path(d) / "evidence.db") as s:
                with self.assertRaises(ValueError):
                    s.add("她", "   ")


if __name__ == "__main__":
    unittest.main()
