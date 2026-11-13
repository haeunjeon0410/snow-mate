from server import transcript

SRT = """1
00:00:01,000 --> 00:00:04,500
안녕하세요 오늘은 <i>한계비용</i>을 배웁니다

2
00:01:05,200 --> 00:01:09,000
한계비용은 추가로 드는 비용입니다
"""

VTT = """WEBVTT

00:00:01.000 --> 00:00:03.000 align:start
같은 줄

00:00:03.000 --> 00:00:05.000
같은 줄

00:01:00.500 --> 00:01:02.000
다음 줄
"""


def test_srt_times_and_tags():
    segs = transcript.parse_cues(SRT)
    assert segs[0] == {"start": 1.0, "end": 4.5, "text": "안녕하세요 오늘은 한계비용을 배웁니다"}
    assert segs[1]["start"] == 65.2


def test_vtt_drops_immediate_duplicates_and_keeps_order():
    segs = transcript.parse_cues(VTT)
    assert [s["text"] for s in segs] == ["같은 줄", "다음 줄"]
    assert segs[1]["start"] == 60.5


def test_json_file_with_segments_key(tmp_path):
    p = tmp_path / "t.json"
    p.write_text('{"segments":[{"start":0,"end":2,"text":"가"}]}', encoding="utf-8")
    assert transcript.load(str(p)) == [{"start": 0, "end": 2, "text": "가"}]
