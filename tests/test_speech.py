"""강의 음성 처리: 쉼에서 자르기, 교수님 화자만 남기기, 대본 개인정보 가리기, 끝까지 돌리기. 받아쓰기·임베딩은 가짜로 바꿔 키 없이 시험한다."""
import subprocess

import pytest

from conftest import fake_embed
from server import corpus, gateway, privacy, speech


def test_plan_cuts_prefers_silence_near_target_and_covers_everything():
    sil = [(48.0, 49.0), (60.0, 61.0), (110.0, 111.0), (150.0, 150.6)]
    cuts = speech.plan_cuts(180.0, sil)
    assert cuts[0][0] == 0 and cuts[-1][1] == 180.0
    assert all(a[1] == b[0] for a, b in zip(cuts, cuts[1:]))                 # 빈틈과 겹침이 없다
    assert cuts[0][1] == pytest.approx(48.5)                                  # 목표(50초)에 가장 가까운 쉼의 가운데
    assert all(30 <= e - s <= 75 for s, e in cuts[:-1])


def test_plan_cuts_without_silence_cuts_at_max_and_merges_tiny_tail():
    cuts = speech.plan_cuts(160.0, [])
    assert cuts == [(0.0, 75.0), (75.0, 150.0), (150.0, 160.0)] or cuts == [(0.0, 75.0), (75.0, 160.0)]
    tail = speech.plan_cuts(152.0, [])
    assert tail[-1][1] == 152.0 and tail[-1][1] - tail[-1][0] >= 10           # 2초짜리 꼬리는 앞 구간에 붙는다
    assert speech.plan_cuts(20.0, []) == [(0.0, 20.0)]


def test_main_speaker_keeps_professor_and_counts_dropped_student():
    segs = [{"speaker": "Speaker 1", "text": "종료 조건이 필요합니다.", "start_ms": 0, "end_ms": 20000},
            {"speaker": "Speaker 2", "text": "민수입니다 질문 있어요.", "start_ms": 20500, "end_ms": 24000},
            {"speaker": "Speaker 1", "text": "좋은 질문입니다.", "start_ms": 25000, "end_ms": 30000}]
    r = speech.main_speaker_text(segs)
    assert r["text"] == "종료 조건이 필요합니다. 좋은 질문입니다." and r["kept"] == 25.0 and r["dropped"] == 3.5
    assert speech.main_speaker_text([]) == {"text": "", "kept": 0.0, "dropped": 0.0}


def test_sentence_segments_are_monotonic_and_cover_the_span():
    segs = speech.sentence_segments([{"start": 100.0, "end": 160.0, "text": "첫 문장입니다. 두 번째 문장은 조금 더 깁니다. 끝."}])
    assert len(segs) == 3 and segs[0]["start"] == 100.0 and segs[-1]["end"] == pytest.approx(160.0)
    assert all(a["end"] == pytest.approx(b["start"]) for a, b in zip(segs, segs[1:]))
    assert segs[1]["end"] - segs[1]["start"] > segs[0]["end"] - segs[0]["start"]      # 글자가 긴 문장이 더 오래 걸린다


def test_transcript_masking_hides_called_names_but_not_ordinary_words():
    assert privacy.mask_transcript("민수 학생 말해 보세요") == "학생 말해 보세요"
    assert privacy.mask_transcript("지원 씨는 어떻게 생각해요?") == "씨는 어떻게 생각해요?"
    assert privacy.mask_transcript("우리 학생들은 이걸 어려워해요. 모든 학생이 알아야 해요") == "우리 학생들은 이걸 어려워해요. 모든 학생이 알아야 해요"
    assert privacy.mask_transcript("학번 2412957 인 사람") == "[학번] 인 사람"


@pytest.fixture
def sine_audio(tmp_path):
    """소리가 이어지는 140초 가짜 강의(쉼이 없어서 75초에서 잘린다). 키와 외부 파일 없이 ffmpeg로 만든다."""
    f = tmp_path / "lecture.wav"
    p = subprocess.run([speech.ffmpeg_exe(), "-hide_banner", "-y", "-f", "lavfi", "-i", "sine=frequency=330:duration=140", "-ac", "1", "-ar", "16000", str(f)], capture_output=True)
    assert p.returncode == 0
    return f


