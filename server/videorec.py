"""보충 강좌 추천: 학생들이 더 알고 싶어한 주제에 교수님이 보충으로 올릴 만한 다른 대학 공개 강의(KOCW)를 골라 준다.
- 후보: KOCW 검색(주제 이름의 핵심 낱말)에 나온 강좌들. KOCW는 숙명 도서관 「동영상강좌」 목록에 있는 대학 공개 강의 서비스다.
  KOCW 검색은 낱말을 모두 포함한 강좌만 찾아서 주제 이름 전체로는 거의 안 나온다(「리스의 개념과 중요성」 0건, 「리스」 33건, 11/25 확인).
- 순서: 그 주제에서 학생들이 한 질문(대표 질문과 예시)과 강좌 이름·소개가 얼마나 가까운지(임베딩 코사인)로 매기고 위의 몇 개만 보인다.
  검색 순서(인기순)를 그대로 쓰면 주제와 먼 강좌가 위에 오는 일이 있다.
- KOCW에 보내는 것은 핵심 낱말 하나뿐이다(학생 질문 글은 보내지 않는다). 결과는 주제마다 저장해 두고 며칠 동안 다시 쓴다.
- 모델 호출은 없고 임베딩만 한 번 쓴다(후보 수만큼)."""
import hashlib
import html as _html
import json
import logging
import re
import time
import urllib.parse
import urllib.request

import numpy as np

from . import corpus, gateway

_log = logging.getLogger("uvicorn.error")
KOCW = "https://www.kocw.net"
TOP = 3                                   # 보일 강좌 수
MAX_CANDIDATES = 12                       # 순서를 매길 후보 수 (임베딩 비용)
KEEP_DAYS = 7                             # 저장한 추천을 다시 쓰는 기간
VERSION = "1"
GENERIC = set("개념 중요성 이해 원리 방법 정리 기초 활용 차이 비교 구조 문제 실습 구현 질문 문의 오류 관련 기준 범위 대상 종류 특징 과정 의미 분석 화면 강의 및 기본 응용 예제".split())
_ITEM = re.compile(r'<strong\s*><a href="(/home/cview\.do\?cid=[0-9a-f]+)">(.*?)</a>.*?<!--\s*\[[^|]*\|(\d{4})?', re.S)


def key_term(label: str) -> str:
    """검색어: 주제 이름에서 조사와 두루 쓰는 말을 뺀 핵심 낱말 하나(첫 낱말이 두 글자 이하면 둘). 확장의 같은 규칙과 맞춘다."""
    words = [w for w in re.split(r"\s+", re.sub(r"[()「」『』,·:]", " ", label)) if w]
    words = [re.sub(r"(의|과|와|을|를|은|는|에|로)$", "", w) if len(w) > 2 else w for w in words]
    words = [w for w in words if w not in GENERIC]
    if not words:
        return label
    return f"{words[0]} {words[1]}" if len(words[0]) <= 2 and len(words) > 1 else words[0]


def _text(s: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def parse(page: str) -> list[dict]:
    """KOCW 검색 결과 쪽에서 강좌들 [{title, school, prof, year, url, desc}] (같은 강좌는 한 번)."""
    out, seen = [], set()
    blocks = page.split('class="photoStyle"')[1:]
    for b in blocks:
        m = _ITEM.search(b)
        if not m or m.group(1) in seen:
            continue
        seen.add(m.group(1))
        school = re.search(r'<span class="first-child">(.*?)</span>', b, re.S)
        prof = re.search(r'<span name="spProfessorName">(.*?)</span>', b, re.S)
        desc = re.search(r'<dd class="dd680">(.*?)</dd>', b, re.S)
        out.append({"title": _text(m.group(2)), "url": KOCW + m.group(1), "year": m.group(3) or "",
                    "school": _text(school.group(1)) if school else "", "prof": _text(prof.group(1)) if prof else "",
                    "desc": _text(desc.group(1))[:300] if desc else ""})
    return out


def fetch(term: str) -> list[dict]:
    req = urllib.request.Request(f"{KOCW}/home/search/search.do?query={urllib.parse.quote(term)}", headers={"User-Agent": "Mozilla/5.0 (course-tool)"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return parse(r.read().decode("utf-8", "replace"))


def recommend(label: str, questions: list[str], *, embedder=None, fetcher=None, db_path=None, now=None) -> dict:
    """{term, items: [{title, school, prof, year, url}]}: 이 주제에 보충으로 올릴 만한 KOCW 강좌 몇 개. 실패하면 items가 빈 목록."""
    now = now or time.time()
    qs = [q for q in questions if q][:5]
    key = "videorec:%s:%s" % (VERSION, hashlib.sha1(json.dumps([label, qs], ensure_ascii=False).encode()).hexdigest()[:20])
    hit = corpus.cache_get(key, db_path)
    if hit:
        got = json.loads(hit)
        if now - got.get("at", 0) < KEEP_DAYS * 86400:
            return {"term": got["term"], "items": got["items"]}
    term = key_term(label)
    try:
        cands = (fetcher or fetch)(term)
        if not cands and " " in term:                                   # 두 낱말로 하나도 없으면 첫 낱말로
            term = term.split()[0]
            cands = (fetcher or fetch)(term)
    except Exception:
        _log.exception("KOCW에서 강좌를 받지 못했어요: %s", term)
        return {"term": term, "items": []}
    cands = cands[:MAX_CANDIDATES]
    if not cands:
        return {"term": term, "items": []}
    topic = f"{label}: " + " / ".join(qs) if qs else label
    try:
        vecs = (embedder or gateway.embed)([topic] + [f"{c['title']}. {c['desc']}" for c in cands])
        sims = np.asarray(vecs[1:]) @ np.asarray(vecs[0])
        order = np.argsort(-sims)
    except Exception:
        _log.exception("추천 순서를 매기지 못해 검색 순서를 써요: %s", term)
        order = range(len(cands))
    items = [{k: cands[i][k] for k in ("title", "school", "prof", "year", "url")} for i in list(order)[:TOP]]
    corpus.cache_put(key, json.dumps({"at": now, "term": term, "items": items}, ensure_ascii=False), db_path)
    return {"term": term, "items": items}
