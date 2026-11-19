"""확장 프로그램 폴더를 설치용 ZIP으로 묶는다 (다른 사람이 「압축해제된 확장 프로그램 로드」로 쓰게). extension/ 안의 파일과 교수자 접근 코드(preset.json)만 들어간다(서버 키·데이터는 없음).
사용: python -X utf8 -m tools.make_extension_zip   → output/snowmate-extension.zip"""
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "extension"
OUT = ROOT / "output" / "snowmate-extension.zip"


def main():
    OUT.parent.mkdir(exist_ok=True)
    files = sorted(p for p in SRC.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    sys.path.insert(0, str(ROOT))
    from server import config
    code = config.INSTRUCTOR_KEY or config.REMOTE_KEY                      # 터널로 교수자 화면을 열 때의 코드: ZIP 안에 넣어 받는 사람이 입력하지 않게 한다 (ZIP은 개인에게만 전달)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("snowmate-extension/preset.json", json.dumps({"key": code}))
        for p in files:
            z.write(p, Path("snowmate-extension") / p.relative_to(SRC))
    print(f"{len(files) + 1}개 파일(교수자 코드 포함), {OUT.stat().st_size / 1e6:.1f}MB → {OUT}")


if __name__ == "__main__":
    main()