def fake_stt(calls):
    def stt(data, name):
        calls.append(name)
        assert len(data) > 1000                                              # 실제로 잘린 음성이 간다
        return {"text": "x", "duration": 1.0, "credits": 1.0,
                "segments": [{"speaker": "Speaker 1", "text": "함수가 자기 자신을 호출하는 것이 재귀입니다. 종료 조건이 반드시 필요합니다.", "start_ms": 0, "end_ms": 40000},
                             {"speaker": "Speaker 2", "text": "질문 있어요.", "start_ms": 41000, "end_ms": 43000}]}
    return stt


def test_prepare_end_to_end_saves_speech_chunks_and_deletes_source(tmp_path, monkeypatch, sine_audio):
    monkeypatch.setattr(speech, "RAW_DIR", tmp_path / "raw")
    db, calls, stages = tmp_path / "t.db", [], []
    out = speech.prepare("vid1", "알고리즘", sine_audio, stt=fake_stt(calls), embedder=fake_embed, db_path=db, progress=lambda *a: stages.append(a[0]))
    assert len(calls) == out["cuts"] == 2 and out["failed"] == 0 and out["credits"] == 2.0 and out["dropped_other_speakers_sec"] == 4.0
    st = corpus.material_status("vid1", db)
    assert st["speech"] == out["chunks"] >= 1 and st["title"] == "알고리즘"
    assert not sine_audio.exists() and (tmp_path / "raw" / "vid1.mp3").exists()        # 원본 영상은 지우고 음성(mp3)만 남는다
    assert stages[0] == "extract" and "transcribe" in stages and stages[-1] == "index"
    chunks, _ = corpus.load_video("vid1", db)
    sp = [c for c in chunks if c["kind"] == "speech"]
    assert sp[0]["start"] == 0.0 and sp[-1]["end"] == pytest.approx(out["audio_sec"], abs=1.0)    # 청크의 시점이 영상 시각과 이어진다
    assert "질문 있어요" not in " ".join(c["text"] for c in sp)                         # 학생 발언은 들어가지 않는다


def test_prepare_replaces_speech_but_keeps_slide_chunks(tmp_path, monkeypatch, sine_audio):
    monkeypatch.setattr(speech, "RAW_DIR", tmp_path / "raw")
    db = tmp_path / "t.db"
    corpus.save_chunks("vid2", "제2장", "slide", [{"kind": "slide", "page": 1, "start": None, "end": None, "text": "재귀 정의"}], fake_embed(["재귀 정의"]), db)
    speech.prepare("vid2", "제2장", sine_audio, stt=fake_stt([]), embedder=fake_embed, db_path=db, delete_source=False)
    st = corpus.material_status("vid2", db)
    assert st["slides"] == 1 and st["speech"] >= 1 and st["title"] == "제2장"


def test_prepare_fails_loudly_when_most_chunks_fail(tmp_path, monkeypatch, sine_audio):
    monkeypatch.setattr(speech, "RAW_DIR", tmp_path / "raw")

    def broken(data, name):
        raise gateway.GatewayError("게이트웨이 오류 500")
    with pytest.raises(speech.PipelineError):
        speech.prepare("vid3", "t", sine_audio, stt=broken, embedder=fake_embed, db_path=tmp_path / "t.db")
    assert corpus.material_status("vid3", tmp_path / "t.db")["speech"] == 0           # 빈 대본을 조용히 저장하지 않는다


def test_extract_rejects_non_media_file(tmp_path, monkeypatch):
    monkeypatch.setattr(speech, "RAW_DIR", tmp_path / "raw")
    junk = tmp_path / "x.mp4"
    junk.write_bytes(b"not a video at all" * 50)
    with pytest.raises(speech.PipelineError):
        speech.extract_audio(junk, tmp_path / "raw" / "x.mp3")


