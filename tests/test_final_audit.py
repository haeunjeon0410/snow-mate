"""제출 전 점검(12/09)에서 찾아 고친 것들. 합격 기준은 각 시험의 이름과 주석에 적었다.
① 고쳐서 다시 올린 보충 자료는 새 글로 근거가 된다 ② 대소문자만 바꾼 번호로 남의 쪽 그림을 덮어쓸 수 없다 ③ /ingest도 본문 상한이 있다
④ 답이 근거의 이름표(쪽 번호·시점)를 옮겨 적어도 그 문장이 빠지지 않는다 ⑤ 꼬리 질문의 답이 검사로 다 빠져도 「근거 없음 + Q&A」로 되돌리지 않는다
⑥ 강의자료·대본이 새로 준비되면 학기 집계가 바뀐다 ⑦ 강의 고르기의 질문 수는 리포트와 같은 기준으로 센다 ⑧ 빈 용어 목록은 저장하지 않는다
⑨ 풀면 터무니없이 커지는 PowerPoint는 받지 않는다 ⑩ 모델이 낸 표·그래프의 모양이 어긋나도 넘어지지 않는다 ⑪ 끊긴 답 끝에 목록 번호만 남지 않는다"""
import io
import re
import zipfile

import pytest
from fastapi.testclient import TestClient

from conftest import fake_embed
from server import ask as ask_mod
from server import config, corpus, gateway, office, slides, supplement, terms
from server.main import app


def _seg(text, n=3):
    return [{"start": i * 10.0, "end": i * 10.0 + 10.0, "text": f"{text} {i}"} for i in range(n)]


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    p = tmp_path / "t.db"
    for vid, title, week, text in [("w3", "3-dynamic_programming", 3, "동적 계획법 은 작은 문제 의 답 을 표 에 저장 한다"),
                                   ("w4", "4-greedy", 4, "탐욕 알고리즘 은 지금 가장 좋아 보이는 것 을 고른다")]:
        ch = corpus.chunk_segments(_seg(text))
        corpus.save_chunks(vid, title, "speech", ch, fake_embed([c["text"] for c in ch]), p)
        corpus.set_meta(vid, course="c1", course_title="알고리즘", week=week, path=p)
    return p


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "api.db")
    monkeypatch.setattr(slides, "IMAGE_DIR", tmp_path / "slides")
    monkeypatch.setattr(gateway, "embed", fake_embed)
    monkeypatch.setattr(config, "INSTRUCTOR_KEY", "test-key")
    from server import main, vision
    monkeypatch.setattr(vision, "describe_page", lambda png: "")
    main._hits.clear()
    return TestClient(app)                                       # 접근 코드 없는 학생


def _pdf(text="Marginal cost is the extra cost of one more unit of output in a market"):
    import pymupdf
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 100), text, fontsize=12)
    data = doc.tobytes()
    doc.close()
    return data


def test_a_republished_supplement_is_evidence_with_its_new_text(db):
    """번호(sid)와 항목 수가 그대로여도 메모리의 예전 글이 아니라 고친 글을 준다."""
    old = "메모이제이션 은 계산 한 값 을 기억 한다"
    supplement.save("w3", "메모이제이션", "정리", [{"text": old, "sources": []}], db, embedder=fake_embed)
    first = corpus.load_supplements("c1", db)[0]
    assert len(first) == 1 and old in first[0]["text"]
    supplement.save("w3", "메모이제이션", "고친 정리", [{"text": "부분 문제 의 답 을 표 에 적어 둔다", "sources": []}], db, embedder=fake_embed)
    again = corpus.load_supplements("c1", db)[0]
    assert len(again) == 1 and "표 에 적어 둔다" in again[0]["text"] and old not in again[0]["text"]
    assert again[0]["title"] == "고친 정리"


def test_a_case_variant_id_cannot_replace_prepared_slides(client, tmp_path):
    """DB는 대소문자를 가리지만 윈도우의 쪽 그림 폴더는 같은 자리다: 다른 철자의 번호는 받지 않는다."""
    headers = {"Content-Type": "application/pdf"}
    assert client.post("/ingest/pdf", params={"video_id": "abc123"}, content=_pdf(), headers=headers).json()["status"] == "ingested"
    page = slides.page_image_path("abc123", 1)
    before = page.read_bytes()
    evil = client.post("/ingest/pdf", params={"video_id": "ABC123"}, content=_pdf("Totally different content for the attack"), headers=headers)
    assert evil.status_code == 400
    assert page.read_bytes() == before                           # 쪽 그림은 그대로
    assert client.post("/ingest/pdf", params={"video_id": "SUP-abc123-1"}, content=_pdf(), headers=headers).status_code == 400      # 보충 자료 폴더 이름도 철자를 가리지 않고 막는다
    assert client.post("/ingest/pdf", params={"video_id": "abc123"}, content=_pdf(), headers=headers).json()["status"] == "exists"  # 같은 철자는 예전처럼


