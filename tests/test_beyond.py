"""강의 근거로 다 답하지 못한 질문을 「강의 범위 밖」 설명으로 잇는다 (ADR-0066).
합격 기준은 실제 대화 여섯 턴(12/10): 「일부만 답하고 확인되지 않았어요」로 끝나던 질문, 「일반적인 상식으로는?」, 「시간복잡도를 다 까먹었어」, 앞 답의 되풀이."""
import pytest

from conftest import fake_embed
from server import ask as ask_mod
from server import corpus

LECTURE = "액체 를 밀도 순 으로 정렬 하는 데 시간 이 걸리고 반복문 은 최대 n 번 돈다 전체 시간복잡도 는 정렬 때문 이다"
PARTIAL = "강의에서는 반복문이 최대 n번 돈다고 설명해요 [S1]. 다만 시간복잡도를 최악의 경우로 따지는지는 강의에서 확인되지 않았어요."
BEYOND = ("강의에서는 반복문이 최대 n번 돈다고 설명해요 [S1].\n\n강의 범위 밖 내용이에요. 시간복잡도는 보통 가장 오래 걸리는 경우를 기준으로 말해요. "
          "그래야 입력이 어떻든 그보다 느려지지 않는다고 말할 수 있기 때문이에요.")
Q_WORST = "시간복잡도 는 최악 을 가정 하는 건가 정렬 반복문"
PREV = [{"q": Q_WORST, "a": "강의에서는 반복문이 최대 n번 돈다고 설명해요."}]


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "t.db"
    ch = corpus.chunk_segments([{"start": i * 10.0, "end": i * 10.0 + 10.0, "text": f"{LECTURE} {i}"} for i in range(6)])
    corpus.save_chunks("a4", "4주차 탐욕 알고리즘", "speech", ch, fake_embed([c["text"] for c in ch]), p)
    corpus.set_meta("a4", course="c1", course_title="알고리즘", week=4, path=p)
    return p


def says(word):
    return lambda messages: word


def script(*replies, log=None):
    """부를 때마다 다음 답을 준다. log에는 받은 메시지를 모은다."""
    left = list(replies)

    def llm(messages):
        if log is not None:
            log.append(messages)
        return left.pop(0)
    return llm


def ask(db, q, llm, judge=says("내용"), **kw):
    return ask_mod.ask("a4", 20.0, q, embedder=fake_embed, llm=llm, judge=judge, db_path=db, **kw)


def is_beyond(messages):
    return messages[0]["content"] == ask_mod.BEYOND_SYSTEM


def test_a_partial_answer_that_ends_with_not_found_is_continued_outside_the_lecture(db):
    log = []
    r = ask(db, Q_WORST, script(PARTIAL, BEYOND, log=log))
    assert [is_beyond(m) for m in log] == [False, True]
    assert r["insufficient"] is False and r["cited"] is True and r["sources"]
    assert "[S1]" in r["answer"] and ask_mod.NOT_FOUND not in r["answer"] and ask_mod.OUTSIDE_LEAD not in r["answer"]
    assert r["beyond"].startswith("시간복잡도는 보통") and "[S" not in r["beyond"] and not r.get("beyond_first")
    assert not r.get("outside")                                   # 근거 칩이 있는 답이다: 강의 밖 답(점선 말풍선, 「강의 밖 질문」 기록)으로 바꾸지 않는다


def test_operational_or_unknown_course_questions_keep_the_partial_answer(db, tmp_path):
    log = []
    r = ask(db, Q_WORST, script(PARTIAL, log=log), judge=says("운영"))          # 운영 질문은 일반 지식으로 답하지 않는다
    assert len(log) == 1 and ask_mod.NOT_FOUND in r["answer"] and "beyond" not in r
    p = tmp_path / "plain.db"
    ch = corpus.chunk_segments([{"start": 0.0, "end": 10.0, "text": LECTURE}])
    corpus.save_chunks("a4", "강의", "speech", ch, fake_embed([c["text"] for c in ch]), p)      # 강좌를 모르는 영상: 무슨 과목의 일반 지식인지 알 수 없다
    log.clear()
    r = ask(p, Q_WORST, script(PARTIAL, log=log))
    assert len(log) == 1 and ask_mod.NOT_FOUND in r["answer"] and "beyond" not in r


