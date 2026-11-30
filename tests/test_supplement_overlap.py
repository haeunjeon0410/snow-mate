"""보충 자료가 강의안을 얼마나 그대로 옮겼는지 재는 스크립트(eval/supplement_overlap.py)가 맞게 센다.
합격 기준: ① 강의안 쪽 글을 그대로 옮긴 항목은 옮김률 0.8 이상, 「거의 옮김」으로 센다 ② 교수님 설명을 글로 풀어 쓴 항목은 강의안 옮김률이 0.4 미만
③ 근거 표기(「N쪽」, 「m:ss」)를 그 쪽·대본 구간의 글로 찾는다 ④ 소제목 줄은 세지 않는다 ⑤ 대본 있는 강의와 강의안만 있는 강의를 나눠 센다."""
import json

import pytest

from conftest import fake_embed
from eval import supplement_overlap as ov
from server import corpus

P1 = "리스이용자는 리스개시일에 사용권자산과 리스부채를 인식한다. 리스부채는 지급되지 않은 리스료의 현재가치로 측정한다."
P2 = "단기리스와 소액기초자산 리스는 인식면제를 선택할 수 있다."
SPEECH = "자 여기서 중요한 건요 리스부채를 잴 때 아직 안 낸 리스료만 할인한다는 거예요 이미 낸 건 빼고요 그래서 현재가치로 잡는 거죠"


def _put(vid, week, kind_chunks, p):
    for kind, chunks in kind_chunks.items():
        corpus.save_chunks(vid, f"{week}-lease", kind, chunks, fake_embed([c["text"] for c in chunks]), p)
    corpus.set_meta(vid, course="c1", course_title="재무회계", week=week, path=p)


def _sup(vid, points, p):
    with corpus.connect(p) as con:
        con.execute("INSERT INTO supplements(video_id, label, title, body, created) VALUES (?,?,?,?,?)",
                    (vid, "리스", "리스 보충", json.dumps({"points": points}, ensure_ascii=False), "2026-11-30"))


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "t.db"
    slides = [{"page": 1, "text": P1}, {"page": 2, "text": P2}, {"page": 3, "text": "금융리스와 운용리스의 분류 기준"}]
    _put("w10", 10, {"slide": slides, "speech": [{"start": 125.0, "end": 185.0, "text": SPEECH}]}, p)
    _put("w11", 11, {"slide": slides}, p)
    _sup("w10", [{"text": "리스", "sources": ["1쪽", "2:05"], "head": True},
                 {"text": P1, "sources": ["1쪽"]},
                 {"text": "리스부채를 계산할 때는 아직 지급하지 않은 리스료만 할인해 현재가치로 잡는다.", "sources": ["2:05", "2쪽"]}], p)
    _sup("w11", [{"text": "단기리스와 소액기초자산 리스는 인식면제를 선택할 수 있다.", "sources": ["2쪽"]}], p)
    return p


def test_copied_and_paraphrased_points(db):
    res = ov.measure(ov.stored("c1", db), db)
    w10 = next(r for r in res["rows"] if r["video_id"] == "w10")
    copied, spoken = w10["points"]                                     # ④ 소제목 줄은 빠졌다
    assert copied["slide"] >= 0.8 and copied["slide_run"] >= 40        # ①
    assert spoken["slide"] < 0.4 and spoken["speech"] is not None      # ② ③ 「2:05」를 대본 구간으로 찾았다
    assert w10["transcript"] is True


def test_split_by_transcript(db):
    res = ov.measure(ov.stored("c1", db), db)
    assert res["with_transcript"]["points"] == 2 and res["with_transcript"]["copied"] == 1
    assert res["slides_only"]["points"] == 1 and res["slides_only"]["copied"] == 1      # ⑤
    assert res["total"]["copied"] == 2


def test_baseline_uses_uncited_pages_only(db):
    slides, speech = ov.lecture_texts("w10", db)
    p = ov.score_point(P2, ["1쪽"], slides, speech)
    assert p["slide"] < 0.4 and p["base"] >= 0.8                      # 근거로 단 쪽은 다른데 다른 쪽에 그대로 있으면 바탕값이 높다


def test_one_page_copies_and_points_that_answer_no_question(db):
    """「질문에 맞춘 재구성」의 두 신호: 강의안 한 쪽만 근거인데 옮긴 항목, 답한 질문(q)이 비어 있는 항목. q 칸이 없는 예전 자료는 따로 센다."""
    _sup("w11", [{"text": P1, "sources": ["1쪽"], "q": []},                                        # 한 쪽만 근거, 그대로 옮김, 답한 질문 없음
                 {"text": P1, "sources": ["1쪽", "2쪽"], "q": ["리스부채는 어떻게 재나요?"]},          # 옮겼지만 두 쪽을 엮었다
                 {"text": "인식면제는 선택이다.", "sources": ["2쪽"], "q": ["면제는 의무인가요?"]}], db)
    res = ov.measure([r for r in ov.stored("c1", db) if r["video_id"] == "w11" and len(r["points"]) == 3], db)["total"]
    assert res["points"] == 3 and res["copied"] == 2 and res["one_page_copied"] == 1
    assert res["no_question"] == 1 and res["q_unknown"] == 0
    old = ov.measure(ov.stored("c1", db), db)["with_transcript"]                                   # w10은 q 칸이 생기기 전의 자료
    assert old["q_unknown"] == 2 and old["no_question"] == 0 and old["one_page_copied"] == 1


def test_drafts_json(db, tmp_path):
    f = tmp_path / "g.json"
    f.write_text(json.dumps({"rows": [{"video_id": "w11", "texts": [{"text": P2, "sources": ["2쪽"], "flag": None}]}]}, ensure_ascii=False), encoding="utf-8")
    res = ov.measure(ov.drafts(str(f), db), db)
    assert res["total"]["copied"] == 1 and res["rows"][0]["week"] == 11
