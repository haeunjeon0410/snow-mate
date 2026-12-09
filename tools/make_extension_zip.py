"""팀원에게 줄 설치 묶음(ZIP)을 만든다. 팀원은 처음 한 번 풀어 extension 폴더를 「압축해제된 확장 프로그램 로드」로 열고, 그 뒤로는 「업데이트.bat」만 두 번 누른다.
묶음 (SNOWMATE/):
  extension/            확장 파일 + 교수자 접근 코드(preset.json). manifest.json의 version_name은 "zip"(첫 업데이트에서 main의 커밋으로 바뀐다)
  server/               서버 코드(레포에 올라간 것만) + requirements.txt: 팀원이 자기 PC에서 서버를 켠다
  서버켜기.bat           tools/teammate/서버켜기.bat: 처음 한 번 파이썬 환경·패키지를 만들고 API 키를 물어 .env에 적은 뒤 서버를 켠다(.updater/server.ps1)
  업데이트.bat           tools/teammate/업데이트.bat: GitHub main에서 extension/과 server/를 받아 덮어쓴다(.updater/update.ps1, Windows 기본 PowerShell만 쓴다)
  .updater/update.ps1   tools/teammate/update.ps1
  .updater/server.ps1   tools/teammate/server.ps1
  .updater/config.json  {repo, branch, token}. token은 .env의 TEAMMATE_GITHUB_TOKEN(이 저장소만 읽는 키). 레포에는 없고 이 묶음에만 들어간다
서버 키(.env)·데이터(data/)는 들어가지 않는다: 키는 팀원이 처음 서버를 켤 때 입력한다. 묶음은 팀원에게만 따로 전달한다.
사용: python -X utf8 -m tools.make_extension_zip   → output/snowmate-extension.zip"""
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "extension"
TEAM = ROOT / "tools" / "teammate"
OUT = ROOT / "output" / "snowmate-extension.zip"
TOP = "SNOWMATE"


def repo_name() -> str:
    url = subprocess.run(["git", "remote", "get-url", "origin"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    m = re.search(r"github\.com[:/]([^/]+/[^/.]+)", url)
    return m.group(1) if m else ""


def tracked(folder: str = "extension") -> list[Path]:
    """레포에 올라간 파일만 묶는다: 작업 폴더에 둔 시안 그림 같은 것이 팀원에게 가지 않게 (팀원의 「업데이트.bat」이 받는 것도 main의 extension/·server/다).
    git을 쓸 수 없으면 폴더의 파일 전부."""
    out = subprocess.run(["git", "ls-files", "-z", folder], cwd=ROOT, capture_output=True).stdout.decode("utf-8", "replace").split(chr(0))
    files = sorted(ROOT / f for f in out if f and (ROOT / f).is_file())
    return files or sorted(p for p in (ROOT / folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def main():
    OUT.parent.mkdir(exist_ok=True)
    sys.path.insert(0, str(ROOT))
    from server import config                                               # .env를 읽는다
    code = config.INSTRUCTOR_KEY or config.REMOTE_KEY                      # 터널로 교수자 화면을 열 때의 코드: 받는 사람이 입력하지 않게 한다
    token, repo = os.environ.get("TEAMMATE_GITHUB_TOKEN", "").strip(), repo_name()
    files = tracked()
    manifest = (SRC / "manifest.json").read_text(encoding="utf-8")
    manifest = re.sub(r'("version"\s*:\s*"[^"]*",)', r'\1' + '\n  "version_name": "zip",', manifest, count=1)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        preset = {"key": code, **({"gh": {"repo": repo, "token": token}} if token and repo else {})}          # gh: 확장이 tunnel 브랜치에서 터널 주소를 읽을 곳(demo_launcher가 올린다)
        z.writestr(f"{TOP}/extension/preset.json", json.dumps(preset))
        for p in files:
            arc = f"{TOP}/extension/{p.relative_to(SRC).as_posix()}"
            if p.name == "manifest.json" and p.parent == SRC:
                z.writestr(arc, manifest)
            else:
                z.write(p, arc)
        server = tracked("server")
        for p in server:
            z.write(p, f"{TOP}/{p.relative_to(ROOT).as_posix()}")
        z.write(ROOT / "requirements.txt", f"{TOP}/requirements.txt")
        z.write(TEAM / "서버켜기.bat", f"{TOP}/서버켜기.bat")
        z.write(TEAM / "server.ps1", f"{TOP}/.updater/server.ps1")
        if token and repo:
            z.write(TEAM / "업데이트.bat", f"{TOP}/업데이트.bat")
            z.write(TEAM / "update.ps1", f"{TOP}/.updater/update.ps1")
            z.writestr(f"{TOP}/.updater/config.json", json.dumps({"repo": repo, "branch": "main", "token": token}))
    print(f"확장 파일 {len(files)}개(교수자 코드 포함), 서버 파일 {len(server)}개, {OUT.stat().st_size / 1e6:.1f}MB → {OUT}")
    print("API 키는 묶음에 없어요. 팀원이 「서버켜기.bat」을 처음 누를 때 입력하니, 키는 따로 전달해 주세요.")
    if not (token and repo):
        print("주의: .env에 TEAMMATE_GITHUB_TOKEN이 없어 「업데이트.bat」을 넣지 않았어요. 이 묶음은 업데이트가 안 되는 예전 방식이에요.")


if __name__ == "__main__":
    main()
