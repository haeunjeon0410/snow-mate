"""개발자용 1회 도구 (영상 파일을 못 받았을 때의 대비책). 강의를 직접 재생해 두면, 스피커로 나가는 소리를 그대로 녹음해(WASAPI 루프백)
같은 강의 준비 파이프라인(speech.prepare)으로 처리하고, 그 영상의 speech 청크로 저장한다. 학교 서버에 요청을 보내지 않는다 (재생 중인 소리를 녹음할 뿐).
영상 원본을 받았다면 이 도구 대신 `python -m tools.prepare_lecture`를 쓴다 (실시간으로 재생할 필요가 없다).

사용:
  1. 강의 영상을 처음부터 1배속으로 재생한다 (끊기거나 되감거나 배속을 바꾸면 시간이 어긋난다).
  2. 바로 이어서: python -m tools.capture_lecture_audio <video_id> <분량(분)> [--title 제목]
  3. 녹음이 끝나면 쉼에서 자른 구간마다 받아쓰고(화자 분리로 학생 발언 제외) 이 영상의 speech 청크를 통째로 갈아 끼운다 (slide 청크는 그대로).
녹음은 시작 시점이 0초라서, 영상 중간부터 녹음했다면 그 시점만큼 어긋난다."""
import argparse
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
from server import corpus, speech  # noqa: E402

SAMPLE_RATE = 16000


def record(seconds: float) -> np.ndarray:
    import soundcard as sc  # 지연 임포트: 이 스크립트를 쓸 때만 필요 (pip install soundcard)
    speaker = sc.default_speaker()
    mic = sc.get_microphone(speaker.name, include_loopback=True)
    print(f"[녹음] 장치: {mic.name} / {seconds:.0f}초 / 지금 강의가 재생 중이어야 한다")
    with mic.recorder(samplerate=SAMPLE_RATE, channels=1) as rec:
        return rec.record(numframes=int(seconds * SAMPLE_RATE))


def main(video_id: str, minutes: float, title: str) -> None:
    samples = record(minutes * 60)
    pcm = np.clip(samples[:, 0] * 32767, -32768, 32767).astype(np.int16)
    path = speech.RAW_DIR / f"{video_id}.rec.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SAMPLE_RATE); w.writeframes(pcm.tobytes())
    out = speech.prepare(video_id, title or corpus.material_status(video_id).get("title") or video_id, path,
                         progress=lambda s, d, t: print(f"  {s} {d}/{t}", flush=True))
    print("완료:", out, "(이 영상의 기존 speech 청크는 모두 교체됨)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video_id")
    ap.add_argument("minutes", type=float)
    ap.add_argument("--title", default="")
    a = ap.parse_args()
    main(a.video_id, a.minutes, a.title)
