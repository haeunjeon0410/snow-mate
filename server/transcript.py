"""대본 파일 읽기: SRT, VTT, 또는 {start,end,text} 목록 JSON."""
import json
import re

_TIME = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})")


def _sec(h, m, s, ms) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def parse_cues(text: str) -> list[dict]:
    """SRT/VTT 본문 → [{start, end, text}]. 태그를 지우고, 바로 앞과 같은 글은 한 번만 남긴다 (자동 자막에 흔하다)."""
    segs = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = block.strip().split("\n")
        for i, line in enumerate(lines):
            m = _TIME.search(line)
            if not m:
                continue
            g = m.groups()
            body = re.sub(r"<[^>]+>", "", " ".join(lines[i + 1:])).strip()
            if body and (not segs or segs[-1]["text"] != body):
                segs.append({"start": _sec(*g[0:4]), "end": _sec(*g[4:8]), "text": body})
            break
    return segs


def load(path: str) -> list[dict]:
    with open(path, encoding="utf-8-sig") as f:
        raw = f.read()
    if path.lower().endswith(".json"):
        data = json.loads(raw)
        return data["segments"] if isinstance(data, dict) else data
    return parse_cues(raw)