def test_when_the_second_try_adds_nothing_the_first_answer_is_kept(db):
    for second in ("강의에서 확인되지 않았어요.", PARTIAL, ""):
        r = ask(db, Q_WORST, script(PARTIAL, second))
        assert r["insufficient"] is False and r["cited"] is True and "beyond" not in r and "최대 n번" in r["answer"]


def test_asking_for_general_knowledge_goes_straight_to_the_two_part_answer(db):
    log = []
    r = ask(db, "일반적인 상식으로는?", script(BEYOND, log=log), history=PREV)
    assert len(log) == 1 and is_beyond(log[0]) and "[직전 대화]" in log[0][-1]["content"]
    assert r["beyond"].startswith("시간복잡도는 보통") and r["sources"]


def test_general_knowledge_cue_on_an_operational_question_stays_inside_the_evidence(db):
    log = []
    r = ask(db, "일반적으로 " + Q_WORST, script("반복문은 최대 n번 돌아요 [S1].", log=log), judge=says("운영"))
    assert len(log) == 1 and not is_beyond(log[0]) and "beyond" not in r


def test_a_forgotten_prerequisite_is_explained_first_and_then_tied_to_the_lecture(db):
    log = []
    text = ("강의 범위 밖 내용이에요. 시간복잡도는 입력이 커질 때 할 일이 얼마나 빨리 늘어나는지를 나타내는 말이에요. "
            "책이 두 배로 늘면 한 권씩 훑는 일도 두 배가 되는 것과 같아요.\n\n강의에서는 정렬 때문에 전체 시간이 정해진다고 설명해요 [S1].")
    r = ask(db, "시간복잡도 라는 걸 다 까먹었어 정렬 반복문", script(text, log=log))
    assert len(log) == 1 and is_beyond(log[0]) and "잊었거나" in log[0][-1]["content"]
    assert r["beyond_first"] is True and r["beyond"].startswith("시간복잡도는 입력이")
    assert r["answer"].startswith("강의에서는 정렬") and r["cited"] is True and ask_mod.OUTSIDE_LEAD not in r["answer"]


def test_an_answer_with_no_cited_lecture_part_becomes_a_labelled_outside_answer(db):
    text = "강의 범위 밖 내용이에요. 시간복잡도는 보통 가장 오래 걸리는 경우를 기준으로 말해요. 그래야 어떤 입력에도 그보다 느려지지 않는다고 말할 수 있어요."
    r = ask(db, "일반적으로 " + Q_WORST, script(text))
    assert r["outside"] is True and r["answer"].startswith(ask_mod.OUTSIDE_LEAD) and r["sources"] == [] and "beyond" not in r


def test_the_outside_part_loses_sentences_with_numbers_or_english_the_student_never_saw(db):
    text = BEYOND + " 이것을 Landau 표기라고도 해요. 자료가 1000개면 그만큼 오래 걸려요."
    r = ask(db, Q_WORST, script(PARTIAL, text))
    assert "Landau" not in r["beyond"] and "1000" not in r["beyond"] and r["beyond"].startswith("시간복잡도는 보통")


def test_a_typed_follow_up_is_told_not_to_repeat_but_first_questions_and_buttons_are_unchanged(db):
    log = []
    ask(db, Q_WORST, script("반복문은 최대 n번 돌아요 [S1].", log=log))
    assert log[0][0]["content"] == ask_mod.SYSTEM and ask_mod.NO_REPEAT not in log[0][-1]["content"]      # 첫 질문에 보내는 글은 그대로다 (98문항을 잰 조건)
    ask(db, "정렬 반복문 시간복잡도 는 왜 그렇게 되는 거야", script("정렬 때문이에요 [S1].", log=log), history=PREV)
    assert ask_mod.NO_REPEAT in log[1][-1]["content"]
    ask(db, Q_WORST, script("쉽게 말하면 반복문이 n번 돌아요 [S1].", log=log), history=PREV, mode="easier")
    assert ask_mod.NO_REPEAT not in log[2][-1]["content"]                                               # 「더 쉽게」는 같은 내용을 다시 설명하는 단추다


