"""벡터 캐시: 한도를 넘으면 오래 안 쓴 것부터 버리고, 데이터가 바뀌면 다시 읽고, 강좌 검색은 이 영상 자신을 뺀다."""
import numpy as np

from conftest import fake_embed
from server import config, corpus


def test_cache_evicts_least_recently_used_beyond_the_limit(monkeypatch):
    monkeypatch.setattr(config, "VECTOR_CACHE_MB", 1)
    c = corpus._VectorCache()
    mb = lambda: np.zeros((256, 1024), dtype=np.float32)              # 1MB
    half = lambda: np.zeros((128, 1024), dtype=np.float32)            # 0.5MB
    c.put("a", 1, [], half()); c.put("b", 1, [], half())
    assert len(c) == 2
    c.get("a", 1)                                                       # a를 최근에 썼다
    c.put("c", 1, [], half())                                           # 한도(1MB)를 넘는다 → 가장 오래 안 쓴 b가 빠진다
    assert c.get("b", 1) is None and c.get("a", 1) is not None and c.get("c", 1) is not None
    c.put("big", 1, [], mb())
    assert len(c) == 1 and c.get("big", 1) is not None                  # 하나뿐이면 한도를 넘어도 둔다 (방금 쓴 것을 버리지 않는다)
    assert c.get("big", 2) is None                                      # 버전이 다르면 없는 것으로


def test_video_and_course_loads_are_cached_and_refreshed(tmp_path):
    db = tmp_path / "v.db"
    for vid, week in (("v1", 1), ("v2", 2)):
        ch = [{"kind": "slide", "page": 1, "text": f"{vid} 자료 한 쪽 내용"}]
        corpus.save_chunks(vid, vid, "slide", ch, fake_embed([c["text"] for c in ch]), db)
        corpus.set_meta(vid, course="C", course_title="과목", week=week, title=vid, overwrite=True, path=db)
    a = corpus.load_course_all("C", db)
    b = corpus.load_course_all("C", db)
    assert a is not None and b[1] is a[1]                               # 두 번째는 같은 행렬 (다시 읽지 않았다)
    only_v2 = corpus.load_course("C", "v1", db)
    assert [c["video_id"] for c in only_v2[0]] == ["v2"] and only_v2[1].shape[0] == 1
    assert corpus.load_course("C", "nobody", db)[1].shape[0] == 2
    ch = [{"kind": "slide", "page": 2, "text": "v1 새로 들어온 쪽"}]
    corpus.save_chunks("v1", "v1", "slide", ch, fake_embed(["v1 새로 들어온 쪽"]), db)
    assert corpus.load_course_all("C", db)[1].shape[0] == 2 and corpus.load_course_all("C", db)[1] is not a[1]   # 내용이 바뀌면 다시 읽는다
    assert corpus.load_course_all("none", db) is None
