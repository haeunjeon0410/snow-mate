"""서버와 터널(Cloudflare 임시 터널)을 한 번에 켜고, 팀원에게 줄 서버 주소와 교수자 코드를 화면에 보여 준다. 닫으면(Ctrl+C 또는 창 닫기) 둘 다 꺼진다.
사용: start-demo.bat 을 더블클릭 (또는 python -X utf8 -m tools.demo_launcher)
cloudflared 위치: 환경 변수 CLOUDFLARED_PATH, 없으면 저장소 옆의 ../cloudflared/cloudflared.exe, 없으면 PATH.
터널 주소(trycloudflare.com)는 켤 때마다 새로 나오고 켜 두는 동안은 바뀌지 않는다. 주소는 클립보드에 복사하고, 저장소의 tunnel 브랜치에도 올려 팀원 확장이 스스로 따라오게 한다."""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8790
URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def find_cloudflared() -> str | None:
    for c in (os.environ.get("CLOUDFLARED_PATH"), str(ROOT.parent / "cloudflared" / "cloudflared.exe"), shutil.which("cloudflared")):
        if c and Path(c).exists():
            return c
    return None


def publish_url(url: str) -> bool:
    """팀원 확장이 주소를 스스로 따라오게 저장소의 tunnel 브랜치에 server.json 하나만 올린다(커밋 하나를 매번 덮어씀).
    작업 폴더와 main은 건드리지 않는다: git 내부 명령으로 파일·트리·커밋을 만들고 그 커밋만 push한다. 팀원 확장은 묶음에 든 읽기 전용 키로 이 파일을 읽는다(background.js)."""
    def git(*args, data=None):
        r = subprocess.run(["git", *args], cwd=ROOT, input=data.encode("utf-8") if data is not None else None, capture_output=True, timeout=60)          # 바이트로 넘긴다: 글자 모드는 Windows에서 줄바꿈을 \r\n으로 바꿔 파일 이름이 "server.json\r"이 됐다
        if r.returncode:
            raise RuntimeError(r.stderr.decode("utf-8", "replace").strip()[-200:])
        return r.stdout.decode("utf-8", "replace").strip()
    try:
        body = json.dumps({"url": url, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}) + "\n"
        blob = git("hash-object", "-w", "--stdin", data=body)
        tree = git("mktree", data=f"100644 blob {blob}\tserver.json\n")
        commit = git("commit-tree", tree, "-m", f"tunnel address {time.strftime('%m-%d %H:%M')}")
        git("push", "-f", "origin", f"{commit}:refs/heads/tunnel")
        return True
    except Exception as e:                                                     # push가 안 돼도 서버와 터널은 그대로 쓴다 (주소를 직접 알려 주면 된다)
        print(f"주소를 GitHub에 올리지 못했어요: {e}")
        return False


def healthy() -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def main() -> int:
    sys.stdout.reconfigure(line_buffering=True)                 # 파이프로 보내도 줄마다 바로 보이게
    exe = find_cloudflared()
    if not exe:
        print("cloudflared를 찾지 못했어요. CLOUDFLARED_PATH를 정하거나 ../cloudflared/cloudflared.exe에 두세요.")
        return 1
    if healthy():
        print(f"{PORT} 포트에 이미 서버가 켜져 있어요. 그 서버를 그대로 쓰고 터널만 엽니다.")
        server = None
    else:
        env = {**os.environ, "PYTHONUTF8": "1", "SNOWMATE_DEV": "0"}          # 시연·팀원용은 개발 모드를 끈다: 켜 두면 열린 탭마다 2초마다 서버(터널)를 두드리고, 이 PC에서 확장 파일이 바뀌면 연결된 화면이 저절로 새로고침됐다 (11/27 「버벅인다」)
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "server.main:app", "--host", "127.0.0.1", "--port", str(PORT)], cwd=ROOT, env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("서버를 켜는 중… (처음엔 1분 가까이 걸릴 수 있어요)")
        for _ in range(180):
            if healthy():
                break
            if server.poll() is not None:
                print("서버가 켜지지 않았어요. start-server.bat으로 오류를 확인해 주세요.")
                return 1
            time.sleep(1)
        else:
            print("서버가 시간 안에 켜지지 않았어요.")
            server.kill()
            return 1
    print("터널을 여는 중…")
    tunnel = subprocess.Popen([exe, "tunnel", "--url", f"http://127.0.0.1:{PORT}", "--no-autoupdate"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    found: list[str] = []

    def reader():
        for line in tunnel.stdout:
            m = URL_RE.search(line)
            if m and not found:
                found.append(m.group(0))
    threading.Thread(target=reader, daemon=True).start()
    try:
        for _ in range(60):
            if found or tunnel.poll() is not None:
                break
            time.sleep(1)
        if not found:
            print("터널 주소를 받지 못했어요. 인터넷 연결을 확인해 주세요.")
            return 1
        sys.path.insert(0, str(ROOT))
        from server import config
        code = config.INSTRUCTOR_KEY or config.REMOTE_KEY
        url = found[0]
        try:
            subprocess.run(["clip"], input=url.encode("utf-16"), check=False)
        except OSError:
            pass
        shared = publish_url(url)
        print()
        print("=" * 60)
        print("  팀원에게 알려 줄 것")
        print(f"  서버 주소 : {url}   (클립보드에 복사했어요)")
        if shared:
            print("  → GitHub에 올렸어요. 팀원 확장은 1분 안에 이 주소로 스스로 바뀌어요(보내지 않아도 돼요).")
        print(f"  교수자 코드: {code}   (교수자 화면을 볼 때 한 번만 입력)")
        print("  이 창을 닫으면 서버와 터널이 함께 꺼져요.")
        print("=" * 60)
        while tunnel.poll() is None and (server is None or server.poll() is None):
            time.sleep(2)
        print(f"터널이나 서버가 멈췄어요 (터널 {tunnel.poll()}, 서버 {None if server is None else server.poll()}). 다시 실행해 주세요.")
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        tunnel.kill()
        if server is not None:
            server.kill()


if __name__ == "__main__":
    sys.exit(main())
