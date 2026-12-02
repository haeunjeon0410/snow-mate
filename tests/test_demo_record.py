"""시연 녹화 스크립트(tools/demo_record.py): 창을 띄우지 않고 볼 수 있는 것만."""
from pathlib import Path

import pytest

from tools import demo_record as d

GUIDE = (Path(__file__).resolve().parent.parent / "extension" / "guide-script.js").read_text(encoding="utf-8")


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


def test_questions_and_targets_are_the_same_as_the_presenter_guide():
    for q in (d.Q_HOME, d.Q_SEARCH, d.Q_HERE, d.Q_TERM, d.Q_OUTSIDE):
        assert f'"{q}"' in GUIDE, q
    assert d.LINK.replace('"', "'") in GUIDE.replace('"', "'")
    assert d.COURSE in GUIDE


def test_step_subtitles_run_until_the_next_step_for_the_editor():
    text = d.srt([(2.0, "F9 → 학생 화면"), (5.5, "강의실 홈 마스코트")], 9.0)
    assert text.startswith("1\n00:00:02,000 --> 00:00:05,450\nF9 → 학생 화면\n")
    assert "2\n00:00:05,500 --> 00:00:08,950\n강의실 홈 마스코트" in text
    assert d.srt_time(3661.2) == "01:01:01,200"
