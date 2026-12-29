"""시연 묶음(tools/make_extension_zip --demo)의 데이터를 점검한다: 모델을 막고 강좌의 교수자 화면(묶음·리포트·제안·확인 필요·분석 보기·학기 전체)과
학생 화면의 저장분(지난 강의 복습, 챕터)을 불러, 모델이 필요한 화면과 그동안 읽은 저장분(ai_cache)의 키를 JSON으로 찍는다.
묶음을 만드는 쪽이 이 키만 남기고, 남긴 뒤 다시 돌려 모델이 필요한 화면이 없는지 본다. 이 폴더(서버 루트)의 data/를 쓴다.
사용: python -X utf8 -m tools.demo_kit_check <강좌 번호>"""
import json
import os
import sys

os.environ["SNOWMATE_NO_WARM"] = "1"
from server import corpus, gateway, insights, learn, recap, report, review, semester, supplement, tidy


class Miss(Exception):
    pass


def boom(*a, **k):
    raise Miss()


def main(course: str) -> None:
    for name in ("_post_cached", "chat", "embed", "chat_stream"):
        if hasattr(gateway, name):
            setattr(gateway, name, boom)
    keys: set[str] = set()
    get, many, latest = corpus.cache_get, corpus.cache_get_many, corpus.cache_latest

    def log_get(key, path=None):
        keys.add(key)
        return get(key, path)

    def log_many(ks, path=None):
        got = many(ks, path)
        keys.update(got)
        return got

    def log_latest(prefix, contains, path=None):
        with corpus.connect(path) as con:
            row = con.execute(r"SELECT key FROM ai_cache WHERE key LIKE ? ESCAPE '\' ORDER BY rowid DESC LIMIT 1",
                              (prefix.replace("%", r"\%").replace("_", r"\_") + "%" + contains + "%",)).fetchone()
        if row:
            keys.add(row[0])
        return latest(prefix, contains, path)
    corpus.cache_get, corpus.cache_get_many, corpus.cache_latest = log_get, log_many, log_latest
    miss, lectures = [], 0
    for v in corpus.list_videos(course):
        vid = v["video_id"]
        calls = [("복습", recap.recap), ("챕터", getattr(learn, "chapters", None))]
        if v.get("questions"):
            lectures += 1
            calls += [("묶음", insights.insights), ("리포트", report.report), ("제안", report.suggestions), ("확인 필요", review.pending), ("분석 보기", supplement.result_for)]
        for name, fn in calls:
            if fn is None:
                continue
            try:
                fn(vid)
            except Miss:
                miss.append(f"{v.get('title')}: {name}")
            except Exception as e:
                if name not in ("챕터",):
                    miss.append(f"{v.get('title')}: {name} 오류 {type(e).__name__}")
    try:
        semester.semester(course)
    except Miss:
        miss.append("학기 전체")
    with corpus.connect() as con:
        texts = [r[0] for r in con.execute("SELECT text FROM questions WHERE video_id IN (SELECT id FROM videos WHERE course=?)", (course,)) if r[0]]
    keys.update(tidy._key(t) for t in texts)                          # 새 질문이 들어와 묶음을 다시 계산할 때 기존 질문을 다시 다듬지 않게
    print(json.dumps({"lectures": lectures, "miss": miss, "keys": sorted(keys)}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1])
