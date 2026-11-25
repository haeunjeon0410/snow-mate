"""보충 강좌 추천: KOCW 결과 읽기, 핵심 낱말, 학생 질문과 가까운 순, 저장, 실패하면 빈 목록."""
import numpy as np

from server import videorec

PAGE = """
<dl><dt class="photoStyle"><span class="photo"><a href="/home/cview.do?cid=aaaa1111"><img alt="x"></a></span></dt>
<dd><dl><dt><strong ><a href="/home/cview.do?cid=aaaa1111">경영학원론</a><span></span></strong><!-- [3Y|2020||1] --></dt>
<dd class="writer"><span class="first-child">가대학교</span><span name="spProfessorName">김교수</span></dd>
<dd class="dd680">경영 전반을 다룬다. 리스 이야기는 조금.</dd></dl></dd></dl>
<dl><dt class="photoStyle"><span class="photo"><a href="/home/cview.do?cid=bbbb2222"><img alt="x"></a></span></dt>
<dd><dl><dt><strong ><a href="/home/cview.do?cid=bbbb2222">중급회계(2)</a></strong><!-- [3Y|2021||1] --></dt>
<dd class="writer"><span class="first-child">나대학교</span><span name="spProfessorName">이교수</span></dd>
<dd class="dd680">리스 회계처리와 리스부채 측정을 깊이 다룬다.</dd></dl></dd></dl>
<dl><dt class="photoStyle"><span class="photo"><a href="/home/cview.do?cid=bbbb2222"><img alt="x"></a></span></dt>
<dd><dl><dt><strong ><a href="/home/cview.do?cid=bbbb2222">중급회계(2)</a></strong><!-- [3Y|2021||1] --></dt></dl></dd></dl>
"""


def fake_embed(texts):
    """「리스부채」가 들어간 글끼리 가깝게."""
    return np.array([[1.0, 0.0] if "리스부채" in t else [0.2, 1.0] for t in texts], dtype=np.float32)


def test_parse_reads_title_school_prof_year_once_per_course():
    items = videorec.parse(PAGE)
    assert [i["title"] for i in items] == ["경영학원론", "중급회계(2)"]
    assert items[1] == {"title": "중급회계(2)", "url": "https://www.kocw.net/home/cview.do?cid=bbbb2222", "year": "2021",
                        "school": "나대학교", "prof": "이교수", "desc": "리스 회계처리와 리스부채 측정을 깊이 다룬다."}


def test_key_term_drops_particles_and_generic_words():
    assert videorec.key_term("리스의 개념과 중요성") == "리스"
    assert videorec.key_term("퀵 정렬의 피벗 선택") == "퀵 정렬"
    assert videorec.key_term("하노이 탑 알고리즘") == "하노이"


def test_recommend_orders_by_closeness_to_student_questions_and_caches(tmp_path):
    p = tmp_path / "t.db"
    calls = []

    def fetcher(term):
        calls.append(term)
        return videorec.parse(PAGE)
    r = videorec.recommend("리스부채 측정", ["리스부채는 어떻게 측정하나요?"], embedder=fake_embed, fetcher=fetcher, db_path=p, now=1000)
    assert calls == ["리스부채"] and [i["title"] for i in r["items"]] == ["중급회계(2)", "경영학원론"]       # 검색 순서가 아니라 질문과 가까운 순
    assert set(r["items"][0]) == {"title", "school", "prof", "year", "url"}
    again = videorec.recommend("리스부채 측정", ["리스부채는 어떻게 측정하나요?"], embedder=fake_embed, fetcher=fetcher, db_path=p, now=2000)
    assert again == r and calls == ["리스부채"]                                                              # 저장한 것을 다시 쓴다
    videorec.recommend("리스부채 측정", ["리스부채는 어떻게 측정하나요?"], embedder=fake_embed, fetcher=fetcher, db_path=p, now=1000 + 8 * 86400)
    assert calls == ["리스부채", "리스부채"]                                                                 # 며칠 지나면 다시 받는다


def test_recommend_returns_empty_when_kocw_fails(tmp_path):
    def broken(term):
        raise OSError("down")
    assert videorec.recommend("리스", ["질문"], embedder=fake_embed, fetcher=broken, db_path=tmp_path / "t.db")["items"] == []