def test_raw_ingest_has_a_body_cap_before_the_access_check(client):
    big = b'{"video_id": "x", "title": "", "segments": [' + b"0," * (5 * 1024 * 1024) + b"0]}"
    assert client.post("/ingest", content=big, headers={"Content-Type": "application/json"}).status_code == 413
    assert client.post("/ingest", json={"video_id": "x", "title": "", "segments": []}).status_code == 401      # 작은 본문은 접근 코드 확인까지 간다


def test_a_sentence_quoting_the_evidence_label_is_kept(db):
    """「12:30 부근에서 …」처럼 서버가 근거에 붙인 시점을 옮겨 적은 문장: 그 숫자는 근거 글에 없지만 지어낸 것이 아니다."""
    def llm(messages):
        user = messages[-1]["content"]
        at = re.search(r"\[S1\] \(교수님 설명 (\d+:\d+)~(\d+:\d+)\)", user)
        return f"{at.group(2)} 부근에서 동적 계획법 은 작은 문제 의 답 을 표 에 저장 한다 고 설명합니다. [S1]"
    r = ask_mod.ask("w3", 5.0, "동적 계획법 은 답 을 어디 에 저장 하나요", embedder=fake_embed, llm=llm, db_path=db)
    assert not r["insufficient"] and "부근에서" in r["answer"] and r["sources"]


def test_a_follow_up_whose_answer_is_all_trimmed_is_not_sent_to_the_board(db):
    r = ask_mod.ask("w3", 5.0, "동적 계획법 은 답 을 어디 에 저장 하나요", mode="example", embedder=fake_embed, db_path=db,
                    llm=lambda messages: "예를 들어 ZEBRACORP 회사가 77777 원을 낸다.")
    assert r["answer"] == ask_mod.FOLLOWUP_EMPTY and not r["insufficient"] and not r.get("draft")


def test_course_version_changes_when_material_is_prepared(db):
    before = corpus.course_version("c1", db)
    ch = [{"page": 1, "text": "탐욕 알고리즘 정리"}]
    corpus.save_chunks("w4", "4-greedy", "slide", ch, fake_embed([c["text"] for c in ch]), db)
    assert corpus.course_version("c1", db) != before


def test_the_lecture_picker_counts_questions_like_the_report(db):
    corpus.log_question("w3", 3.0, "동적 계획법 이 뭐예요", "answered", 0.6, "2026-12-01", db)
    corpus.log_question("w3", 4.0, None, "answered", 0.6, "2026-12-01", db)          # 가리지 못해 글 없이 남긴 질문: 리포트는 세지 않는다
    n = {v["video_id"]: v["questions"] for v in corpus.list_videos("c1", db)}
    assert n["w3"] == len(corpus.load_questions("w3", db)) == 1


def test_an_empty_glossary_is_not_stored(db):
    ch = [{"page": 1, "text": "리스료 와 리스부채 " * 60}]
    corpus.save_chunks("w3", "3-dynamic_programming", "slide", ch, fake_embed([c["text"] for c in ch]), db)
    calls = []
    assert terms.glossary("w3", chat=lambda m, **k: calls.append(1) or "", db_path=db) == []
    assert terms.glossary("w3", chat=lambda m, **k: calls.append(1) or "리스료\n리스부채", db_path=db) == ["리스료", "리스부채"]
    assert len(calls) == 2


