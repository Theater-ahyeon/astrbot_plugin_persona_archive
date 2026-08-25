import json
import tempfile
import unittest
from pathlib import Path

from persona_archive.engine import PersonaEngine
from persona_archive.store import EvidenceStore


class ClaimStoreTest(unittest.TestCase):
    def test_generations_and_active(self):
        with tempfile.TemporaryDirectory() as d:
            with EvidenceStore(Path(d) / "a.db") as s:
                e1 = s.add("她", "喜欢爬山", source="朋友圈")
                c1 = s.add_claim("她", "基础信息", "她喜欢户外", 0.8, [e1.id], generation=1)
                c2 = s.add_claim("她", "基础信息", "她喜欢户外活动", 0.9, [e1.id], generation=2)
                self.assertEqual(s.latest_generation("她", "基础信息"), 2)
                active = s.active_claims("她", "基础信息")
                self.assertEqual([c.id for c in active], [c2.id])
                s.set_claim_status(c2.id, "confirmed")
                self.assertEqual(s.get_claim(c2.id).status, "confirmed")
                s.set_claim_status(c2.id, "rejected")
                self.assertEqual(s.active_claims("她", "基础信息"), [])
                self.assertIsNotNone(c1)

    def test_rejects_bad_layer_and_status(self):
        with tempfile.TemporaryDirectory() as d:
            with EvidenceStore(Path(d) / "a.db") as s:
                e1 = s.add("她", "x", source="manual")
                with self.assertRaises(ValueError):
                    s.add_claim("她", "不存在的层", "x", 0.5, [e1.id])
                with self.assertRaises(ValueError):
                    s.add_claim("她", "基础信息", "x", 0.5, [e1.id], status="bad")


class PersonaEngineTest(unittest.IsolatedAsyncioTestCase):
    async def test_generate_inserts_only_cited_claims(self):
        async def fake_llm(system_prompt, user_prompt):
            return json.dumps(
                [
                    {"layer": "基础信息", "content": "她喜欢户外", "confidence": 0.8, "evidence_ids": [1], "note": ""},
                    {"layer": "基础信息", "content": "没有引用的结论", "confidence": 0.5, "evidence_ids": [], "note": ""},
                    {"layer": "人物性情", "content": "她行动派", "confidence": 0.6, "evidence_ids": [2], "note": ""},
                ],
                ensure_ascii=False,
            )

        with tempfile.TemporaryDirectory() as d:
            with EvidenceStore(Path(d) / "a.db") as s:
                s.add("她", "喜欢爬山", source="朋友圈")
                s.add("她", "说要做就做", source="聊天")
                engine = PersonaEngine(s, fake_llm)
                result = await engine.generate("她")
                claims = result.claims
                self.assertEqual(len(claims), 2)
                self.assertEqual(result.skipped, 1)
                self.assertEqual({c.layer for c in claims}, {"基础信息", "人物性情"})
                for c in claims:
                    self.assertEqual(c.status, "pending")
                    self.assertTrue(c.evidence_ids)

    async def test_generate_requires_evidence(self):
        async def fake_llm(system_prompt, user_prompt):
            return "[]"

        with tempfile.TemporaryDirectory() as d:
            with EvidenceStore(Path(d) / "a.db") as s:
                engine = PersonaEngine(s, fake_llm)
                with self.assertRaises(ValueError):
                    await engine.generate("不存在的人")

    async def test_generate_coerces_bad_confidence(self):
        async def fake_llm(system_prompt, user_prompt):
            return json.dumps(
                [
                    {"layer": "基础信息", "content": "正常结论", "confidence": 0.8, "evidence_ids": [1], "note": ""},
                    {"layer": "基础信息", "content": "坏置信度结论", "confidence": None, "evidence_ids": [1], "note": ""},
                ],
                ensure_ascii=False,
            )

        with tempfile.TemporaryDirectory() as d:
            with EvidenceStore(Path(d) / "a.db") as s:
                s.add("她", "喜欢爬山", source="朋友圈")
                engine = PersonaEngine(s, fake_llm)
                result = await engine.generate("她")
                claims = result.claims
                self.assertEqual(len(claims), 2)
                self.assertEqual(result.skipped, 0)
                self.assertEqual(claims[1].confidence, 0.5)

    async def test_generate_validates_citations_against_all_evidence(self):
        async def fake_llm(system_prompt, user_prompt):
            return json.dumps(
                [{"layer": "基础信息", "content": "引用最旧证据", "confidence": 0.8, "evidence_ids": [1], "note": ""}],
                ensure_ascii=False,
            )

        with tempfile.TemporaryDirectory() as d:
            with EvidenceStore(Path(d) / "a.db") as s:
                s.add("她", "最早的证据", source="朋友圈")
                s.add("她", "中间的证据", source="朋友圈")
                s.add("她", "最新的证据", source="朋友圈")
                engine = PersonaEngine(s, fake_llm)
                result = await engine.generate("她", max_evidence=2)
                claims = result.claims
                self.assertEqual(len(claims), 1)
                self.assertEqual(result.skipped, 0)
                self.assertEqual(claims[0].evidence_ids, (1,))

    async def test_analyze_returns_hypotheses_and_replies(self):
        async def fake_llm(system_prompt, user_prompt):
            return json.dumps(
                {
                    "hypotheses": [
                        {
                            "label": "她累了",
                            "probability": 0.7,
                            "evidence_ids": [1],
                            "basis": "证据1",
                            "how_to_verify": "直接问",
                        }
                    ],
                    "replies": [
                        {"text": "你还好吗", "rationale": "共情", "risk": "无"}
                    ],
                },
                ensure_ascii=False,
            )

        with tempfile.TemporaryDirectory() as d:
            with EvidenceStore(Path(d) / "a.db") as s:
                s.add("她", "说最近很累", source="聊天")
                engine = PersonaEngine(s, fake_llm)
                result = await engine.analyze("她", "她刚说最近很累")
                self.assertEqual(len(result.hypotheses), 1)
                self.assertEqual(result.hypotheses[0].label, "她累了")
                self.assertEqual(len(result.replies), 1)
                self.assertEqual(result.replies[0].text, "你还好吗")


if __name__ == "__main__":
    unittest.main()