def test_stream_replaces_the_partial_answer_with_the_two_part_answer(db):
    replies = [PARTIAL, BEYOND]
    events = list(ask_mod.ask_stream("a4", 20.0, Q_WORST, embedder=fake_embed, llm_stream=lambda m: iter([replies.pop(0)]), judge=says("내용"), db_path=db))
    kinds = [e[0] for e in events]
    assert kinds.count("reset") == 1 and kinds[-1] == "done"
    done = events[-1][1]
    assert done["beyond"].startswith("시간복잡도는 보통") and ask_mod.NOT_FOUND not in done["answer"]


def test_part_names_copied_from_the_instruction_are_not_shown(db):
    text = "강의 부분: 강의에서는 반복문이 최대 n번 돈다고 설명해요 [S1].\n\n강의 밖 부분: 시간복잡도는 보통 가장 오래 걸리는 경우를 기준으로 말해요. 그래야 어떤 입력에도 그보다 느려지지 않는다고 말할 수 있어요."
    r = ask(db, Q_WORST, script(PARTIAL, text))
    assert r["answer"].startswith("강의에서는 반복문") and r["beyond"].startswith("시간복잡도는 보통") and "부분" not in r["answer"] + r["beyond"]


def test_a_follow_up_button_on_a_forgotten_prerequisite_stays_in_the_two_part_answer(db):
    log = []
    q = "시간복잡도 라는 걸 다 까먹었어 정렬 반복문"
    text = "강의 범위 밖 내용이에요. 시간복잡도는 일이 늘어나는 빠르기를 견주는 잣대예요. 줄을 선 사람이 두 배면 기다림도 두 배인 것과 같아요.\n\n강의에서는 정렬 때문에 전체 시간이 정해진다고 설명해요 [S1]."
    r = ask(db, q, script(text, log=log), mode="detail", history=[{"q": q, "a": "시간복잡도는 입력이 커질 때 할 일이 얼마나 늘어나는지예요."}])
    assert is_beyond(log[0]) and "더 깊게" in log[0][-1]["content"] and r["beyond_first"] is True
    assert "근거 안의 내용만" not in log[0][-1]["content"] and "4~7문장" not in log[0][-1]["content"]      # 분량과 깊이는 단추의 요청을 따른다
    ask(db, q, script("x", log=log), mode="refind", history=PREV)
    assert len(log) == 1                                              # 「나온 곳 다시 보기」는 모델을 부르지 않는다


def test_general_sentences_written_without_the_lead_are_still_labelled_outside(db):
    """모델이 안내 문장을 빠뜨리고 일반 설명을 강의 답처럼 섞어 쓴 답: 근거 번호가 없는 앞 문장은 강의 밖 부분으로 가른다 (칩이 붙은 답에 검증 안 된 글이 섞이지 않게)."""
    text = "시간복잡도는 보통 가장 오래 걸리는 경우를 기준으로 따지지만 늘 그런 것은 아니에요. 평균적인 경우를 따로 따지기도 해요. 강의에서도 반복문이 최대 n번 돈다고 설명해요 [S1]."
    r = ask(db, "일반적으로 " + Q_WORST, script(text))
    assert r["answer"] == "강의에서도 반복문이 최대 n번 돈다고 설명해요 [S1]." and r["beyond"].startswith("시간복잡도는 보통") and r["beyond_first"] is True
    short = ask(db, "일반적으로 " + Q_WORST, script("네. 반복문은 최대 n번 돌아요 [S1]."))
    assert short["answer"].startswith("네.") and "beyond" not in short          # 짧은 머리말은 가르지 않는다


def test_everyday_adverbs_are_not_a_request_for_general_knowledge(db):
    log = []
    ask(db, "원래 보통 " + Q_WORST, script("반복문은 최대 n번 돌아요 [S1].", log=log))
    assert len(log) == 1 and not is_beyond(log[0])


def test_a_reworded_not_covered_sentence_is_continued_too(db):
    log = []
    first = "강의에서는 최악의 경우를 기준으로 삼는지는 설명하지 않았어요. 다만 반복문이 최대 n번 돈다고 해요 [S1]."
    r = ask(db, Q_WORST, script(first, BEYOND, log=log))
    assert [is_beyond(m) for m in log] == [False, True] and r["beyond"].startswith("시간복잡도는 보통")
    log.clear()
    ask(db, Q_WORST, script("강의에서는 반복문이 최대 n번 돈다고 설명해요 [S1].", log=log))
    assert len(log) == 1                                              # 다 답한 답은 다시 부르지 않는다
