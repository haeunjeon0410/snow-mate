"""Q&A 게시판의 비밀글 판정 (extension/qnaparse.js): 비밀글처럼 보이거나 알아볼 수 없는 글은 건너뛰고, 평범한 글(첨부 아이콘, 답 아이콘 포함)은 건너뛰지 않는다. 실제 브라우저(Playwright)의 DOMParser로 확인한다."""
from pathlib import Path

import pytest

sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
JS = (Path(__file__).resolve().parent.parent / "extension" / "qnaparse.js").read_text(encoding="utf-8")

ROW = '<table><tr><td class="t-number">1</td><td class="t-subject">{cell}</td><td class="t-writer">김</td></tr></table>'
ARTICLE = '<div class="article-subject">{subject}</div><div class="article-info">작성자 : 김 작성일 : 2026-11-16 조회수 : 5</div><div class="article-content">본문</div>'
IMG = "https://snowboard.sookmyung.ac.kr/theme/image.php/coursemos/ubboard/1795281600/icon/{name}"


@pytest.fixture(scope="module")
def page():
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.set_content("<body></body>")
        pg.evaluate("(src) => { window.module = undefined; (0, eval)(src); }", JS)
        yield pg
        b.close()


def row(page, cell):
    return page.evaluate("(h) => window.SnowmateQna.secretRow(new DOMParser().parseFromString(h, 'text/html').querySelector('tr'))", ROW.format(cell=cell))


def article(page, html):
    return page.evaluate("(h) => window.SnowmateQna.secretArticle(new DOMParser().parseFromString(h, 'text/html'))", html)


def test_plain_posts_are_not_skipped(page):
    assert row(page, '<a href="/mod/ubboard/article.php?id=1&bwid=5"> 8주차 퀴즈 질문 </a>') is False
    assert row(page, f'<a href="/x"> 출결 질문 </a> <img src="{IMG.format(name="disk")}" alt="file">') is False          # 첨부 아이콘
    assert row(page, f'<a href="/x"> [RE] 답 </a> <img src="{IMG.format(name="reply")}" alt="reply">') is False         # 답 아이콘
    assert article(page, ARTICLE.format(subject="9주차 퀴즈 9번 문제 질문")) is False


def test_the_real_secret_post_markup_is_skipped(page):
    """고전의현장과스토리 Q&A 게시판(11/20)에서 본 실제 모양: 제목이 「비밀글입니다. [N]」이고 secret 아이콘이 붙는다(남의 비밀글은 링크도 없다). 첨부 아이콘(disk)이 함께 붙을 수 있다."""
    assert row(page, f'비밀글입니다. [1] <img src="{IMG.format(name="secret")}" alt="secret">') is True
    assert row(page, f'비밀글입니다. [1] <img src="{IMG.format(name="disk")}" alt="file"> <img src="{IMG.format(name="secret")}" alt="secret">') is True
    assert row(page, f'<a href="/x"> 내가 쓴 질문 </a> <img src="{IMG.format(name="secret")}" alt="secret">') is True        # 내 비밀글은 링크가 있어도 건너뛴다


def test_posts_that_look_secret_are_skipped(page):
    assert row(page, f'<a href="/x"> 질문 </a> <img src="{IMG.format(name="lock")}" alt="">') is True                    # 잠금 아이콘
    assert row(page, '<a href="/x"> 질문 </a> <span class="icon-secret"></span>') is True
    assert row(page, '<a href="/x"> 비밀글입니다. </a>') is True
    assert row(page, '<a href="/x"> 질문 </a> <img src="/i/x.png" alt="비밀글">') is True
    assert article(page, ARTICLE.format(subject='질문 <img src="/icon/lock.png" alt="lock">')) is True
    assert article(page, ARTICLE.format(subject="비밀글 질문")) is True


def test_unrecognizable_pages_are_skipped_and_urls_do_not_cause_false_alarms(page):
    assert article(page, "<div>접근 권한이 없습니다. <table><tr><td class='t-subject'><a href='/x'>목록</a></td></tr></table></div>") is True      # 접근이 막혀 다른 화면이 돌아온 경우
    assert row(page, '<a href="/mod/ubboard/lock_secret_private.php?id=3"> 평범한 질문 </a>') is False                                          # 주소에 든 낱말은 보지 않는다


def test_list_reading_follows_the_real_paging_rules(page):
    """실제 게시판(36개, 15개씩 3쪽)의 규칙을 흉내 낸다: 번호 없음과 page=1이 모두 1쪽, 끝을 넘으면 빈 쪽. 모든 쪽을 한 번씩 읽고 멈춘다."""
    got = page.evaluate("""async () => {
      const pages = {1: 15, 2: 15, 3: 6}, asked = [];
      const fetchDoc = async (u) => {
        const n = Number(new URL(u).searchParams.get('page') || 1); asked.push(n);
        const rows = Array.from({ length: pages[n] || 0 }, (_, i) => `<tr><td class="t-subject"><a href="/x">글 ${n}-${i}</a></td></tr>`).join('');
        return new DOMParser().parseFromString(`<table><tr><th class="t-subject">제목</th></tr>${rows}</table>`, 'text/html');       // 실제 게시판처럼 머리줄이 있다
      };
      const rows = await window.SnowmateQna.readListRows('https://snowboard.sookmyung.ac.kr/mod/ubboard/view.php?id=9', fetchDoc);
      return { n: rows.length, asked };
    }""")
    assert got["n"] == 36 and got["asked"] == [1, 2, 3, 4]                               # 4쪽은 빈 쪽이라 거기서 멈춘다
    one = page.evaluate("""async () => {
      const asked = [], fetchDoc = async (u) => { asked.push(new URL(u).searchParams.get('page')); return new DOMParser().parseFromString('<table><tr><th class="t-subject">제목</th></tr><tr><td class="t-subject"><a href="/x">같은 글</a></td></tr></table>', 'text/html'); };
      const rows = await window.SnowmateQna.readListRows('https://snowboard.sookmyung.ac.kr/mod/ubboard/view.php?id=9', fetchDoc);
      return { n: rows.length, asked };
    }""")
    assert one["n"] == 1 and one["asked"] == [None, "2"]                                 # 앞 쪽과 똑같은 쪽이 오면 멈춘다(끝을 넘으면 마지막 쪽을 되풀이하는 게시판 대비)
