"""강의 음성 준비 (spec 4, ADR-0002): 영상/음성 파일 → 음성 추출 → 쉼에서 자른 구간 → 구간별 받아쓰기 → 청크 → 임베딩 → 저장.

왜 구간으로 나누나 (facts F50): Gateway STT의 segments는 화자가 바뀔 때만 나뉜다. 한 사람이 계속 말하는 수업은 몇십 분이 한 덩어리가 되어
시점 정보를 못 쓴다. 그래서 우리가 쉼(침묵)에서 약 50초 구간으로 잘라 보내고, 구간의 시작 시각을 청크의 시점으로 쓴다. 크레딧은 오디오 길이로 차감되어
나눠 보내도 같다(분당 6).
학생 발언 제외: 화자 분리가 구간 안의 화자를 나눠 주므로, 구간에서 가장 오래 말한 화자(교수님)의 말만 남기고 나머지는 버린다. 버린 길이는 기록한다.
영상 파일은 음성을 뽑은 직후 지운다(원본을 오래 두지 않는다). 음성(mp3)은 data/raw/에 남고 git에 들어가지 않는다."""
import json
import logging
import re
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config, corpus, gateway, privacy, terms

log = logging.getLogger("snowmate.speech")

RAW_DIR = config.DATA_DIR / "raw"
REPLAY_SEC = 8.0                                      # 시연 모드에서 이미 준비된 영상을 다시 올렸을 때 단계를 다시 보여 주는 시간 (_replay)
TARGET_SEC, MIN_SEC, MAX_SEC = 50.0, 30.0, 75.0       # 구간 길이: 쉼 가운데 목표에 가장 가까운 곳에서 자른다
WORKERS = 8                                           # 동시에 받아쓰는 구간 수: 구간마다 게이트웨이를 2번(시작, 조회) 부르고 한 구간이 약 8.5초라 8개면 분당 약 113번으로 키의 한도(분당 120회) 안이다(10개는 약 140번). 실제 강의 10분 측정: 5개 26.6초 → 10개 18.5초 (F93). 질문이 같은 키를 쓰므로 10이 아니라 8


class PipelineError(RuntimeError):
    pass


def ffmpeg_exe() -> str:
    """pip의 imageio-ffmpeg가 가져온 실행 파일을 우선 쓰고, 없으면 PATH의 ffmpeg."""
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        log.exception("imageio-ffmpeg에서 ffmpeg를 찾지 못했어요 (설치되어 있어도 `ffmpeg -version` 실행이 막힌 환경이면 여기서 실패한다)")      # 원인을 서버 기록에 남긴다 (11/24: nohup으로 띄운 서버에서만 실패)
        found = shutil.which("ffmpeg")
        if found:
            return found
    raise PipelineError("음성을 뽑는 도구(ffmpeg)를 실행하지 못했습니다. 서버를 다시 켜 주세요.")          # 교수자 화면에 그대로 보이는 문구라 짧게. 설치 안내는 서버 기록에 있다


FFMPEG_TIMEOUT_SEC = 900          # ffmpeg 한 번의 상한 (가장 긴 일은 강의 전체에서 음성 뽑기·쉼 찾기: 두세 시간짜리도 몇십 초다)


