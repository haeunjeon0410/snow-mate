"""개발 편의: 확장 프로그램 파일이 바뀌었는지 알려 주는 값. 확장이 이 값을 보고 스스로 다시 불러온다."""
import hashlib
from pathlib import Path


def extension_version(directory: Path) -> str:
    """폴더 안 파일들의 이름, 수정 시각, 크기로 만든 짧은 값. 파일이 하나라도 바뀌면 달라진다."""
    h = hashlib.sha1()
    for p in sorted(directory.rglob("*")):
        if p.is_file():
            s = p.stat()
            h.update(f"{p.relative_to(directory)}|{s.st_mtime_ns}|{s.st_size}".encode())
    return h.hexdigest()[:12]
