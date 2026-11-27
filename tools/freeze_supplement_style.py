"""과목의 보충 자료 모양을 고정한다: 기준 강의(영상)의 강의안 원본을 분석한 모양을 server/supplement_styles/<강좌 번호>.json에 쓴다.
그 과목의 보충 자료는 주차가 달라도 이 모양으로 그리고(바탕 틀만 그 주차 강의안에서), 파일은 손으로 다듬는다(줄 간격, 첫 줄 높이 등).
사용: python -X utf8 -m tools.freeze_supplement_style <영상 번호> [--force]   (이미 파일이 있으면 --force 없이는 덮지 않는다)"""
import json
import sys

from server import corpus, supplement, supplement_style


def main(argv):
    if not argv:
        sys.exit(__doc__)
    vid, force = argv[0], "--force" in argv
    course = corpus.get_meta(vid)["course"]
    src = supplement.source_pdf(vid)
    if not course or src is None:
        sys.exit("강좌를 모르거나 강의안 원본이 없어요")
    out = supplement_style.STYLE_DIR / f"{course}.json"
    if out.exists() and not force:
        sys.exit(f"이미 있어요: {out} (덮으려면 --force)")
    doc, prof = supplement_style._load(src)                    # 과목 모양을 덮지 않은 분석 그대로
    frozen = {k: prof[k] for k in supplement_style.FROZEN_KEYS if k in prof}
    if frozen.get("title"):
        frozen["title"] = {k: v for k, v in frozen["title"].items() if k != "pages"}          # 제목이 있는 쪽 목록은 강의안마다 다르다
    frozen["_from"] = vid
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"→ {out}")


if __name__ == "__main__":
    main(sys.argv[1:])
