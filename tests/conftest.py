import hashlib
import os
os.environ["SLIDE_CONVERTER"] = "none"            # 시험은 이 컴퓨터의 PowerPoint를 띄우지 않는다 (변환은 따로 가짜로, 실제 변환은 SNOWMATE_TEST_POWERPOINT=1일 때만)
os.environ["SNOWMATE_NO_CACHE"] = "1"            # 평가 스크립트를 import하면 개발 목적 환경이 켜지는데, 시험은 디스크 캐시와 잔액 조회(실제 네트워크)를 쓰지 않는다
os.environ.setdefault("SNOWMATE_NO_WARM", "1")      # 시험 중에는 질문 뒤 미리 계산(백그라운드)을 하지 않는다
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def fake_embed(texts):
    """단어 해시로 만든 가짜 임베딩. 단어가 겹칠수록 가까워진다. 키 없이 검색 로직을 시험하려는 용도."""
    out = np.zeros((len(texts), 128), dtype=np.float32)
    for i, t in enumerate(texts):
        for w in t.split():
            out[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % 128] += 1.0
    return out / np.linalg.norm(out, axis=1, keepdims=True).clip(min=1e-9)


@pytest.fixture(autouse=True)
def pin_embedding_settings(monkeypatch):
    """시험은 가짜 임베딩(단어 해시)을 쓴다: 모델 이름과 기준값을 그에 맞춰 고정한다 (실제 모델의 눈금과 다르다)."""
    from server import config
    monkeypatch.setattr(config, "EMBED_MODEL", "fake")
    monkeypatch.setattr(config, "CLUSTER_EMBED_MODEL", "fake")
    monkeypatch.setattr(config, "MIN_SIMILARITY", 0.25)
    monkeypatch.setattr(config, "ELSEWHERE_MIN_SIMILARITY", 0.45)
    monkeypatch.setattr(config, "SLIDE_MIN_SIMILARITY", 0.35)
    monkeypatch.setattr(config, "SUPPLEMENT_MIN_SIMILARITY", 0.45)
    monkeypatch.setattr(config, "API_KEY", "")                 # .env에 키가 있어도 시험이 실제 게이트웨이(크레딧)를 부르지 않게: 가짜로 바꾸지 않은 호출은 「키 없음」 오류로 끝난다
    monkeypatch.setattr(config, "DEV_API_KEY", "")
    monkeypatch.setattr(config, "SHOW_DEMO_DEFAULT", True)     # 가상 데이터 스위치의 처음 값은 서버 모드를 따른다: 시험은 켠 상태(시연 모드)에서 시작한다 (끈 상태는 test_demo_switch.py)


@pytest.fixture(autouse=True)
def keep_generated_files_out_of_data(monkeypatch, tmp_path):
    """시험이 실제 data 폴더에 강의자료 원본·보충 자료 PDF를 남기지 않게 임시 폴더로 돌린다."""
    from server import ingest, supplement
    monkeypatch.setattr(ingest, "SOURCE_DIR", tmp_path / "sources")
    monkeypatch.setattr(supplement, "PDF_DIR", tmp_path / "supplements")


def import_eval(name: str):
    """eval 스크립트 모듈을 불러오되, 모듈이 켜는 환경(기록 끄기·개발 목적)은 되돌린다.
    그대로 두면 뒤에 도는 시험 전부에서 질문 기록이 꺼져 기록을 세는 시험 20개가 깨졌다."""
    import importlib
    keys = ("SNOWMATE_NO_RECORD", "SNOWMATE_PURPOSE")
    saved = {k: os.environ.get(k) for k in keys}
    try:
        return importlib.import_module(name)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class _DropJobs:
    def submit(self, fn, *a, **k):
        return None


@pytest.fixture(autouse=True)
def no_background_answer_review(monkeypatch):
    """답 판정(review.consider)은 이제 인용한 답마다 백그라운드 일을 만든다(ADR-0064). 시험 중에는 버린다:
    끝나지 않은 일이 다음 시험의 DB와 가짜 모델 사이에서 돌 수 있다. 판정을 보는 시험(test_review.py)은 submit을 따로 바꾼다."""
    from server import review
    monkeypatch.setattr(review, "_pool", _DropJobs())


@pytest.fixture
def lecture():
    """10분짜리 가상 강의: 앞 5분은 한계비용, 뒤 5분은 독점 시장."""
    segs = []
    for i in range(60):
        topic = "한계비용 은 생산량 을 한 단위 늘릴 때 추가 로 드는 비용 이다" if i < 30 else "독점 기업 은 가격 을 직접 정하고 생산량 을 줄인다"
        segs.append({"start": i * 10.0, "end": i * 10.0 + 10.0, "text": f"{topic} 문장{i}"})
    return segs
