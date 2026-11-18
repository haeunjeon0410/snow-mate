"""자막(.srt)과 스크립트(.txt) 만들기 (T30g): 겹친 문장 제거, 시간 형식, 줄 나누기."""
import numpy as np

from server import corpus, subtitles


def _store(db, chunks):
    corpus.save_chunks("v", "강의", "speech", chunks, np.ones((len(chunks), 4), dtype=np.float32), db)


def test_segments_drop_the_sentence_shared_with_the_previous_chunk(tmp_path):
    db = tmp_path / "t.db"
    _store(db, [{"start": 0.0, "end": 60.0, "text": "첫 문장입니다. 둘째 문장입니다. 셋째 문장입니다."},
                {"start": 40.0, "end": 100.0, "text": "셋째 문장입니다. 넷째 문장입니다."}])
    segs = subtitles.segments("v", db)
    assert [s["text"] for s in segs] == ["첫 문장입니다.", "둘째 문장입니다.", "셋째 문장입니다.", "넷째 문장입니다."]
    assert segs[0]["start"] == 0.0 and segs[3]["end"] == 100.0
    assert all(a["start"] <= b["start"] for a, b in zip(segs, segs[1:]))


def test_overlap_still_detected_when_term_correction_changed_one_copy(tmp_path):
    db = tmp_path / "t.db"
    _store(db, [{"start": 0.0, "end": 60.0, "text": "앞 문장입니다. 고정 리스율을 계산합니다."},
                {"start": 50.0, "end": 100.0, "text": "고정 리스료를 계산합니다. 다음 문장입니다."}])
    assert [s["text"] for s in subtitles.segments("v", db)] == ["앞 문장입니다.", "고정 리스율을 계산합니다.", "다음 문장입니다."]


def test_srt_format_and_no_overlapping_cues():
    segs = [{"start": 0.0, "end": 3.0, "text": "안녕하세요."}, {"start": 2.0, "end": 5.5, "text": "시작하겠습니다."}, {"start": 3661.25, "end": 3662.0, "text": "한 시간 뒤."}]
    srt = subtitles.to_srt(segs)
    assert srt.startswith("1\n00:00:00,000 --> 00:00:02,000\n안녕하세요.\n\n2\n00:00:02,000 --> 00:00:05,500\n")
    assert "3\n01:01:01,250 --> 01:01:02,450\n한 시간 뒤." in srt          # 너무 짧은 자막은 1.2초까지 늘린다


def test_long_sentence_is_split_into_several_cues_of_at_most_two_lines():
    text = ("이 문장은 자막 한 줄에 다 들어가기에는 너무 길어서 여러 개의 자막으로 나뉘어야 하고, 각 자막은 두 줄을 넘지 않아야 하며 "
            "시간도 글자 수에 따라 나뉘어야 합니다 그리고 계속 이어지는 말이 있습니다 끝까지 이어집니다.")
    srt = subtitles.to_srt([{"start": 0.0, "end": 12.0, "text": text}])
    blocks = [b.split("\n") for b in srt.strip().split("\n\n")]
    assert len(blocks) >= 3 and all(len(b) <= 4 for b in blocks)          # 번호, 시각, 최대 두 줄
    assert " ".join(" ".join(b[2:]) for b in blocks).replace("  ", " ") == text
    assert blocks[0][1].startswith("00:00:00,000") and blocks[-1][1].endswith("00:00:12,000")


def test_times_never_go_backwards_across_chunks(tmp_path):
    db = tmp_path / "t.db"
    _store(db, [{"start": 0.0, "end": 60.0, "text": "첫 문장입니다. 둘째 문장입니다. 셋째 문장입니다."},
                {"start": 55.0, "end": 100.0, "text": "셋째 문장입니다. 넷째 문장입니다."}])      # 겹친 청크의 시작이 앞 청크 끝보다 앞선다
    segs = subtitles.segments("v", db)
    assert all(a["end"] <= b["start"] + 1e-6 for a, b in zip(segs, segs[1:]))


def test_txt_groups_by_minute_and_empty_is_empty(tmp_path):
    segs = [{"start": 0.0, "end": 20.0, "text": "하나."}, {"start": 30.0, "end": 50.0, "text": "둘."}, {"start": 75.0, "end": 90.0, "text": "셋."}]
    assert subtitles.to_txt(segs) == "[00:00] 하나. 둘.\n\n[01:15] 셋.\n"
    assert subtitles.files("none", tmp_path / "e.db") == {"srt": "", "txt": "", "cues": 0}


def test_files_endpoint_requires_the_instructor_key(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from server import config
    from server.main import app
    db = tmp_path / "api.db"
    monkeypatch.setattr(config, "DB_PATH", db)
    monkeypatch.setattr(config, "INSTRUCTOR_KEY", "test-key")
    _store(db, [{"start": 0.0, "end": 30.0, "text": "안녕하세요. 시작합니다."}])
    assert TestClient(app).get("/lecture/v/files").status_code == 401
    r = TestClient(app, headers={"X-Snowmate-Key": "test-key"}).get("/lecture/v/files")
    assert r.status_code == 200 and r.json()["cues"] == 2 and r.json()["srt"].startswith("1\n00:00:00,000 --> ")
