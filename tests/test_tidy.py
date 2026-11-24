"""교수자 화면의 질문 정돈 (server/tidy.py): 바꾼 문장 저장, 이상한 결과는 원문, 같은 질문은 다시 안 보냄."""
import json

from server import tidy


def test_tidy_maps_and_caches(tmp_path):
    db = tmp_path / "t.db"
    calls = []
    def chat(m):
        calls.append(m)
        return json.dumps(["리스 기간은 어떻게 정하나요?", "n제곱이 되는 이유는 무엇인가요?"], ensure_ascii=False)
    out = tidy.tidy_many(["리스기간 뭐임", "이거 왜 n제곱임??"], chat=chat, db_path=db)
    assert out["리스기간 뭐임"] == "리스 기간은 어떻게 정하나요?"
    assert out["이거 왜 n제곱임??"] == "n제곱이 되는 이유는 무엇인가요?"
    again = tidy.tidy_many(["리스기간 뭐임"], chat=chat, db_path=db)          # 저장분을 쓴다
    assert again["리스기간 뭐임"] == "리스 기간은 어떻게 정하나요?" and len(calls) == 1
    assert tidy.cached(["이거 왜 n제곱임??", "처음 보는 질문"], db)["처음 보는 질문"] == "처음 보는 질문"


def test_tidy_falls_back_to_original(tmp_path):
    db = tmp_path / "t.db"
    wrong_count = lambda m: json.dumps(["하나만"], ensure_ascii=False)
    assert tidy.tidy_many(["a 질문", "b 질문"], chat=wrong_count, db_path=db) == {"a 질문": "a 질문", "b 질문": "b 질문"}
    too_long = lambda m: json.dumps(["가" * 500], ensure_ascii=False)
    assert tidy.tidy_many(["짧은 질문"], chat=too_long, db_path=db) == {"짧은 질문": "짧은 질문"}
    def broken(m):
        raise RuntimeError("down")
    assert tidy.tidy_many(["c 질문"], chat=broken, db_path=db) == {"c 질문": "c 질문"}
    calls = []
    ok = lambda m: (calls.append(1), json.dumps(["c 질문인가요?"], ensure_ascii=False))[1]
    assert tidy.tidy_many(["c 질문"], chat=ok, db_path=db)["c 질문"] == "c 질문인가요?" and calls      # 실패한 것은 저장하지 않아 다음에 다시 시도한다


def test_tidy_reads_math_backslashes(tmp_path):
    raw = r'["병합 정렬이 O(n \log n)인 이유는 무엇인가요?"]'          # 모델이 \log를 이스케이프 없이 넣은 실제 모양
    out = tidy.tidy_many(["병합정렬 왜 nlogn임"], chat=lambda m: raw, db_path=tmp_path / "t.db")
    assert out["병합정렬 왜 nlogn임"] == r"병합 정렬이 O(n \log n)인 이유는 무엇인가요?"