def test_transcribe_polls_until_completed(monkeypatch):
    seq = iter([{"status": "processing"}, {"status": "completed", "text": " 안녕 ", "segments": [{"speaker": "Speaker 1", "text": "안녕", "start_ms": 0, "end_ms": 1000}], "duration_seconds": 2.0}])
    calls = []

    def fake(method, path, **kw):
        calls.append((method, path))
        return {"operation_id": "op1", "duration_seconds": 2.0, "credits_charged": 0.2} if method == "POST" else next(seq)
    monkeypatch.setattr(gateway, "_stt_call", fake)
    r = gateway.transcribe(b"data", sleep=lambda s: None)
    assert r["text"] == "안녕" and r["credits"] == 0.2 and r["segments"][0]["end_ms"] == 1000
    assert calls[0] == ("POST", "/audio/transcriptions/") and calls[1][1] == "/audio/transcriptions/op1/"


def test_transcribe_failed_job_raises(monkeypatch):
    monkeypatch.setattr(gateway, "_stt_call", lambda m, p, **kw: {"operation_id": "o"} if m == "POST" else {"status": "failed", "error": "Audio file could not be decoded"})
    with pytest.raises(gateway.GatewayError):
        gateway.transcribe(b"data", sleep=lambda s: None)


def test_same_file_is_not_transcribed_twice_unless_forced(tmp_path, monkeypatch, sine_audio):
    """크레딧 낭비 방지: 같은 파일(해시가 같음)을 다시 올려도 받아쓰기를 다시 하지 않는다 (분당 6크레딧)."""
    monkeypatch.setattr(speech, "RAW_DIR", tmp_path / "raw")
    db, calls = tmp_path / "t.db", []
    first = speech.prepare("vid4", "t", sine_audio, stt=fake_stt(calls), embedder=fake_embed, db_path=db, delete_source=False)
    n = len(calls)
    assert n >= 1 and first["credits"] > 0 and sine_audio.exists()
    again = speech.prepare("vid4", "t", sine_audio, stt=fake_stt(calls), embedder=fake_embed, db_path=db, delete_source=False)
    assert again["skipped"] is True and again["credits"] == 0.0 and len(calls) == n          # STT를 부르지 않았다
    forced = speech.prepare("vid4", "t", sine_audio, stt=fake_stt(calls), embedder=fake_embed, db_path=db, delete_source=False, force=True)
    assert "skipped" not in forced and len(calls) == 2 * n


def test_too_long_video_is_refused_before_any_credit_is_spent(tmp_path, monkeypatch, sine_audio):
    from server import config
    monkeypatch.setattr(speech, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(config, "STT_MAX_MINUTES", 1.0)                            # 140초짜리는 1분 상한을 넘는다
    calls = []
    with pytest.raises(speech.PipelineError, match="너무 길어요"):
        speech.prepare("vid5", "t", sine_audio, stt=fake_stt(calls), embedder=fake_embed, db_path=tmp_path / "t.db")
    assert calls == []


def test_failure_after_transcription_resumes_without_transcribing_again(tmp_path, monkeypatch, sine_audio):
    """임베딩(마지막 단계)에서 게이트웨이가 끊겨도 받아쓴 결과는 남고, 같은 파일을 다시 올리면 받아쓰기(크레딧) 없이 이어서 저장한다 (11/24 실제로 있었던 일)."""
    monkeypatch.setattr(speech, "RAW_DIR", tmp_path / "raw")
    db, calls = tmp_path / "t.db", []
    def broken_embed(texts):
        raise gateway.GatewayError("게이트웨이에 연결하지 못했습니다: The read operation timed out")
    copy = tmp_path / "again.wav"; copy.write_bytes(sine_audio.read_bytes())
    with pytest.raises(gateway.GatewayError):
        speech.prepare("vid9", "제9장", sine_audio, stt=fake_stt(calls), embedder=broken_embed, db_path=db)
    first = len(calls)
    assert first == 2 and (tmp_path / "raw" / "vid9.pending.json").exists()
    out = speech.prepare("vid9", "제9장", copy, stt=fake_stt(calls), embedder=fake_embed, db_path=db)
    assert len(calls) == first and out["chunks"] >= 1                         # 받아쓰기를 다시 부르지 않았다
    assert corpus.material_status("vid9", db)["speech"] == out["chunks"] and not (tmp_path / "raw" / "vid9.pending.json").exists()
