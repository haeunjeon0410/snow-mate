"""PowerPoint(.ppt, .pptx)를 PDF로 바꾼다 (ADR-0018 보강): PDF가 되면 쪽 화면(근거를 누르면 교재가 뜨는 것)과 그림 속 글자 읽기를 그대로 쓸 수 있다.
변환기는 이 컴퓨터에 있는 것을 쓴다: Windows의 PowerPoint(자동 조작) 또는 LibreOffice(soffice). 없거나 실패하면 None을 돌려주고, 호출한 쪽이 글만 읽는 방법(server/office.py)으로 물러난다.
- 변환은 별도 프로세스에서 시간 제한을 두고 한다 (프로그램이 멈추거나 이상한 파일에서 서버가 같이 멈추지 않게).
- 한 번에 하나만 한다 (PowerPoint 자동 조작은 동시에 여러 개를 감당하지 못한다).
- 신뢰할 수 없는 파일을 Office 프로그램으로 여는 것이므로 서버로 배포할 때는 격리된 환경이 필요하다 (ADR-0018)."""
import json
import logging
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

_log = logging.getLogger("snowmate.convert")
TIMEOUT_SEC = 180
IDLE_SEC = 90
_lock = threading.Lock()


def _mode() -> str:
    """SLIDE_CONVERTER: auto(기본) | powerpoint | libreoffice | none."""
    return os.environ.get("SLIDE_CONVERTER", "auto").lower()


def _powerpoint_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "PowerPoint.Application"))
        import importlib.util
        return importlib.util.find_spec("win32com") is not None
    except Exception:
        return False


def _soffice() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice")


def available() -> str | None:
    """쓸 수 있는 변환기 이름("powerpoint" | "libreoffice") 또는 None."""
    mode = _mode()
    if mode == "none":
        return None
    if mode in ("auto", "powerpoint") and _powerpoint_available():
        return "powerpoint"
    if mode in ("auto", "libreoffice") and _soffice():
        return "libreoffice"
    return None


def to_pdf(data: bytes, kind: str) -> bytes | None:
    """PowerPoint 파일 바이트 → PDF 바이트. 변환기가 없거나 실패하거나 시간이 넘으면 None."""
    which = available()
    if which is None:
        return None
    with _lock, tempfile.TemporaryDirectory(prefix="snowmate_conv_") as d:
        src = Path(d) / f"in.{kind}"
        out = Path(d) / "out.pdf"
        src.write_bytes(data)
        try:
            if which == "powerpoint":
                err = _worker.convert(str(src), str(out), TIMEOUT_SEC)
                r = subprocess.CompletedProcess([], 0 if err is None else 1, b"", (err or "").encode("utf-8"))
            else:
                r = subprocess.run([_soffice(), "--headless", "--convert-to", "pdf", "--outdir", d, str(src)], capture_output=True, timeout=TIMEOUT_SEC)
                if (Path(d) / "in.pdf").exists():
                    (Path(d) / "in.pdf").replace(out)
        except subprocess.TimeoutExpired:
            _log.warning("PowerPoint 변환이 %d초를 넘겨 멈췄어요 (글만 읽는 방법으로 물러납니다)", TIMEOUT_SEC)
            return None
        except Exception:
            _log.exception("PowerPoint 변환을 시작하지 못했어요")
            return None
        if not out.exists() or out.stat().st_size < 100:
            _log.warning("PowerPoint 변환에 실패했어요 (%s): %s", which, (r.stderr or b"")[-200:].decode("utf-8", "ignore"))
            return None
        pdf = out.read_bytes()
        return pdf if pdf[:4] == b"%PDF" else None


