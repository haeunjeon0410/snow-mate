"""피드백 3차(11/26): 보충 자료는 강의의 끝맺음을 따르고 강의 시점을 쓰지 않는다, 학기말 제안은 정중한 청유형."""
import json

import pymupdf

from conftest import fake_embed
from server import ask, corpus, semester, supplement, supplement_pdf

CLUSTER = {"label": "종료 조건", "size": 6, "representative": "종료 조건 이 없으면 어떻게 되나요", "examples": ["베이스 케이스 가 뭐예요"], "t_median": 15.0, "bins": {}}


def test_ending_style_reads_the_deck():
    assert supplement.ending_style([], ["• 리스: 자산 사용권을 이전하는 계약 • 자산이 특정됨 • 대체권이 없음 • 금융리스와 운용리스의 구분 • 리스부채의 측정"]) == "gaejo"
    assert supplement.ending_style(["리스는 사용권을 이전합니다.", "부채를 측정합니다.", "이자를 인식합니다.", "자산을 감가상각합니다.", "리스는 계약입니다."]) == "hapsyo"
    assert supplement.ending_style(["리스는 사용권을 이전한다.", "부채를 측정한다.", "이자를 인식한다.", "자산을 감가상각한다.", "리스는 계약이다."]) == "da"
    assert supplement.ending_style(["리스"]) == ""                                    # 조각이 모자라면 정하지 않는다
    assert supplement.ending_style([], ["• 자산이 특정됨 • 대체권이 없음 • 사용권을 가짐 [예] 고객은 계약을 체결한다. 공급자는 대체권이 없다. 트럭을 쓴다. 화물을 나른다. 계약이 끝난다."]) == ""          # 「[예]」 문단은 세지 않는다
    rule = supplement.ending_rule([], ["• 자산이 특정됨 • 대체권이 없음 • 사용권을 가짐 • 리스부채의 측정 • 리스기간의 판단"])
    assert rule.startswith("[문장 끝맺음]") and "개조식" in rule and "「~입니다」" in rule


def test_draft_tells_the_model_the_lecture_ending(tmp_path):
    p = tmp_path / "t.db"
    slides = ["• 재귀: 함수가 자기 자신을 호출함 • 종료 조건 이 없으면 끝나지 않음", "• 베이스 케이스 가 있어야 멈춤 • 스택이 쌓임 • 호출 깊이의 한계"]          # 질문과 낱말이 겹쳐야 근거로 준다 (가짜 임베딩은 띄어 쓴 낱말로 닮음을 센다)
    corpus.save_chunks("v1", "1주차(1)", "slide", [{"page": i + 1, "text": t} for i, t in enumerate(slides)], fake_embed(slides), p)
    corpus.set_meta("v1", course="c1", course_title="알고리즘", week=1, title="1주차(1)", overwrite=True, path=p)
    corpus.cache_put("insights:t:v1:q1.1f0.0", json.dumps({"clusters": [CLUSTER]}, ensure_ascii=False), p)
    seen = []

    def llm(messages):
        seen.append(messages[-1]["content"])
        return json.dumps({"title": "종료 조건", "heading": "재귀가 끝나는 조건", "points": [{"text": "종료 조건이 없으면 끝나지 않음", "src": [1]}]}, ensure_ascii=False)
    supplement.draft("v1", "종료 조건", embedder=fake_embed, llm=llm, db_path=p)
    assert "[문장 끝맺음]" in seen[0] and "개조식" in seen[0]


def test_supplement_pdf_shows_pages_not_lecture_times():
    pdf = supplement_pdf.render("none", "리스 정리", [{"text": "리스부채는 현재가치로 잰다", "sources": ["12:30", "5쪽"]}, {"text": "사용권자산은 감가상각한다", "sources": ["3:05"]}])
    text = "".join(pg.get_text() for pg in pymupdf.open(stream=pdf, filetype="pdf")).replace("\xa0", " ")
    assert "강의안 5쪽" in text and "12:30" not in text and "3:05" not in text and "강의 " not in text.replace("강의안", "")


def test_semester_fallback_suggestions_are_polite_questions():
    agg = {"topic_details": [{"label": "리스부채", "asked": ["리스부채는 어떻게 재나요"]}, {"label": "사용권자산", "asked": ["감가상각은요"]}]}
    sug = semester.template_text(agg)["suggestions"]
    assert sug and all(s.endswith("어떨까요?") for s in sug)
    assert "청유형" in semester.PROMPT and "어떨까요" in semester.PROMPT


def test_pointing_words_from_the_viewer():
    """크게 보기에서 「이 쪽」「이 표」「이 보충 자료」처럼 가리키는 짧은 질문은 보던 쪽을 근거 맨 앞에 둔다 (2-9: 그 밖의 질문은 기본처럼)."""
    for q in ("이 쪽 내용을 한 줄로 정리해 줘", "이 표는 왜 이렇게 되나요", "이 보충 자료의 첫 항목을 쉽게 다시 설명해 줘", "이 그림 설명해 줘"):
        assert ask.DEICTIC.search(q), q
    assert not ask.DEICTIC.search("리스부채는 어떻게 측정하나요")
