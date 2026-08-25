"""Persona generation engine.

Generates a four-layer persona (人物生境) from raw evidence. The LLM is
injected as an async callable, so this module stays independent of AstrBot.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from .store import LAYERS, Claim, EvidenceStore

LLMFunc = Callable[[str, str], Awaitable[str]]

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是一个"人物生境"整理引擎。你的任务：只根据给定证据，把一个人整理成四层画像，并让每条结论都能追溯到证据。

铁律：
1. 只写证据里能支持、且跨场景长期成立的事实与倾向；会过期、会随事件改变的状态不写。
2. 不知道的留白，绝不脑补；不要把作者的心理分析当成事实写进去。
3. 倾向写"往往、容易、更愿意、除非"；只有真正的边界才写"永远、绝不会"。
4. 同一意思只写一次，不重复堆砌。
5. 每条结论必须给出 evidence_ids（引用的证据编号）和 confidence（0~1，你对证据支持度的估计）。
6. 只输出 JSON 数组，不要输出任何解释或 Markdown 代码块。

四层各管一件事：
- 基础信息：固定姓名/称呼、年龄/人生阶段、性别、身份、长期生活区域、外貌身体锚点、真正长期重要的关系和限制。
- 生活结构：她长期接触的人、场所、事务、能力、责任与现实限制（身份名称已足够时不写）。
- 人物性情：她怎样理解事情、真正在意什么、怎样看待自己、在意之物冲突时更难放下什么。
- 场景表达：她通常怎样把在意变成发言、行动和对局面的推动，什么会让表达体量扩大、收缩或突变。

输出格式（JSON 数组）：
[{"layer": "基础信息", "content": "……", "confidence": 0.8, "evidence_ids": [1,2], "note": "简短说明为什么，不确定处留白"}]"""


def _build_user_prompt(
    person: str,
    layers: list[str],
    prior: list[Claim],
    evidence: list[object],
) -> str:
    lines = [f"人物：{person}", f"目标层：{'、'.join(layers)}", "", "【已有结论】"]
    if prior:
        for c in prior:
            refs = ",".join(str(x) for x in c.evidence_ids)
            lines.append(
                f"- [{c.layer}] {c.content}（引用[{refs}]，置信度{c.confidence:.2f}）"
            )
    else:
        lines.append("（无）")
    lines += ["", "【证据】"]
    for ev in evidence:
        note = f" | 备注：{ev.note}" if ev.note else ""
        lines.append(f"{ev.id}: [{ev.source}] {ev.ts} {ev.text}{note}")
    lines += ["", "请整理目标层。每条结论必须引用上面的证据编号，只输出 JSON 数组。"]
    return chr(10).join(lines)


def _parse_claims(text: str) -> list[dict]:
    """Parse a JSON array out of an LLM reply, tolerating code fences."""
    fence = chr(96) * 3
    text = text.strip().replace(fence, "")
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1 or end < start:
        raise ValueError("LLM output did not contain a JSON array")
    data = json.loads(text[start : end + 1])
    if not isinstance(data, list):
        raise ValueError("expected a JSON array of claims")
    return [item for item in data if isinstance(item, dict)]


@dataclass(frozen=True)
class Hypothesis:
    """One falsifiable hypothesis about a person's current mental state."""

    label: str
    probability: float
    evidence_ids: tuple[int, ...]
    basis: str
    how_to_verify: str


@dataclass(frozen=True)
class Reply:
    """One candidate reply with rationale and risk."""

    text: str
    rationale: str
    risk: str


@dataclass(frozen=True)
class SituationAnalysis:
    """Result of analyzing a current situation."""

    person: str
    situation: str
    hypotheses: tuple[Hypothesis, ...]
    replies: tuple[Reply, ...]


ANALYSIS_SYSTEM_PROMPT = """你是一个关系决策辅助引擎。你的任务：基于给定证据与画像，对"她当前可能的心理"做多假设推断，并给出候选回复。你只做推断与建议，不替用户做决定，也不假装知道真相。

铁律：
1. 区分两类问题：关于她的状态推断（只有概率，没有真值）与回复策略（决策权在用户）。
2. 每个心理假设给出 probability（0~1）、evidence_ids（支持证据编号）、basis（依据）、how_to_verify（如何验证）。
3. 候选回复给出 text、rationale（为什么这么回）、risk（风险）。
4. 只基于给定证据与画像，不脑补；证据不足就降低概率并说明。
5. 只输出 JSON 对象，不要输出解释或 Markdown 代码块。

输出格式（JSON 对象）：
{"hypotheses":[{"label":"……","probability":0.5,"evidence_ids":[1,2],"basis":"……","how_to_verify":"……"}],"replies":[{"text":"……","rationale":"……","risk":"……"}]}"""


def _build_analysis_prompt(
    person: str,
    situation: str,
    claims: list[Claim],
    evidence: list[object],
) -> str:
    lines = [f"人物：{person}", f"当前情境：{situation}", "", "【当前画像结论】"]
    if claims:
        for c in claims:
            refs = ",".join(str(x) for x in c.evidence_ids)
            lines.append(
                f"- [{c.layer}] {c.content}（引用[{refs}]，置信度{c.confidence:.2f}）"
            )
    else:
        lines.append("（无）")
    lines += ["", "【最近证据】"]
    for ev in evidence:
        note = f" | 备注：{ev.note}" if ev.note else ""
        lines.append(f"{ev.id}: [{ev.source}] {ev.ts} {ev.text}{note}")
    lines += ["", "请输出多假设心理推断与候选回复，只输出 JSON 对象。"]
    return chr(10).join(lines)