class _Worker:
    """PowerPoint를 켜 둔 채로 파일을 차례로 받는 별도 프로세스. 파일마다 PowerPoint를 새로 켜고 끄면 파일당 5.5초인데 켜 둔 채로 하면 1.4초다(F82). 90초 동안 일이 없으면 스스로 끝난다."""

    def __init__(self):
        self.proc = None
        self._lines: "queue.Queue[str]" = queue.Queue()

    def _command(self) -> list[str]:
        return [sys.executable, "-m", "server.convert", "--serve"]

    def _start(self):
        self.proc = subprocess.Popen(self._command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     cwd=str(Path(__file__).resolve().parent.parent), text=True, encoding="utf-8", bufsize=1)
        self._lines = queue.Queue()
        threading.Thread(target=lambda p=self.proc, q=self._lines: [q.put(line) for line in p.stdout], daemon=True).start()

    def convert(self, src: str, out: str, timeout: float) -> str | None:
        """None이면 성공, 아니면 실패 이유. 호출한 쪽이 이미 잠금을 잡고 있다(한 번에 하나)."""
        for attempt in range(2):                                   # 꺼져 있던 프로세스(쉬다가 끝남)에 보내면 한 번 다시 시작해서 보낸다
            if self.proc is None or self.proc.poll() is not None:
                self._start()
            try:
                self.proc.stdin.write(json.dumps({"src": src, "out": out}) + "\n")
                self.proc.stdin.flush()
            except (OSError, ValueError):
                self.proc = None
                continue
            try:
                reply = json.loads(self._lines.get(timeout=timeout))
            except queue.Empty:
                self.kill()
                raise subprocess.TimeoutExpired("powerpoint", timeout)
            except ValueError:
                return "응답을 읽지 못했어요"
            return None if reply.get("ok") else str(reply.get("error", ""))[:200]
        return "변환 프로세스를 시작하지 못했어요"

    def kill(self):
        if self.proc is not None:
            try:
                self.proc.kill()
            except OSError:
                pass
            self.proc = None


_worker = _Worker()


def _powerpoint_serve() -> int:
    """별도 프로세스: 표준 입력으로 {"src","out"} 한 줄씩 받아 PDF로 저장하고 {"ok": true} 한 줄을 돌려준다. PowerPoint는 한 번 켜서 계속 쓰고, 90초 동안 일이 없으면 끝낸다."""
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    state = {"app": None, "last": time.time()}

    def app():
        if state["app"] is None:
            state["app"] = win32com.client.DispatchEx("PowerPoint.Application")
        return state["app"]

    def idle_watch():
        while True:
            time.sleep(10)
            if time.time() - state["last"] > IDLE_SEC:
                try:
                    if state["app"] is not None:
                        state["app"].Quit()
                finally:
                    os._exit(0)
    threading.Thread(target=idle_watch, daemon=True).start()
    for line in sys.stdin:
        state["last"] = time.time()
        try:
            req = json.loads(line)
            pres = app().Presentations.Open(req["src"], True, False, False)
            try:
                pres.SaveAs(req["out"], 32)
            finally:
                pres.Close()
            reply = {"ok": True}
        except Exception as e:
            state["app"] = None                                         # 다음 요청에서 PowerPoint를 새로 켠다
            reply = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        print(json.dumps(reply, ensure_ascii=False), flush=True)
        state["last"] = time.time()
    try:
        if state["app"] is not None:
            state["app"].Quit()
    finally:
        pythoncom.CoUninitialize()
    return 0


def _powerpoint_worker(src: str, out: str) -> int:
    """별도 프로세스에서: PowerPoint를 창 없이 열어 PDF로 저장한다. 새 인스턴스를 쓰므로 사용자가 열어 둔 PowerPoint와 섞이지 않는다."""
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    app = None
    try:
        app = win32com.client.DispatchEx("PowerPoint.Application")
        pres = app.Presentations.Open(src, True, False, False)          # 파일, 읽기 전용, 제목 없음 아님, 창 없음
        try:
            pres.SaveAs(out, 32)                                         # 32 = PDF
        finally:
            pres.Close()
        return 0
    except Exception as e:
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        return 1
    finally:
        try:
            if app is not None:
                app.Quit()
        except Exception:
            pass
        pythoncom.CoUninitialize()


if __name__ == "__main__":
    sys.exit(_powerpoint_serve() if sys.argv[1:] == ["--serve"] else _powerpoint_worker(sys.argv[1], sys.argv[2]))