def _run(args: list[str], *, binary_out: bool = False):
    try:
        p = subprocess.run([ffmpeg_exe(), "-hide_banner", *args], capture_output=True, timeout=FFMPEG_TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        raise PipelineError("이 파일을 처리하다 멈췄어요 (영상 파일이 깨졌을 수 있어요)") from None
    if binary_out:
        return p
    return p.returncode, p.stderr.decode("utf-8", "replace")


def _clock(text: str) -> float | None:
    m = re.search(r"(\d+):(\d{2}):(\d{2}(?:\.\d+)?)", text)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else None


def extract_audio(src: Path, dst: Path) -> float:
    """영상이나 음성 파일에서 소리만 뽑아 모노 16kHz mp3(32kbps)로 만든다. 한 시간에 약 14MB. 길이(초)를 돌려준다."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    code, err = _run(["-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-codec:a", "libmp3lame", "-b:a", "32k", str(dst)])
    if code != 0 or not dst.exists():
        raise PipelineError("이 파일에서 소리를 뽑지 못했어요 (영상이나 음성 파일이 맞는지 확인해 주세요)")
    dur = None
    for line in err.splitlines():
        if "time=" in line:
            dur = _clock(line.split("time=")[-1])          # 마지막 진행 줄이 전체 길이다
    if not dur:
        m = re.search(r"Duration:\s*(\S+?),", err)
        dur = _clock(m.group(1)) if m else None
    if not dur or dur <= 0:
        raise PipelineError("음성 길이를 읽지 못했어요")
    return float(dur)


def find_silences(audio: Path, noise_db: int = -35, min_sec: float = 0.4) -> list[tuple[float, float]]:
    code, err = _run(["-i", str(audio), "-af", f"silencedetect=noise={noise_db}dB:d={min_sec}", "-f", "null", "-"])
    out, start = [], None
    for line in err.splitlines():
        m = re.search(r"silence_start:\s*(-?[\d.]+)", line)
        if m:
            start = max(0.0, float(m.group(1)))
        m = re.search(r"silence_end:\s*([\d.]+)", line)
        if m and start is not None:
            out.append((start, float(m.group(1)))); start = None
    return out


def plan_cuts(duration: float, silences: list[tuple[float, float]], target: float = TARGET_SEC, lo: float = MIN_SEC, hi: float = MAX_SEC) -> list[tuple[float, float]]:
    """[0, duration]을 쉼의 가운데에서 잘라 lo~hi초 구간들로 나눈다. 구간 안에 쉼이 없으면 hi에서 자른다. 마지막 꼬리가 너무 짧으면 앞 구간에 붙인다."""
    mids = [(a + b) / 2 for a, b in silences]
    cuts, start = [], 0.0
    while duration - start > hi:
        near = [m for m in mids if start + lo <= m <= start + hi]
        end = min(near, key=lambda m: abs(m - (start + target))) if near else start + hi
        cuts.append((start, end)); start = end
    if duration - start > 0.5:
        if cuts and duration - start < 10:
            cuts[-1] = (cuts[-1][0], duration)
        else:
            cuts.append((start, duration))
    return cuts


def speech_spans(start: float, end: float, silences: list[tuple[float, float]], keep: float) -> list[tuple[float, float]]:
    """구간 [start, end]에서 받아쓰기에 보낼 조각들(구간 시작 기준 초). keep초보다 긴 쉼은 말 쪽에 keep/2초씩만 남기고 가운데를 뺀다.
    받아쓰기는 오디오 길이로 과금되는데(분당 6크레딧) 실제 강의 4개에서 이런 쉼이 길이의 8~17%였다(F138). 구간은 쉼의 가운데에서 잘리므로 구간 처음·끝에 걸친 쉼도 같은 방식으로 줄인다.
    줄일 것이 거의 없거나(0.5초 미만) 구간 전체가 쉼이면 통째로 둔다. keep이 0 이하면 끈다."""
    dur = round(end - start, 3)
    whole = [(0.0, dur)]
    if keep <= 0:
        return whole
    cuts = []
    for a, b in silences:
        if b <= start or a >= end:
            continue
        at_start, at_end = a <= start, b >= end
        if at_start and at_end:
            return whole
        lo = start if at_start else a + keep / 2
        hi = end if at_end else b - keep / 2
        if hi - lo > 0.1:
            cuts.append((lo - start, hi - start))
    if sum(b - a for a, b in cuts) < 0.5:
        return whole
    out, t = [], 0.0
    for a, b in sorted(cuts):
        if a - t > 0.05:
            out.append((round(t, 3), round(a, 3)))
        t = max(t, b)
    if dur - t > 0.05:
        out.append((round(t, 3), dur))
    return out or whole


def cut_audio(audio: Path, start: float, end: float, spans: list[tuple[float, float]] | None = None) -> bytes:
    """구간의 소리. spans(speech_spans)가 구간의 일부만 고르면 그 조각들만 이어 붙여 다시 인코딩하고, 아니면 그대로 잘라 낸다(복사, 빠르다).
    이어 붙이기가 실패하면 그대로 잘라 낸 것으로 돌아간다: 길이를 줄이려다 구간을 잃지 않는다."""
    base = ["-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(audio)]
    if spans and not (len(spans) == 1 and spans[0][0] <= 0.05 and spans[0][1] >= end - start - 0.05):
        pick = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in spans)
        p = _run([*base, "-af", f"aselect='{pick}',asetpts=N/SR/TB", "-ac", "1", "-ar", "16000", "-codec:a", "libmp3lame", "-b:a", "32k", "-f", "mp3", "pipe:1"], binary_out=True)
        if p.returncode == 0 and p.stdout:
            return p.stdout
        log.warning("쉼을 줄인 구간을 만들지 못해 그대로 잘라 보내요 (%.1f~%.1f초)", start, end)
    p = _run([*base, "-c", "copy", "-f", "mp3", "pipe:1"], binary_out=True)
    if p.returncode != 0 or not p.stdout:
        raise PipelineError("음성 구간을 자르지 못했어요")
    return p.stdout


def main_speaker_text(segments: list[dict]) -> dict:
    """구간 안에서 가장 오래 말한 화자의 말만 남긴다 (교수님). 나머지 화자(학생)의 말은 버리고 길이만 센다."""
    by: dict[str, float] = {}
    for s in segments:
        by[s.get("speaker") or "?"] = by.get(s.get("speaker") or "?", 0.0) + max(0.0, (s.get("end_ms", 0) - s.get("start_ms", 0)) / 1000)
    if not by:
        return {"text": "", "kept": 0.0, "dropped": 0.0}
    main = max(by, key=by.get)
    text = " ".join((s.get("text") or "").strip() for s in segments if (s.get("speaker") or "?") == main).strip()
    return {"text": text, "kept": by[main], "dropped": sum(v for k, v in by.items() if k != main)}


_SPLIT = re.compile(r"(?<=[.!?。])\s+")


def sentence_segments(parts: list[dict]) -> list[dict]:
    """구간(시작·끝·글)을 문장으로 나누고, 구간 안에서 글자 수에 비례해 문장의 시각을 어림한다. 청크의 겹침(한 문장)을 만들기 위한 것이다.
    구간 시작 시각은 정확하고 구간 안의 문장 시각은 어림값이다 (청크 시점의 오차는 구간 길이인 약 1분 이내)."""
    out = []
    for p in parts:
        sents = [s.strip() for s in _SPLIT.split(p["text"]) if s.strip()]
        total = sum(len(s) for s in sents) or 1
        t, span, used = p["start"], p["end"] - p["start"], 0
        for s in sents:
            a = t + span * used / total
            used += len(s)
            out.append({"start": a, "end": t + span * used / total, "text": s})
    return out


def transcribe_chunks(audio: Path, cuts: list[tuple[float, float]], *, stt=None, workers: int = WORKERS, progress=None, silences=None) -> dict:
    """구간별로 받아쓴다. 실패한 구간은 건너뛰고 세어 둔다. 반환: {parts, failed, credits, kept, dropped, trimmed}.
    silences(find_silences)를 주면 긴 쉼을 줄인 소리를 보낸다(config.STT_PAUSE_KEEP_SEC). 구간의 시작·끝 시각은 원래 영상의 시각 그대로라 청크의 시점은 바뀌지 않는다. trimmed: 줄인 길이(초)."""
    stt = stt or gateway.transcribe
    done = [0]
    if progress:
        progress("transcribe", 0, len(cuts))          # 첫 구간이 끝나기 전에도 "받아쓰는 중"이 보이게
    keep = config.STT_PAUSE_KEEP_SEC if silences else 0.0
    plans = []
    for s, e in cuts:
        spans = speech_spans(s, e, silences, keep) if keep > 0 else None
        plans.append(spans if spans and sum(b - a for a, b in spans) < (e - s) - 0.05 else None)
    trimmed = sum((e - s) - sum(b - a for a, b in sp) for (s, e), sp in zip(cuts, plans) if sp)

    def one(i):
        s, e = cuts[i]
        try:
            res = stt(cut_audio(audio, s, e, plans[i]), f"{i}.mp3")
        except (gateway.GatewayError, PipelineError) as ex:
            res = {"error": str(ex)}
        done[0] += 1
        if progress:
            progress("transcribe", done[0], len(cuts))
        return i, res

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = sorted(pool.map(one, range(len(cuts))), key=lambda r: r[0])
    parts, failed, credits, kept, dropped = [], 0, 0.0, 0.0, 0.0
    for i, res in results:
        if "error" in res:
            failed += 1
            continue
        credits += res.get("credits", 0.0)
        m = main_speaker_text(res.get("segments") or [])
        kept += m["kept"]; dropped += m["dropped"]
        text = privacy.mask_transcript(m["text"])
        if len(text) >= 2:
            parts.append({"start": cuts[i][0], "end": cuts[i][1], "text": text})
    return {"parts": parts, "failed": failed, "credits": round(credits, 3), "kept": round(kept, 1), "dropped": round(dropped, 1), "trimmed": round(trimmed, 1)}


def file_digest(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _replay(note, n: int, sleep) -> None:
    """시연 모드에서 이미 준비된 영상을 다시 올렸을 때: 실제 단계 이름을 차례로 짧게 보여 준다 (약 REPLAY_SEC초, 저장된 결과는 그대로)."""
    step = REPLAY_SEC / (n + 6)
    note("extract", 0, 1); sleep(step * 2); note("extract", 1, 1)
    for i in range(1, n + 1):
        note("transcribe", i, n); sleep(step)
    note("index", 0, 2); sleep(step * 2); note("index", 1, 2); sleep(step * 2)


def prepare(video_id: str, title: str, src: Path, *, progress=None, stt=None, embedder=None, db_path=None, delete_source: bool = True,
            workers: int = WORKERS, force: bool = False, replay: bool | None = None, sleep=time.sleep) -> dict:
    """파일 하나를 끝까지 처리해 이 영상의 speech 청크를 갈아 끼운다 (slide 청크는 그대로). progress(stage, done, total)로 진행을 알린다.
    크레딧을 아끼는 장치: 같은 파일(해시가 같음)이 이미 받아쓰여 있으면 다시 받아쓰지 않고(force로만 다시), 영상이 STT_MAX_MINUTES보다 길면 시작하지 않는다.
    replay: 같은 파일일 때 진행 단계를 짧게 다시 보여 준다(None이면 시연 모드를 따른다, plan.md 결정 로그 11/28). 모델은 부르지 않는다.
    구간의 20% 넘게 받아쓰기에 실패하면 저장하지 않고 PipelineError를 낸다 (조용히 빈 대본을 만들지 않는다)."""
    note = progress or (lambda *a, **k: None)
    audio = RAW_DIR / f"{video_id}.mp3"
    note("extract", 0, 1)
    digest = file_digest(src)

    def drop_source():
        if delete_source and Path(src).resolve() != audio.resolve():
            try:
                Path(src).unlink()
            except OSError:
                pass

    if not force and corpus.get_speech_hash(video_id, db_path) == digest and corpus.material_status(video_id, db_path)["speech"] > 0:
        drop_source()
        n = corpus.material_status(video_id, db_path)["speech"]
        replayed = corpus.show_demo(db_path) if replay is None else replay
        if replayed:
            _replay(note, n, sleep)
        note("index", 1, 1)
        return {"skipped": True, "replayed": replayed, "reason": "같은 파일이 이미 받아쓰여 있어요", "chunks": n, "credits": 0.0}
    pending = RAW_DIR / f"{video_id}.pending.json"          # 받아쓰기는 끝났는데 그 뒤(용어 보정·임베딩·저장)에서 실패한 결과: 같은 파일을 다시 올리면 받아쓰기(크레딧)를 건너뛰고 여기서 잇는다
    saved = None
    if not force and pending.exists():
        try:
            saved = json.loads(pending.read_text(encoding="utf-8"))
            saved = saved if saved.get("digest") == digest else None
        except (OSError, ValueError):
            saved = None
    if saved:
        drop_source()
        note("extract", 1, 1)
        chunks, duration, r = saved["chunks"], saved["duration"], saved["r"]
        cuts = [None] * saved["cuts"]
    else:
        duration = extract_audio(src, audio)
        drop_source()
        if duration / 60 > config.STT_MAX_MINUTES:
            raise PipelineError(f"영상이 너무 길어요 ({duration / 60:.0f}분, 상한 {config.STT_MAX_MINUTES:.0f}분). 받아쓰기는 1분에 6크레딧이라 나눠서 올려 주세요")
        silences = find_silences(audio)
        cuts = plan_cuts(duration, silences)
        note("extract", 1, 1)
        r = transcribe_chunks(audio, cuts, stt=stt, workers=workers, progress=progress, silences=silences)
        if r["failed"] > max(1, len(cuts) // 5):
            raise PipelineError(f"받아쓰기에 실패한 구간이 너무 많아요 ({r['failed']}/{len(cuts)}). 저장하지 않았어요")
        chunks = corpus.chunk_segments(sentence_segments(r["parts"]))
        if not chunks:
            raise PipelineError("받아쓴 내용이 없어요 (소리가 없는 파일일 수 있어요)")
        try:
            pending.write_text(json.dumps({"digest": digest, "chunks": chunks, "duration": duration, "cuts": len(cuts),
                                           "r": {k: r.get(k, 0) for k in ("failed", "credits", "kept", "dropped", "trimmed")}}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            log.exception("받아쓴 결과를 임시로 남기지 못했어요")
    texts = [c["text"] for c in chunks]
    n_fix = -(-len(texts) // terms.BATCH) if stt is None and embedder is None else 0
    n_emb = -(-len(texts) // gateway.EMBED_BATCH)
    total = 1 + n_fix + n_emb                                             # 「정리하는 중」의 진행: 용어 목록 1 + 용어 보정 묶음 + 임베딩 묶음 (90%에 멈춰 보이지 않게)
    note("index", 0, total)
    if stt is None and embedder is None:                                  # 실제 호출일 때만: 같은 영상의 강의자료가 이미 있으면 받아쓰기의 용어 오류를 고친다 (T30d)
        try:
            gl = terms.glossary(video_id, db_path)
            note("index", 1, total)
            texts = terms.fix_many(texts, gl, progress=lambda d, n: note("index", 1 + d, total))
            for c, t in zip(chunks, texts):
                c["text"] = t
        except Exception:
            log.exception("용어 보정에 실패했어요 (받아쓴 그대로 저장해요)")
    vecs = gateway.embed_many(texts, embedder=embedder, progress=lambda d, n: note("index", 1 + n_fix + d, total))      # 작은 묶음으로 나눠 동시에 (F94)
    corpus.save_chunks(video_id, title or video_id, "speech", chunks, vecs, db_path)
    corpus.set_speech_hash(video_id, digest, db_path)
    pending.unlink(missing_ok=True)
    note("index", 1, 1)
    return {"chunks": len(chunks), "audio_sec": round(duration, 1), "cuts": len(cuts), "failed": r["failed"],
            "credits": r["credits"], "kept_sec": r["kept"], "dropped_other_speakers_sec": r["dropped"], "trimmed_pause_sec": r.get("trimmed", 0)}
