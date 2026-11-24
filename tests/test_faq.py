"""자주 나오는 질문 (server/faq.py, /lecture/{id}/faq): 강의 근거로 만들고, 교수자가 고친 항목은 다시 만들어도 남고, 대본이 생기면 AI 항목을 다시 만든다."""
import json

from conftest import fake_embed
from server import corpus, faq


def _slides(db, vid="v1"):
    ch = [{"kind": "slide", "page": 1, "text": "리스 기간은 해지불능기간에 연장선택권 기간을 더한다"}]
    corpus.save_chunks(vid, "리스", "slide", ch, fake_embed([c["text"] for c in ch]), db)


def _speech(db, vid="v1"):
    ch = [{"start": 0.0, "end": 60.0, "text": "금융리스는 위험과 보상이 이전되는 리스예요"}]
    corpus.save_chunks(vid, "리스", "speech", ch, fake_embed([c["text"] for c in ch]), db)


def _llm(items, calls):
    def chat(m):
        calls.append(m[-1]["content"])
        return json.dumps(items, ensure_ascii=False)
    return chat


def test_generates_once_from_slides_then_again_when_transcript_arrives(tmp_path):
    db = tmp_path / "d.db"; _slides(db); calls = []
    llm = _llm([{"q": "리스 기간은 어떻게 정하나요?", "a": "해지불능기간에 연장선택권 기간을 더해요."}], calls)
    out = faq.items("v1", llm=llm, db_path=db)
    assert [i["q"] for i in out] == ["리스 기간은 어떻게 정하나요?"] and not out[0]["prof"]
    faq.items("v1", llm=llm, db_path=db)
    assert len(calls) == 1                                                   # 저장분을 쓴다
    _speech(db)
    faq.items("v1", llm=llm, db_path=db)
    assert len(calls) == 2 and "[교재]" in calls[-1]                         # 대본이 생기면 대본과 교재로 다시 만든다


def test_professor_edits_survive_regeneration(tmp_path):
    db = tmp_path / "d.db"; _slides(db); calls = []
    faq.items("v1", llm=_llm([{"q": "AI 질문인가요?", "a": "리스 기간 설명이에요."}], calls), db_path=db)
    faq.save("v1", [{"q": "교수님 질문인가요?", "a": "교수님이 쓴 답이에요.", "prof": True}, {"q": "AI 질문인가요?", "a": "리스 기간 설명이에요.", "prof": False}], db)
    out = faq.generate("v1", llm=_llm([{"q": "교수님 질문인가요", "a": "중복이에요."}, {"q": "새 질문인가요?", "a": "리스 설명이에요."}], calls), db_path=db)
    assert [(i["q"], i["prof"]) for i in out] == [("교수님 질문인가요?", True), ("AI 질문인가요?", True), ("새 질문인가요?", False)]      # 교수님이 저장한 목록은 고치지 않은 항목까지 모두 남고, 같은 질문은 빠진다


def test_unsupported_numbers_are_trimmed_and_no_material_gives_empty(tmp_path):
    db = tmp_path / "d.db"; _slides(db)
    out = faq.items("v1", llm=_llm([{"q": "기간은요?", "a": "해지불능기간을 써요. 보통 37년이에요."}], []), db_path=db)
    assert out[0]["a"] == "해지불능기간을 써요."                              # 근거에 없는 숫자가 든 문장은 뺀다
    assert faq.items("none", llm=_llm([], []), db_path=db) == []


def test_api_routes(monkeypatch):
    from fastapi.testclient import TestClient
    from server import config, main
    monkeypatch.setattr(config, "INSTRUCTOR_KEY", "test-key")
    monkeypatch.setattr(faq, "items", lambda vid, **kw: [{"id": 1, "q": "Q?", "a": "A.", "prof": False}])
    student = TestClient(main.app)
    monkeypatch.setattr(main.corpus, "video_known", lambda vid: vid == "v1")
    assert student.get("/lecture/v1/faq").json()["items"][0]["q"] == "Q?"          # 학생에게 열린 경로
    assert student.get("/lecture/unknown/faq").json()["items"] == []               # 서버가 모르는 영상은 학생 경로로 만들지 않는다 (크레딧)
    assert student.post("/lecture/v1/faq", json={"items": []}).status_code == 401   # 고치기는 교수자만
    prof = TestClient(main.app, headers={"X-Snowmate-Key": "test-key"})
    assert prof.post("/lecture/v1/faq", json={"items": [{"q": " ", "a": "x"}]}).status_code == 422      # 빈 질문은 받지 않는다


def test_video_without_material_uses_same_week_course_slides(tmp_path):
    db = tmp_path / "d.db"
    ch = [{"kind": "slide", "page": 1, "text": "리스부채는 미래 리스료의 현재가치로 측정한다"}]
    corpus.save_chunks("pdf-c1-9", "19장 리스", "slide", ch, fake_embed([c["text"] for c in ch]), db)
    corpus.set_meta("pdf-c1-9", course="c1", week=11, title="19장 리스", path=db)
    calls = []
    out = faq.items("new-video", llm=_llm([{"q": "리스부채는 어떻게 측정하나요?", "a": "미래 리스료의 현재가치로 측정해요."}], calls), db_path=db, course="c1", week=11)
    assert out and "리스부채" in calls[-1]                                     # 영상에 자료가 없어도 같은 강좌·주차의 강의자료로 만든다
    _speech(db, "new-video")
    faq.items("new-video", llm=_llm([{"q": "금융리스는 무엇인가요?", "a": "위험과 보상이 이전되는 리스예요."}], calls), db_path=db)
    assert len(calls) == 2                                                     # 그 영상의 대본이 생기면 다시 만든다
