"""시연 녹화 스크립트(tools/demo_record.py): 창을 띄우지 않고 볼 수 있는 것만."""
from pathlib import Path

import pytest

from tools import demo_record as d



def test_search_row_times_are_read_as_seconds():
    assert d.clock_sec("1:01:05") == 3665
    assert d.clock_sec("59:30") == 3570
    assert d.clock_sec(" 0:07 ") == 7
    assert d.clock_sec("") is None and d.clock_sec("61분") is None


def test_the_row_nearest_61_minutes_is_clicked_and_the_first_when_none_can_be_read():
    times = [d.clock_sec(x) for x in ["12:40", "59:10", "1:01:20", "1:15:00"]]
    assert d.closest_row(times, d.SEARCH_AT) == 2
    assert d.closest_row([None, None], d.SEARCH_AT) == 0


def test_every_scene_has_a_runner_and_unknown_names_stop_before_the_browser_opens():
    assert list(d.SCENES) == list(d.RUN)
    assert d.scene_order("home, lecture1") == ["home", "lecture1"]
    assert d.scene_order(None) == list(d.SCENES)
    with pytest.raises(SystemExit):
        d.scene_order("home,nope")


def test_questions_are_the_ones_whose_answers_are_checked():
    """찍는 질문은 eval/demo_script_check.py가 실제 모델로 답을 확인하는 질문과 같은 글이다 (시연 도우미 대본은 12/03에 없앴다)."""
    src = (Path(__file__).resolve().parent.parent / "eval" / "demo_script_check.py").read_text(encoding="utf-8")
    for q in (d.Q_HOME, d.Q_HERE, d.Q_OUTSIDE):
        assert f'"{q}"' in src, q
    assert '"course-' + d.COURSE + '"' in src


def test_step_subtitles_run_until_the_next_step_for_the_editor():
    text = d.srt([(2.0, "F9 → 학생 화면"), (5.5, "강의실 홈 마스코트")], 9.0)
    assert text.startswith("1\n00:00:02,000 --> 00:00:05,450\nF9 → 학생 화면\n")
    assert "2\n00:00:05,500 --> 00:00:08,950\n강의실 홈 마스코트" in text
    assert d.srt_time(3661.2) == "01:01:01,200"


def test_the_lecture_number_is_read_from_the_course_and_stops_when_it_is_not_one(tmp_path, monkeypatch):
    """보충 자료를 내리고 가상 반응을 붙일 강의: 강좌 PDF(pdf-…)는 빼고 이름이 그 말로 시작하는 강의 하나."""
    from conftest import fake_embed
    from server import config, corpus
    p = tmp_path / "t.db"
    monkeypatch.setattr(config, "DB_PATH", p)
    for vid, title in (("v1", "11주차(1)(복습용): 리스"), ("v2", "11주차(2)(복습용): 리스료"), ("pdf-c-1", "11주차(1) 강의안")):
        segs = [{"start": 0.0, "end": 10.0, "text": "리스 는 자산 을 빌려 쓰는 계약 이다"}]
        corpus.save_chunks(vid, title, "speech", segs, fake_embed([x["text"] for x in segs]), p)
        corpus.set_meta(vid, course=d.COURSE, course_title="재무회계", week=11, title=title, overwrite=True, path=p)
    assert d.lecture_id(d.L1) == "v1" and d.lecture_id(d.L2) == "v2"
    with pytest.raises(d.Stop):
        d.lecture_id("11주차")
    with pytest.raises(d.Stop):
        d.lecture_id("12주차(1)")
