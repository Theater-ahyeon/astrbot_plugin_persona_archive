"""AstrBot star：证据优先的个人认知档案入口。

命令（斜杠 / 可省略）：
pa设主人         首次使用：绑定唯一主人（请在私聊执行）
pa设对象 名字   设置当前分析对象（默认"她"）
pa记 内容       记一条证据（来源=聊天）
pa反馈 内容     记一条反馈证据（来源=反馈）
pa时间线        查看最近 20 条证据
pa画像          从证据生成四层人物生境画像
pa分析 情境     分析当前情境：多假设心理 + 候选回复
pa确认 id       确认一条画像结论
pa驳回 id       驳回一条画像结论
"""

from __future__ import annotations

import json
from pathlib import Path

from astrbot.api import star
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.core.utils.astrbot_path import get_astrbot_data_path

from .persona_archive.engine import PersonaEngine
from .persona_archive.store import LAYERS, EvidenceStore

HELP = (
    "pa设主人 | pa设对象 名字 | pa记 内容 | pa反馈 内容 | pa时间线 | "
    "pa画像 | pa分析 情境 | pa确认 id | pa驳回 id（斜杠 / 可省略）"
)

COMMANDS = {
    "pa设主人",
    "pa设对象",
    "pa记",
    "pa反馈",
    "pa时间线",
    "pa画像",
    "pa分析",
    "pa确认",
    "pa驳回",
}


def _data_dir() -> Path:
    return Path(get_astrbot_data_path()) / "persona_archive"


def _db_path() -> Path:
    return _data_dir() / "evidence.db"


def _target_path() -> Path:
    return _data_dir() / "target.json"


def _load_target() -> str:
    path = _target_path()
    if path.exists():
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(value, str) and value.strip():
                return value.strip()
        except Exception:
            pass
    return "她"


def _save_target(name: str) -> None:
    path = _target_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(name, ensure_ascii=False), encoding="utf-8")


def _owners_path() -> Path:
    return _data_dir() / "owners.json"


def _load_owners() -> set[str]:
    path = _owners_path()
    if path.exists():
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(value, list):
                return {str(x) for x in value}
        except Exception:
            pass
    return set()


def _save_owners(owners: set[str]) -> None:
    path = _owners_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sorted(owners), ensure_ascii=False), encoding="utf-8")


def _format_claims(claims) -> str:
    by_layer: dict[str, list] = {}
    for c in claims:
        by_layer.setdefault(c.layer, []).append(c)
    lines: list[str] = []
    for layer in LAYERS:
        if layer not in by_layer:
            continue
        lines.append(f"【{layer}】")
        for c in by_layer[layer]:
            refs = ",".join(str(x) for x in c.evidence_ids)
            lines.append(f"#{c.id} 置信度{c.confidence:.2f} 引用[{refs}] {c.content}")
    return chr(10).join(lines) or "（无）"


def _format_analysis(result) -> str:
    lines = [f"情境：{result.situation}", "", "【当前心理·多假设】（概率，不是真相）"]
    if not result.hypotheses:
        lines.append("（无）")
    for i, h in enumerate(result.hypotheses, 1):
        refs = ",".join(str(x) for x in h.evidence_ids) or "无"
        lines.append(f"{i}. {h.label}（概率 {h.probability:.2f}，证据[{refs}]）")
        if h.basis:
            lines.append(f"依据：{h.basis}")
        if h.how_to_verify:
            lines.append(f"验证：{h.how_to_verify}")
    lines += ["", "【候选回复】（决策权在你）"]
    if not result.replies:
        lines.append("（无）")
    for i, r in enumerate(result.replies, 1):
        lines.append(f"{i}. {r.text}")
        if r.rationale:
            lines.append(f"理由：{r.rationale}")
        if r.risk:
            lines.append(f"风险：{r.risk}")
    return chr(10).join(lines)