def test_a_powerpoint_that_unpacks_too_big_is_refused(monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("ppt/slides/slide1.xml", "<x/>")
        z.writestr("ppt/media/big.bin", b"\0" * (2 * 1024 * 1024))
    data = buf.getvalue()
    assert office.sniff(data) == "pptx"
    monkeypatch.setattr(office, "MAX_UNZIPPED_BYTES", 1024 * 1024)
    assert office.sniff(data) is None


def test_mis_shaped_tables_and_charts_from_the_model_do_not_crash():
    pool = [{"text": "리스료 100 200 300"}]
    assert supplement.clean_table({"header": ["가", "나"], "rows": {"0": ["a", "b"]}}, pool, "주제", False)[0] is None
    assert supplement.clean_table({"header": {"a": 1}, "rows": []}, pool, "주제", False)[0] is None
    assert supplement.clean_chart({"labels": ["a", "b"], "series": [["x", 1]]}, pool, "주제", False) == (None, [])
    assert supplement.clean_chart({"labels": {"a": 1}, "series": {"values": [1, 2]}}, pool, "주제", False) == (None, [])
    assert supplement._as_list({"a": 1}) == [] and supplement._as_list([1]) == [1]


def test_a_cut_answer_does_not_end_with_a_bare_list_number():
    assert ask_mod.cut_incomplete("순서는 다음과 같다. 1. 먼저 식별한다. 2. 다음으") == "순서는 다음과 같다. 1. 먼저 식별한다."
    assert ask_mod.cut_incomplete("값은 3.5이다. 그리고 다음으") == "값은 3.5이다."


# ---- 둘째 묶음 (12/09): 색인 경합, 질문 정돈 저장, 스트림 401 ----
def test_a_late_embedding_of_the_old_text_does_not_replace_the_new_one(db):
    """같은 번호로 연달아 올렸을 때, 늦게 끝난 예전 글의 임베딩은 버린다."""
    sid = supplement.save("w3", "메모이제이션", "정리", [{"text": "부분 문제 의 답 을 표 에 적어 둔다", "sources": []}], db, embedder=fake_embed)
    stale_turn = supplement._index_turn[sid] - 1
    supplement._index(sid, "w3", ["예전 글 이다"], fake_embed, db, stale_turn)
    texts = [c["text"] for c in corpus.load_supplements("c1", db)[0]]
    assert len(texts) == 1 and "표 에 적어 둔다" in texts[0]


def test_a_question_the_model_cannot_tidy_is_settled_after_two_tries(tmp_path, monkeypatch):
    """한 문장을 끝내 정돈하지 못해도 두 번 뒤에는 원문으로 정한다: 그 강의의 집계가 저장되지 못하고 열 때마다 모델을 부르지 않게."""
    from server import tidy
    db = tmp_path / "t.db"
    monkeypatch.setattr(tidy, "_strikes", {})
    calls = []

    def chat(messages):
        calls.append(messages[-1]["content"])
        n = len(messages[-1]["content"].splitlines())
        return json_dump(["정돈한 문장입니다."] + ["여러\n줄"] * (n - 1))
    texts = ["리스기간 뭐임", "이거 왜 n제곱임??"]
    assert tidy.tidy_many(texts, chat=chat, db_path=db)["이거 왜 n제곱임??"] == "이거 왜 n제곱임??"
    assert not tidy.all_done(texts, db)                                   # 한 번은 다시 시도하게 둔다
    tidy.tidy_many(texts, chat=chat, db_path=db)
    assert tidy.all_done(texts, db)
    tidy.tidy_many(texts, chat=chat, db_path=db)
    assert len(calls) == 2                                                # 셋째에는 모델을 부르지 않는다


def json_dump(x):
    import json
    return json.dumps(x, ensure_ascii=False)


def test_the_answer_stream_retries_a_single_401(monkeypatch):
    import contextlib

    class Resp:
        def __init__(self, code, lines=()):
            self.status_code, self._lines, self.text = code, lines, "no"

        def iter_lines(self):
            yield from self._lines

        def read(self):
            return b""
    ok_lines = ['data: {"choices": [{"delta": {"content": "답"}, "finish_reason": null}]}', "data: [DONE]"]
    monkeypatch.setattr(config, "API_KEY", "test")
    monkeypatch.setattr(gateway.time, "sleep", lambda s: None)
    replies = iter([Resp(401), Resp(200, ok_lines)])
    monkeypatch.setattr(gateway._client, "stream", lambda *a, **kw: contextlib.nullcontext(next(replies)))
    assert "".join(gateway.chat_stream([{"role": "user", "content": "x"}])) == "답"
    always = iter([Resp(401)] * 5)
    monkeypatch.setattr(gateway._client, "stream", lambda *a, **kw: contextlib.nullcontext(next(always)))
    with pytest.raises(gateway.GatewayError, match="401"):
        list(gateway.chat_stream([{"role": "user", "content": "x"}]))
