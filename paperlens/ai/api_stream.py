"""API 키 방식의 스트리밍(요약·질문·선택 번역 공통): 텍스트 블록 + 인용 → 마크다운 + 인용 목록."""

from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator, Optional

from . import client


class AnswerBuilder:
    def __init__(self, docsegs: list[dict]):
        self.docsegs = docsegs
        self.blocks: list[dict] = []  # {"text":..., "cites":[n...]}
        self.citations: list[dict] = []  # {"n", "seg", "page", "quote"}
        self._by_seg: dict[str, int] = {}

    def start_block(self):
        self.blocks.append({"text": "", "cites": []})

    def add_text(self, t: str):
        if not self.blocks:
            self.start_block()
        self.blocks[-1]["text"] += t

    def add_citation(self, c: Any) -> Optional[dict]:
        ctype = getattr(c, "type", None) or (c.get("type") if isinstance(c, dict) else None)
        if ctype != "content_block_location":
            return None
        start = getattr(c, "start_block_index", None)
        end = getattr(c, "end_block_index", None)
        quote = getattr(c, "cited_text", "") or ""
        if start is None:
            return None
        end = end if end and end > start else start + 1
        out = None
        for idx in range(start, min(end, start + 3)):
            if idx < 0 or idx >= len(self.docsegs):
                continue
            d = self.docsegs[idx]
            n = self._by_seg.get(d["seg"])
            if n is None:
                n = len(self.citations) + 1
                self._by_seg[d["seg"]] = n
                self.citations.append({"n": n, "seg": d["seg"], "page": d["page"], "quote": (quote or d["text"])[:600]})
            if not self.blocks:
                self.start_block()
            if n not in self.blocks[-1]["cites"]:
                self.blocks[-1]["cites"].append(n)
            out = self.citations[n - 1]
        return out

    def markdown(self) -> str:
        parts = []
        for b in self.blocks:
            t = b["text"]
            if b["cites"]:
                stripped = t.rstrip()
                tail = t[len(stripped) :]
                t = stripped + "".join(f"[[c:{n}]]" for n in b["cites"]) + tail
            parts.append(t)
        return "".join(parts)


async def stream_message(params: dict, builder: AnswerBuilder, settings: dict) -> AsyncIterator[dict]:
    """Claude 스트리밍 → 화면용 이벤트. 마지막에 {'type':'_final', 'usage':..., 'stop':...}."""
    cl = client.get_client()
    model = params["model"]
    try:
        async with cl.messages.stream(**params) as stream:
            async for ev in stream:
                et = getattr(ev, "type", "")
                if et == "content_block_start":
                    cb = ev.content_block
                    if cb.type == "thinking" or cb.type == "redacted_thinking":
                        yield {"type": "status", "status": "thinking"}
                    elif cb.type == "text":
                        builder.start_block()
                        yield {"type": "status", "status": "writing"}
                elif et == "text":
                    builder.add_text(ev.text)
                    yield {"type": "text", "text": ev.text, "block": len(builder.blocks) - 1}
                elif et == "citation":
                    c = builder.add_citation(ev.citation)
                    if c:
                        yield {"type": "cite", "citation": c, "block": len(builder.blocks) - 1}
            final = await stream.get_final_message()
    except client.AIError:
        raise
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        raise client.friendly_error(exc, model)
    usage = client.usage_dict(final.usage, model, settings)
    yield {"type": "_final", "usage": usage, "stop": final.stop_reason}
