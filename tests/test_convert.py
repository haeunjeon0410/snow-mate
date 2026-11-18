"""PowerPoint 변환 일꾼(켜 둔 채로 파일을 차례로 받는 별도 프로세스): 같은 프로세스 재사용, 죽으면 다시 시작, 실패·멈춤은 None. 실제 PowerPoint 대신 가짜 일꾼으로 시험한다."""
import sys

from server import convert

FAKE = ("import sys, json, os, time\n"
        "for line in sys.stdin:\n"
        "    req = json.loads(line)\n"
        "    body = open(req['src'], 'rb').read()\n"
        "    if body == b'hang':\n"
        "        time.sleep(60)\n"
        "    elif body == b'bad':\n"
        "        print(json.dumps({'ok': False, 'error': 'boom'}), flush=True)\n"
        "    else:\n"
        "        open(req['out'], 'wb').write(b'%PDF-1.4 fake ' + b'x' * 200 + str(os.getpid()).encode())\n"
        "        print(json.dumps({'ok': True}), flush=True)\n")


def _patch(monkeypatch):
    monkeypatch.setattr(convert, "_powerpoint_available", lambda: True)
    monkeypatch.setenv("SLIDE_CONVERTER", "powerpoint")
    monkeypatch.setattr(convert._Worker, "_command", lambda self: [sys.executable, "-c", FAKE])
    monkeypatch.setattr(convert, "_worker", convert._Worker())


def test_same_process_is_reused_and_restarted_after_it_dies(monkeypatch):
    _patch(monkeypatch)
    a = convert.to_pdf(b"x", "pptx")
    pid1 = convert._worker.proc.pid
    b = convert.to_pdf(b"y", "pptx")
    assert a[:4] == b"%PDF" and b[:4] == b"%PDF" and convert._worker.proc.pid == pid1          # 켜 둔 프로세스를 다시 쓴다
    convert._worker.proc.kill()
    convert._worker.proc.wait()
    c = convert.to_pdf(b"z", "pptx")
    assert c[:4] == b"%PDF" and convert._worker.proc.pid != pid1                                # 죽었으면 새로 시작한다
    convert._worker.kill()


def test_failure_reply_and_hang_fall_back_to_none(monkeypatch):
    _patch(monkeypatch)
    assert convert.to_pdf(b"bad", "pptx") is None                                                # 변환 실패 → 글 읽기로 물러난다
    monkeypatch.setattr(convert, "TIMEOUT_SEC", 1)
    assert convert.to_pdf(b"hang", "pptx") is None                                               # 멈추면 시간 제한 뒤 None
    assert convert._worker.proc is None                                                          # 멈춘 프로세스는 버려진다