def _parse_object(text: str) -> dict:
    """Parse a JSON object out of an LLM reply, tolerating code fences."""
    fence = chr(96) * 3
    text = text.strip().replace(fence, "")
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("LLM output did not contain a JSON object")
    data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


def _coerce_float(value: object, default: float = 0.5) -> float:
    """Clamp a value into [0, 1], falling back to default on bad input."""
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class GenerationResult:
    """Result of one persona generation run."""

    claims: list[Claim]
    skipped: int


class PersonaEngine:
    """Generates traceable persona claims from evidence.

    Args:
        store: The archive store.
        llm_fn: Async callable (system_prompt, user_prompt) -> raw text.
    """

    def __init__(self, store: EvidenceStore, llm_fn: LLMFunc) -> None:
        self.store = store
        self.llm_fn = llm_fn

    async def generate(
        self,
        person: str,
        layers: list[str] | None = None,
        max_evidence: int = 200,
    ) -> GenerationResult:
        """Generate a new generation of claims for the target layers.

        Args:
            person: Who to generate a persona for.
            layers: Layers to regenerate; defaults to all four.
            max_evidence: Maximum evidence rows to feed the model.

        Returns:
            A GenerationResult with the inserted claims (status pending) and
            the number of skipped claims that had no valid evidence citation.

        Raises:
            ValueError: If there is no evidence for the person or a layer is unknown.
        """
        layers = layers or list(LAYERS)
        for layer in layers:
            if layer not in LAYERS:
                raise ValueError(f"layer must be one of {LAYERS}")

        evidence = list(reversed(self.store.timeline(person, limit=max_evidence)))
        if not evidence:
            raise ValueError(f"no evidence for person {person!r}")

        prior = self.store.active_claims(person)
        user_prompt = _build_user_prompt(person, layers, prior, evidence)
        raw = await self.llm_fn(SYSTEM_PROMPT, user_prompt)
        parsed = _parse_claims(raw)

        valid_ids = set(self.store.evidence_ids(person))
        by_layer: dict[str, list[tuple[str, float, list[int]]]] = defaultdict(list)
        skipped = 0
        for item in parsed:
            layer = item.get("layer")
            if layer not in layers:
                continue
            ids = [int(x) for x in item.get("evidence_ids", []) if str(x).isdigit()]
            ids = [x for x in ids if x in valid_ids]
            if not ids:
                skipped += 1
                logger.warning("skipping claim without valid evidence citation: %r", item)
                continue  # enforce citation: never store an untraceable claim
            content = str(item.get("content", "")).strip()
            if not content:
                skipped += 1
                logger.warning("skipping empty claim: %r", item)
                continue
            confidence = _coerce_float(item.get("confidence"), 0.5)
            by_layer[layer].append((content, confidence, ids))

        new_claims: list[Claim] = []
        for layer in layers:
            generation = self.store.latest_generation(person, layer) + 1
            for content, confidence, ids in by_layer.get(layer, []):
                new_claims.append(
                    self.store.add_claim(
                        person=person,
                        layer=layer,
                        content=content,
                        confidence=confidence,
                        evidence_ids=ids,
                        status="pending",
                        generation=generation,
                    )
                )
        return GenerationResult(claims=new_claims, skipped=skipped)

    async def analyze(
        self,
        person: str,
        situation: str,
        max_evidence: int = 50,
    ) -> SituationAnalysis:
        """Analyze a current situation into hypotheses and candidate replies.

        Args:
            person: Who the situation is about.
            situation: The current situation or her latest message.
            max_evidence: Maximum recent evidence rows to feed the model.

        Returns:
            A SituationAnalysis with falsifiable hypotheses and replies.

        Raises:
            ValueError: If there is no evidence for the person.
        """
        evidence = list(reversed(self.store.timeline(person, limit=max_evidence)))
        if not evidence:
            raise ValueError(f"no evidence for person {person!r}")
        claims = self.store.active_claims(person)
        user_prompt = _build_analysis_prompt(person, situation, claims, evidence)
        raw = await self.llm_fn(ANALYSIS_SYSTEM_PROMPT, user_prompt)
        data = _parse_object(raw)

        valid_ids = set(self.store.evidence_ids(person))
        hypotheses: list[Hypothesis] = []
        for h in data.get("hypotheses", []):
            if not isinstance(h, dict):
                continue
            label = str(h.get("label", "")).strip()
            if not label:
                continue
            ids = [int(x) for x in h.get("evidence_ids", []) if str(x).isdigit()]
            ids = [x for x in ids if x in valid_ids]
            probability = _coerce_float(h.get("probability"), 0.5)
            hypotheses.append(
                Hypothesis(
                    label=label,
                    probability=probability,
                    evidence_ids=tuple(ids),
                    basis=str(h.get("basis", "")),
                    how_to_verify=str(h.get("how_to_verify", "")),
                )
            )

        replies: list[Reply] = []
        for r in data.get("replies", []):
            if not isinstance(r, dict):
                continue
            text = str(r.get("text", "")).strip()
            if not text:
                continue
            replies.append(
                Reply(
                    text=text,
                    rationale=str(r.get("rationale", "")),
                    risk=str(r.get("risk", "")),
                )
            )

        return SituationAnalysis(
            person=person,
            situation=situation,
            hypotheses=tuple(hypotheses),
            replies=tuple(replies),
        )
