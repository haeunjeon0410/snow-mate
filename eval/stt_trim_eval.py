"""받아쓰기에 보내는 소리에서 긴 쉼을 줄이면 얼마나 줄고, 받아쓴 글이 달라지는가 (ADR-0057, F138).
1. 줄어드는 길이(크레딧 없음): 강의 파일마다 소리를 뽑아 쉼을 찾고, 서비스와 같은 구간·같은 규칙(speech.speech_spans, config.STT_PAUSE_KEEP_SEC)으로 보낼 길이를 센다.
2. 받아쓴 글 비교(--ab 분, 실제 받아쓰기): 한 강의의 이어진 구간들을 그대로 / 쉼을 줄여 한 번씩 받아쓰고 교수님 말(가장 오래 말한 화자)을 견준다.
   같은 소리를 두 번 받아써도 글이 조금 다를 수 있어, 앞의 두 구간은 그대로 한 번 더 받아써 그 흔들림을 함께 적는다.
   닮은 정도: 띄어쓰기·문장부호를 뺀 글자 열의 difflib 비율(1.0이면 같음).
사용: python -X utf8 -m eval.stt_trim_eval <강의 파일>... [--ab 5 --ab-file <파일> --ab-start 600]
비용: 1은 0. 2는 (분 × 6) × 약 1.9 + 두 구간 다시 받아쓰기 약 10크레딧 (5분이면 약 65)."""
import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")
import argparse
import difflib
import json
import re
import tempfile
import time
from pathlib import Path

from server import config, gateway, speech


def squash(t: str) -> str:
    return re.sub(r"[\s.,!?·…~\-\"'「」()]+", "", t or "")


def sim(a: str, b: str) -> float:
    return round(difflib.SequenceMatcher(None, squash(a), squash(b), autojunk=False).ratio(), 3)


def plan(src: Path, tmp: Path):
    audio = tmp / (re.sub(r"\W+", "_", src.stem) + ".mp3")
    dur = speech.extract_audio(src, audio)
    silences = speech.find_silences(audio)
    cuts = speech.plan_cuts(dur, silences)
    spans = [speech.speech_spans(s, e, silences, config.STT_PAUSE_KEEP_SEC) for s, e in cuts]
    sent = sum(sum(b - a for a, b in sp) for sp in spans)
    return audio, dur, cuts, spans, sent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--ab", type=float, default=0, help="이 분만큼의 이어진 구간을 두 가지로 받아쓴다 (0이면 안 함)")
    ap.add_argument("--ab-file", default=None)
    ap.add_argument("--ab-start", type=float, default=600.0)
    a = ap.parse_args()
    out = {"keep_sec": config.STT_PAUSE_KEEP_SEC, "lectures": []}
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        plans = {}
        for f in a.files:
            src = Path(f)
            audio, dur, cuts, spans, sent = plan(src, tmp)
            plans[str(src)] = (audio, cuts, spans)
            row = {"file": src.name, "minutes": round(dur / 60, 1), "sent_minutes": round(sent / 60, 1), "trimmed_pct": round((1 - sent / dur) * 100, 1),
                   "credits_before": round(dur / 60 * 6, 1), "credits_after": round(sent / 60 * 6, 1)}
            out["lectures"].append(row)
            print(f"{src.name[:26]:26s} {row['minutes']:5.1f}분 → 보내는 길이 {row['sent_minutes']:5.1f}분 (−{row['trimmed_pct']}%), 받아쓰기 {row['credits_before']} → {row['credits_after']}크레딧", flush=True)
        tot_b = sum(r["credits_before"] for r in out["lectures"]); tot_a = sum(r["credits_after"] for r in out["lectures"])
        out["total_trimmed_pct"] = round((1 - tot_a / tot_b) * 100, 1)
        print(f"합계: {tot_b:.0f} → {tot_a:.0f}크레딧 (−{out['total_trimmed_pct']}%)")
        if a.ab > 0:
            audio, cuts, spans = plans[str(Path(a.ab_file or a.files[0]))]
            idx = [i for i, (s, e) in enumerate(cuts) if s >= a.ab_start and e <= a.ab_start + a.ab * 60 + 30][: max(1, int(a.ab * 60 / speech.TARGET_SEC))]
            rows = []
            for n, i in enumerate(idx):
                s, e = cuts[i]
                plain = gateway.transcribe(speech.cut_audio(audio, s, e), f"p{i}.mp3")
                cut = gateway.transcribe(speech.cut_audio(audio, s, e, spans[i]), f"t{i}.mp3")
                tp, tc = speech.main_speaker_text(plain["segments"])["text"], speech.main_speaker_text(cut["segments"])["text"]
                row = {"start": round(s, 1), "sec": round(e - s, 1), "sent_sec": round(cut["duration"], 1), "credits_plain": plain["credits"], "credits_trimmed": cut["credits"],
                       "chars_plain": len(squash(tp)), "chars_trimmed": len(squash(tc)), "similarity": sim(tp, tc)}
                if n < 2:                                          # 같은 소리를 한 번 더: 받아쓰기 자체의 흔들림
                    again = gateway.transcribe(speech.cut_audio(audio, s, e), f"r{i}.mp3")
                    row["similarity_same_audio_twice"] = sim(tp, speech.main_speaker_text(again["segments"])["text"])
                    row["credits_again"] = again["credits"]
                rows.append(row)
                print(f"  구간 {s:6.1f}초 {row['sec']:4.1f}초 → {row['sent_sec']:4.1f}초, 글자 {row['chars_plain']} / {row['chars_trimmed']}, 닮음 {row['similarity']}"
                      + (f", 같은 소리 두 번 {row['similarity_same_audio_twice']}" if "similarity_same_audio_twice" in row else ""), flush=True)
            cp, ct = sum(r["credits_plain"] for r in rows), sum(r["credits_trimmed"] for r in rows)
            out["ab"] = {"file": Path(a.ab_file or a.files[0]).name, "segments": rows, "credits_plain": round(cp, 2), "credits_trimmed": round(ct, 2),
                         "similarity_mean": round(sum(r["similarity"] for r in rows) / len(rows), 3), "similarity_min": min(r["similarity"] for r in rows),
                         "same_audio_twice": [r["similarity_same_audio_twice"] for r in rows if "similarity_same_audio_twice" in r],
                         "chars_plain": sum(r["chars_plain"] for r in rows), "chars_trimmed": sum(r["chars_trimmed"] for r in rows)}
            print(f"받아쓰기 과금: 그대로 {cp:.1f} → 쉼 줄임 {ct:.1f}크레딧 (−{(1 - ct / cp) * 100:.1f}%), 닮음 평균 {out['ab']['similarity_mean']} (최소 {out['ab']['similarity_min']}), "
                  f"같은 소리 두 번 {out['ab']['same_audio_twice']}, 글자 수 {out['ab']['chars_plain']} / {out['ab']['chars_trimmed']}")
    path = config.ROOT / "eval" / "out" / f"stt_trim_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
