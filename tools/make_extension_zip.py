"""확장 프로그램 폴더를 설치용 ZIP으로 묶는다 (다른 사람이 「압축해제된 확장 프로그램 로드」로 쓰게). 키나 데이터는 들어가지 않는다: extension/ 안의 파일만.
사용: python -X utf8 -m tools.make_extension_zip   → output/snowmate-extension.zip"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "extension"
OUT = ROOT / "output" / "snowmate-extension.zip"


def main():
    OUT.parent.mkdir(exist_ok=True)
    files = sorted(p for p in SRC.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, Path("snowmate-extension") / p.relative_to(SRC))
    print(f"{len(files)}개 파일, {OUT.stat().st_size / 1e6:.1f}MB → {OUT}")


if __name__ == "__main__":
    main()
