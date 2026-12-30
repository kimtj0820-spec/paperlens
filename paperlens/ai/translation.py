"""번역: 문단 묶음 나누기, 용어 목록, 흠 있는 문단 다시 하기. _cc_로 시작하는 것은 구독 길(체험판의 Gemini도).

- API 키 방식은 구조화 출력(output_config.format)으로 번역 JSON을 받고, 구독 길은 <<<s12>>>로 나눈 글을 받는다.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import re
from typing import Optional

from .. import config, langs
from ..i18n import msg as _msg
from ..jobs import in_thread, wait_out
from . import client, flaws, prompts, texts

log = logging.getLogger("paperlens.ai")


class BatchTooLong(client.AIError):
    """묶음이 너무 커서 못 함: 나눠서 다시 한다"""


def translate_system(settings: dict) -> str:
    lang = langs.output_lang(settings)
    if client.engine_of(settings) != "api":
        return prompts.get("TRANSLATE_RULES", lang) + "\n\n" + prompts.get("CC_TRANSLATE_OUTPUT", lang)
    return prompts.get("TRANSLATE_SYSTEM", lang)


def terms_for(segs: list[dict], terms: Optional[dict]) -> dict[str, str]:
    """내부 용어 목록 가운데 이 묶음의 글에 나오는 것만(지시문을 짧게). 앞쪽 낱말 경계만 봐서 복수형('blocked forces')도 걸린다"""
    if not terms:
        return {}
    text = " ".join(re.sub(r"<m>.*?</m>|<[^>]+>", " ", s["text"], flags=re.S) for s in segs).lower()
    return {en: ko for en, ko in terms.items() if re.search(r"(?<![a-z0-9])" + re.escape(en.lower()), text)}


def translate_user_text(segs: list[dict], prev_context: str, title: str, terms: Optional[dict] = None) -> str:
    seg_xml = "\n".join(f'<seg id="{s["id"]}" type="{s["kind"]}">{s["text"]}</seg>' for s in segs)
    user = f"<paper_title>{title}</paper_title>\n"
    used = terms_for(segs, terms)
    if used:
        user += "<terms>\n" + "\n".join(f"{en} => {ko}" for en, ko in used.items()) + "\n</terms>\n"
    if prev_context:
        user += f"<previous_context>\n{prev_context}\n</previous_context>\n"
    user += f"<segments>\n{seg_xml}\n</segments>"
    return user


_COLOR_ONLINE_RE = re.compile(r"\s*\(\s*(?:colou?r online|컬러 온라인판?|온라인(?:판)? 컬러(?:판)?)\s*\)", re.I)


def drop_color_online(ko: str) -> str:
    """캡션의 '(Color online)' 표시(인쇄판에서만 뜻이 있다)는 번역문에서 뺀다(2026-11-15 사용자 요청). 지시문에도 적었지만 모델이 옮겨 적은 것까지"""
    return _COLOR_ONLINE_RE.sub("", ko).strip()


async def translate_batch(
    segs: list[dict], prev_context: str, title: str, system_text: str, settings: dict, terms: Optional[dict] = None, on_seg=None
) -> tuple[dict[str, str], dict]:
    """await on_seg(문단 ID, 번역): 답을 받는 동안 한 문단이 끝날 때마다 부른다(같은 문단을 여러 번 부를 수 있다)"""
    if client.engine_of(settings) != "api":
        return await _cc_translate_batch(segs, prev_context, title, system_text, settings, terms, on_seg)
    # shortcut: API 키 방식은 JSON 답을 한꺼번에 받아 on_seg를 부르지 않는다(묶음마다 바뀜), 이 방식을 쓰는 사람이 생기면 흘려 받기로
    user = translate_user_text(segs, prev_context, title, terms)
    src_len = sum(len(s["text"]) for s in segs)
    params = client._params(
        settings,
        "translate",
        max_tokens=min(32000, 6000 + src_len * 2),
        system=[{"type": "text", "text": system_text, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user}],
        schema=prompts.TRANSLATE_SCHEMA,
    )
    cl = client.get_client()
    try:
        resp = await cl.messages.create(**params)
    except Exception as exc:
        raise client.friendly_error(exc, params["model"])
    usage = client.usage_dict(resp.usage, params["model"], settings)
    if resp.stop_reason == "refusal":
        raise client.AIError(_msg("translate.refused"), code=client.REFUSED)
    if resp.stop_reason == "max_tokens":
        raise BatchTooLong(_msg("cc.too_long", detail="max_tokens"))
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    try:
        data = json.loads(text)
    except Exception:
        raise client.AIError(_msg("translate.bad_json"))
    wanted = {s["id"] for s in segs}
    out = {}
    for it in data.get("items", []):
        sid = str(it.get("id", "")).strip()
        ko = str(it.get("ko", "")).strip()
        if sid in wanted and ko:
            out[sid] = ko
    return out, usage


def make_batches(segs: list[dict], max_chars: int) -> list[list[dict]]:
    batches: list[list[dict]] = []
    cur: list[dict] = []
    size = 0
    for s in segs:
        n = len(s["text"])
        new_section = s["kind"] == "heading" and size > max_chars * 0.5
        if cur and (size + n > max_chars or len(cur) >= 24 or new_section):
            batches.append(cur)
            cur, size = [], 0
        cur.append(s)
        size += n
    if cur:
        batches.append(cur)
    return batches


TERMS_MAX_CHARS = 150_000  # 용어를 고를 때 읽히는 본문 길이(긴 논문은 앞부분만: 용어는 대개 앞에서 다 나온다)
_TERM_LINE_RE = re.compile(r"^\s*(?:[-*•]\s*)?(.+?)\s*(?:=>|→|->)\s*(.+?)\s*$")


def parse_terms(text: str, lang: str = "ko") -> dict[str, str]:
    """'English term => 한국어' 줄들 → dict(영어 낱말이 든 줄만, 같은 용어는 처음 것).
    한국어가 아닌 출력은 원문이 한국어 등일 수 있어 왼쪽에 아무 글자 둘이면 된다"""
    out: dict[str, str] = {}
    seen: set[str] = set()
    for line in (text or "").splitlines():
        m = _TERM_LINE_RE.match(line)
        if not m:
            continue
        en, ko = m.group(1).strip(" `\"'*"), m.group(2).strip(" `\"'*")
        if en and ko and len(en) <= 80 and len(ko) <= 80 and re.search(r"[A-Za-z]{2}" if lang == "ko" else r"[^\W\d_]{2}", en) and en.lower() not in seen:
            out[en] = ko
            seen.add(en.lower())
    return out


def terms_hash(terms: dict) -> str:
    """번역에 쓴 용어 목록의 표시(translations.glossary_hash 칸): 용어 목록 없이 한 번역은 빈 값"""
    return hashlib.sha1(json.dumps(terms, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12] if terms else ""


async def ensure_terms(job, storage, paper: dict, structure: dict, settings: dict, again: bool = False) -> dict[str, str]:
    """번역 용어를 맞추는 내부 용어 목록: 논문마다 처음 번역할 때 한 번 만들어 terms.json에 둔다(구독으로, 화면에는 안 보임).
    만들지 못하면 빈 목록으로 번역을 그대로 한다. 맞출 용어가 없다는 답도 저장해 다시 묻지 않는다. again: 그 빈 목록만 다시 묻는다"""
    pid = paper["id"]
    lang = langs.output_lang(settings)
    terms = storage.paper_terms(pid, lang)
    if terms or (terms is not None and not again):
        return terms
    title = structure.get("title") or paper.get("title") or ""
    body = "\n\n".join(texts.rich_to_llm(s["text"]) for s in structure.get("segments", []) if s.get("translatable"))[:TERMS_MAX_CHARS]
    # 틀린 용어 하나가 모든 문단에 퍼지므로 요약과 같은 큰 모델로(논문마다 한 번뿐이다)
    if client.engine_of(settings) != "api":
        model, effort = client._cc_model(settings, "summary")
    else:
        from ..config import ENGINE_DEFAULTS

        model, effort = ENGINE_DEFAULTS["claude_code"]["models"]["summary"], ENGINE_DEFAULTS["claude_code"]["effort"]["summary"]
    job.progress(0, 0, _msg("translate.terms"))
    user = f"<paper_title>{title}</paper_title>\n<paper>\n{body}\n</paper>"
    system = prompts.get("TERMS_SYSTEM", lang)
    try:
        exe = await asyncio.to_thread(client.ensure_ready if config.DEMO else client.ensure_subscription, settings)  # 체험판은 Gemini, 아니면 늘 구독
        text, usage, _ = await client._llm().run(exe, model, effort, system, user, tag=pid)
    except Exception as e:  # 용어 목록은 번역을 돕기만 한다: 실패해도 번역은 한다
        log.warning("terms failed: %s", e)
        return {}
    if usage:
        job.add_usage(usage)
        await in_thread(storage.log_usage, pid, "translate", model, usage, usage.get("costUsd", 0.0))
    terms = parse_terms(text, lang)
    if terms or re.fullmatch(r"\W*none\W*", text, re.I):  # 그 밖의 답(빈 글, 거절, 어긋난 꼴)은 '용어 없음'이 아니라 AI의 실패다
        storage.save_paper_terms(pid, terms, lang)
    return terms


async def run_translation(job, storage, paper: dict, structure: dict, settings: dict, force: bool = False, pages: Optional[list[int]] = None) -> dict:
    pid = paper["id"]
    settings = dict(settings, _pid=pid)  # Claude Code 프롬프트 파일에 논문 ID 표시용
    all_segs = structure.get("segments", [])
    segs = [s for s in all_segs if s.get("translatable")]
    if pages:
        ps = set(pages)
        segs = [s for s in segs if s["page"] in ps]
    lang = langs.output_lang(settings)
    existing = storage.get_translations(pid, lang)
    if force:
        todo = segs
    else:
        # 흠이 있는 번역(한자가 섞임, 꼬리표가 남음, 메모, 다른 문단 것으로 밀림)도 다시 번역한다
        shifted = flaws.misplaced([s for s in all_segs if s.get("translatable")], {k: v["ko"] for k, v in existing.items()})
        todo = [s for s in segs if not existing.get(s["id"]) or existing[s["id"]]["hash"] != texts.src_hash(s) or flaws.flawed(s, existing[s["id"]]["ko"], lang) or s["id"] in shifted]
    if not todo:
        job.progress(len(segs), len(segs), _msg("translate.already"))
        return {"translated": 0, "failed": 0, "skipped": len(segs)}

    title = structure.get("title") or paper.get("title") or ""
    await asyncio.to_thread(client.ensure_ready, settings)  # 키/로그인이 없으면 여기서 바로 안내
    system_text = translate_system(settings)
    terms = await ensure_terms(job, storage, paper, structure, settings, again=force)
    th = terms_hash(terms)

    order = {s["id"]: i for i, s in enumerate(all_segs)}
    translatable_order = [s for s in all_segs if s.get("translatable")]
    pos_in_tr = {s["id"]: i for i, s in enumerate(translatable_order)}

    def prev_ctx(batch):
        i = pos_in_tr.get(batch[0]["id"], 0)
        prev = translatable_order[max(0, i - 2) : i]
        return "\n\n".join(texts.rich_to_llm(p["text"])[:1500] for p in prev)

    batches = make_batches(sorted(todo, key=lambda s: order[s["id"]]), settings["translation"]["batchChars"])
    total = len(todo)
    by_id = {s["id"]: s for s in todo}
    ok: set[str] = set()  # 이번에 저장한 문단
    model = settings["models"]["translate"]
    job.progress(0, total, _msg("translate.progress", done=0, total=total))
    suspect = lambda s, ko: flaws.flawed(s, ko, lang) or (lang == "ko" and flaws.left_english(s, ko))  # noqa: E731

    # DB 저장은 스레드에서(느린 디스크에서 한 번에 0.1초 넘게 앱 전체를 멈춘다). 묶음 안의 차례는 지키고, 끝나거나 멈춘 뒤에는 저장하지 않는다
    async def save(kos: dict[str, str]):
        await in_thread(storage.save_translations, pid, [(sid, texts.src_hash(by_id[sid]), drop_color_online(ko), model, th) for sid, ko in kos.items()], lang)
        ok.update(kos)
        job.progress(len(ok), total, _msg("translate.progress", done=len(ok), total=total))

    # AI를 쓸 수 없는데(처음 보는 한도 문구, 긴 장애) 남은 묶음을 헛되이 부르지 않는다: 연속으로 이만큼 아무것도 못 받으면 이 논문만 멈춘다(여러 편 묶음은 summaries.py가 따로 센다).
    # 혼잡은 엔진이 이미 여러 번 다시 한 뒤의 실패다. 함께 도는 묶음은 한 번의 장애에 모두 실패할 수 있으므로 그보다 하나 많게(그 뒤에 부른 것도 실패했다),
    # 하나씩 보낼 때도 잠깐의 실패 두세 번은 넘기게 적어도 4번
    give_up = max(4, settings["translation"]["concurrency"] + 1)
    lost = 0
    last: Optional[client.AIError] = None  # 마지막으로 부른 묶음의 오류
    why: dict[str, str] = {}  # 못 한 문단의 까닭

    async def do_batch(batch: list[dict], depth: int = 0):
        nonlocal lost, last
        if job.cancelled:
            return
        early: dict[str, str] = {}  # 답을 받는 동안 먼저 저장한 문단(화면이 한 문단씩 바뀐다)

        async def on_seg(sid: str, ko: str):
            # 흠이 보이는 것은 묶음이 끝난 뒤의 점검(다시 묻기)에 맡긴다
            if sid not in early and not suspect(by_id[sid], ko) and sid not in flaws.misplaced(batch, {**early, sid: ko}):
                early[sid] = ko
                await save({sid: ko})

        try:
            res, u = await translate_batch(batch, prev_ctx(batch), title, system_text, settings, terms, on_seg=on_seg)
            last = None if res else client.AIError(_msg("ai.empty"))
        except client.AIError as e:
            if e.fatal:
                raise
            res, u, last = dict(early), None, e
        failure = last  # last는 함께 도는 다른 묶음도 바꾼다
        if u:
            job.add_usage(u)
            await in_thread(storage.log_usage, pid, "translate", model, u, u["costUsd"])
        if failure:
            log.warning("batch failed: %s", failure)
            why.update({s["id"]: str(failure) for s in batch})
        split = isinstance(failure, BatchTooLong) and len(batch) > 1 and depth < 3
        if res:
            lost = 0
        elif not split and failure.code != client.REFUSED:  # 답하기를 거절한 것은 그 글만의 일이다
            lost += 1
            if lost >= give_up:
                raise failure
        if split:
            mid = len(batch) // 2
            await do_batch(batch[:mid], depth + 1)
            await do_batch(batch[mid:], depth + 1)
            return
        missing = [s for s in batch if s["id"] not in res]
        if missing and depth == 0 and len(missing) < len(batch) and not job.cancelled:
            # 일부 누락 → 누락분만 한 번 더
            try:
                res2, u2 = await translate_batch(missing, prev_ctx(missing), title, system_text, settings, terms)
                res.update(res2)
                job.add_usage(u2)
                await in_thread(storage.log_usage, pid, "translate", model, u2, u2["costUsd"])
            except client.AIError as e:
                if e.fatal:
                    raise
        shifted = flaws.misplaced(batch, res)
        odd =[s for s in batch if suspect(s, res.get(s["id"], "")) or s["id"] in shifted]
        if odd and depth == 0 and not job.cancelled:
            # 한자가 섞였거나 영어 구절·번역자 주석이 남은 문단만 한 번 더(깨끗하게 나온 것만 바꾼다)
            try:
                res2, u2 = await translate_batch(odd, prev_ctx(odd), title, system_text, settings, terms)
                res.update({s["id"]: res2[s["id"]] for s in odd if s["id"] in res2 and not suspect(s, res2[s["id"]])})
                job.add_usage(u2)
                await in_thread(storage.log_usage, pid, "translate", model, u2, u2["costUsd"])
            except client.AIError as e:
                if e.fatal:
                    raise
        # 다시 해도 메모이거나 다른 문단 것인 번역은 저장하지 않는다(빠진 문단으로 남아 '남은 문단 번역' 때 다시)
        shifted = flaws.misplaced(batch, res)
        good = {s["id"]: res[s["id"]] for s in batch if s["id"] in res and not flaws.rejected(s, res[s["id"]], lang) and s["id"] not in shifted}
        if not failure:
            why.update({s["id"]: _msg("translate.unusable") for s in batch if s["id"] not in good})
        if drop := [sid for sid in early if sid not in good]:  # 묶음을 다 받고 보니 밀린 것
            await in_thread(storage.drop_translations, pid, drop, lang)
            ok.difference_update(drop)
        if new := {sid: ko for sid, ko in good.items() if early.get(sid) != ko}:
            await save(new)

    sem = asyncio.Semaphore(settings["translation"]["concurrency"])

    async def guarded(b):
        async with sem:
            await do_batch(b)

    async def run_all(bs: list[list[dict]]):
        tasks = [asyncio.create_task(guarded(b)) for b in bs]
        try:
            await asyncio.gather(*tasks)
        except BaseException:
            for t in tasks:
                t.cancel()
            await wait_out(tasks)
            raise

    # 첫 묶음은 혼자 보내 프롬프트 캐시를 만든 다음, 나머지를 동시에 보낸다
    await do_batch(batches[0])
    await run_all(batches[1:])
    # 못 한 문단은 작은 묶음으로 한 번 더(AI 서버 혼잡으로 통째 실패한 묶음, 한 문단 때문에 막힌 묶음)
    if again := [s for b in batches for s in b if s["id"] not in ok]:
        await run_all(make_batches(again, settings["translation"]["batchChars"] // 4))
    if last and not ok:  # 하나도 못 했으면 '완료'가 아니다
        raise last
    failed = total - len(ok)
    msg = _msg("translate.done", n=len(ok))
    if failed:
        reasons = [why.get(s["id"], "") for s in todo if s["id"] not in ok]
        msg += _msg("translate.done_failed", n=failed, why=max(reasons, key=reasons.count))  # 가장 많은 까닭 하나
    job.progress(total, total, msg)
    return {"translated": len(ok), "failed": failed, "skipped": len(segs) - total}


_TR_SPLIT_RE = re.compile(r"^\s*<<<\s*(s\d+)\s*>>>\s*$", re.M)


_SEG_TAG_RE = re.compile(r"</?seg\b[^>]*>")


def parse_delimited(text: str, wanted: set) -> dict[str, str]:
    text = re.sub(r"^```[a-zA-Z]*\s*$", "", text or "", flags=re.M)
    parts = _TR_SPLIT_RE.split(text)
    out: dict[str, str] = {}
    for i in range(1, len(parts) - 1, 2):
        # 모델이 입력의 꼬리표를 따라 적기도 한다('…번역.</seg>')
        sid, body = parts[i], _SEG_TAG_RE.sub("", parts[i + 1]).strip()
        if sid in wanted and body and sid not in out:
            out[sid] = body
    return out


async def _cc_translate_batch(segs: list[dict], prev_context: str, title: str, system_text: str, settings: dict, terms: Optional[dict] = None, on_seg=None) -> tuple[dict[str, str], dict]:
    exe = await asyncio.to_thread(client.ensure_ready, settings)
    model, effort = client._cc_model(settings, "translate")
    user = translate_user_text(segs, prev_context, title, terms) + "\n\n" + texts._tag(langs.output_lang(settings), "translate_all")
    wanted = {s["id"] for s in segs}
    acc, seen, final = "", 0, None
    try:
        # aclosing: 저장하는 사이(on_seg)에 멈춰도 Claude 실행을 바로 끝낸다
        async with contextlib.aclosing(client._llm().stream(exe, model, effort, system_text, user, tag=settings.get("_pid", ""))) as stream:
            async for ev in stream:
                if ev["type"] == "_final":
                    final = ev
                elif ev["type"] == "text" and on_seg:
                    acc += ev["text"]
                    marks = list(_TR_SPLIT_RE.finditer(acc))
                    if len(marks) > seen:  # 새 <<<ID>>>가 나왔다 = 그 앞 문단까지는 다 받았다
                        seen = len(marks)
                        for sid, ko in parse_delimited(acc[: marks[-1].start()], wanted).items():
                            await on_seg(sid, ko)
    except Exception as e:
        err = client._cc_err(e)
        raise BatchTooLong(str(err), code=err.code) if err.code == client.TOO_LONG else err
    if final is None:
        raise client.AIError(_msg("cc.no_result"))
    return parse_delimited(final["text"], wanted), final["usage"]
