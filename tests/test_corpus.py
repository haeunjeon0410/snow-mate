import numpy as np

from conftest import fake_embed
from server import corpus


def test_chunks_cover_whole_lecture_with_time_ranges(lecture):
    chunks = corpus.chunk_segments(lecture, target_sec=60)
    assert chunks[0]["start"] == 0.0
    assert chunks[-1]["end"] == 600.0
    assert all(c["end"] > c["start"] for c in chunks)
    assert len(chunks) >= 8                          # 60초 단위면 10분 강의는 8개 이상


def test_chunks_overlap_by_one_segment(lecture):
    chunks = corpus.chunk_segments(lecture, target_sec=60)
    assert chunks[1]["start"] < chunks[0]["end"]     # 경계 문맥을 살리려고 한 문장 겹침


def test_empty_text_segments_are_dropped():
    segs = [{"start": 0, "end": 5, "text": "  "}, {"start": 5, "end": 9, "text": "안녕"}]
    chunks = corpus.chunk_segments(segs)
    assert [c["text"] for c in chunks] == ["안녕"]


def test_save_and_load_roundtrip(tmp_path, lecture):
    db = tmp_path / "t.db"
    chunks = corpus.chunk_segments(lecture)
    vecs = fake_embed([c["text"] for c in chunks])
    corpus.save_chunks("v1", "테스트", "speech", chunks, vecs, db)
    got_chunks, got_mat = corpus.load_video("v1", db)
    assert [c["text"] for c in got_chunks] == [c["text"] for c in chunks]
    assert np.allclose(got_mat, vecs)
    assert corpus.load_video("none", db) is None


def test_saving_again_replaces_old_chunks(tmp_path, lecture):
    db = tmp_path / "t.db"
    chunks = corpus.chunk_segments(lecture)
    vecs = fake_embed([c["text"] for c in chunks])
    corpus.save_chunks("v1", "a", "speech", chunks, vecs, db)
    corpus.save_chunks("v1", "a", "speech", chunks[:2], vecs[:2], db)
    assert len(corpus.load_video("v1", db)[0]) == 2


def test_list_videos_can_be_limited_to_one_course(tmp_path):
    import numpy as np
    from conftest import fake_embed
    db = tmp_path / "c.db"
    for vid, course in [("a1", "100"), ("a2", "100"), ("b1", "200"), ("n1", None)]:
        ch = [{"kind": "speech", "start": 0.0, "end": 10.0, "text": f"내용 {vid}"}]
        corpus.save_chunks(vid, vid.upper(), "speech", ch, fake_embed([c["text"] for c in ch]), db)
        if course:
            corpus.set_meta(vid, course=course, course_title=f"강좌 {course}", week=1, path=db)
    assert {v["video_id"] for v in corpus.list_videos("100", db)} == {"a1", "a2"}      # 다른 과목의 영상은 안 보인다
    assert {v["video_id"] for v in corpus.list_videos("200", db)} == {"b1"}
    assert corpus.list_videos("999", db) == []
    assert {v["video_id"] for v in corpus.list_videos(None, db)} == {"a1", "a2", "b1", "n1"}      # 강좌를 안 주면 전부