def _chunk_text(text: str, limit: int = 1800) -> list[str]:
    """Split a reply into platform-safe chunks on line boundaries."""
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    current = ""
    for line in text.split(chr(10)):
        if len(current) + len(line) + 1 > limit and current:
            chunks.append(current)
            current = line
        elif len(line) > limit:
            if current:
                chunks.append(current)
                current = ""
            for i in range(0, len(line), limit):
                chunks.append(line[i : i + limit])
        else:
            current = (current + chr(10) + line) if current else line
    if current:
        chunks.append(current)
    return chunks or [text]


class PersonaArchiveStar(star.Star):
    def __init__(self, context: star.Context, config: dict | None = None) -> None:
        super().__init__(context, config)
        self._target = _load_target()
        self._owners = _load_owners()

    def _llm_fn(self, event: AstrMessageEvent):
        async def call(system_prompt: str, user_prompt: str) -> str:
            provider_id = await self.context.get_current_chat_provider_id(
                event.unified_msg_origin
            )
            resp = await self.context.llm_generate(
                chat_provider_id=provider_id,
                prompt=user_prompt,
                system_prompt=system_prompt,
            )
            if resp.result_chain is None:
                raise RuntimeError("LLM returned no text")
            return resp.result_chain.get_plain_text()

        return call

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def on_message(self, event: AstrMessageEvent):
        text = (event.message_str or "").strip()
        if not text:
            return
        parts = text.split(maxsplit=1)
        cmd = parts[0].lstrip("/")
        if cmd not in COMMANDS:
            return
        event.stop_event()
        try:
            reply = await self._handle(text, event)
        except Exception as e:
            reply = f"出错：{e}"
        for chunk in _chunk_text(reply):
            yield event.plain_result(chunk)

    async def _handle(self, text: str, event: AstrMessageEvent) -> str:
        parts = text.split(maxsplit=1)
        if not parts:
            return "未知命令。" + chr(10) + HELP
        cmd = parts[0].lstrip("/")
        arg = parts[1].strip() if len(parts) > 1 else ""

        sender = event.get_sender_id()
        if cmd == "pa设主人":
            if self._owners and sender not in self._owners:
                return "已锁定，只有主人可操作。"
            self._owners = {sender}
            _save_owners(self._owners)
            return f"已绑定主人：{sender}"
        if sender not in self._owners:
            return f"未授权（你的 id: {sender}）。请先在私聊发送 pa设主人 绑定主人。"

        if cmd == "pa设对象":
            self._target = arg or "她"
            _save_target(self._target)
            return f"当前对象：{self._target}"

        store = EvidenceStore(_db_path())
        with store:
            if cmd == "pa记":
                if not arg:
                    return "用法：pa记 内容"
                ev = store.add(self._target, arg, source="聊天")
                return f"已记 #{ev.id}"

            if cmd == "pa反馈":
                if not arg:
                    return "用法：pa反馈 内容"
                ev = store.add(self._target, arg, source="反馈")
                return f"已记反馈 #{ev.id}"

            if cmd == "pa时间线":
                rows = store.timeline(self._target, limit=20)
                if not rows:
                    return "（无记录）"
                lines = []
                for ev in reversed(rows):
                    note = f" | {ev.note}" if ev.note else ""
                    lines.append(f"#{ev.id} ({ev.source}) {ev.text}{note}")
                return chr(10).join(lines)

            if cmd == "pa确认":
                c = store.set_claim_status(int(arg), "confirmed")
                return f"已确认 #{c.id}"

            if cmd == "pa驳回":
                c = store.set_claim_status(int(arg), "rejected")
                return f"已驳回 #{c.id}"

            if cmd == "pa画像":
                engine = PersonaEngine(store, self._llm_fn(event))
                result = await engine.generate(self._target)
                if not result.claims:
                    return "没有生成任何结论（证据不足或模型未给出带引用的结论）"
                text = _format_claims(result.claims)
                if result.skipped:
                    text += chr(10) + f"（另有 {result.skipped} 条因无有效引用被跳过）"
                return text

            if cmd == "pa分析":
                if not arg:
                    return "用法：pa分析 情境"
                engine = PersonaEngine(store, self._llm_fn(event))
                result = await engine.analyze(self._target, arg)
                return _format_analysis(result)

        return "未知命令。" + chr(10) + HELP
