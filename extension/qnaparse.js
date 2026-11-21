// Q&A 게시판 글을 읽을 때 쓰는 판정(collect.js가 쓴다). 비밀글은 읽는 사람(학생 본인이나 교수자)에게만 보이므로, 그 내용을 다른 학생의 질문창에 올리면 안 된다.
// 비밀글의 실제 표시(고전의현장과스토리 게시판에서 확인): 제목이 「비밀글입니다. [N]」이고 secret 아이콘이 붙으며 남의 비밀글은 링크가 없다. 잠금·비밀 표시처럼 보이는 것이 하나라도 있으면 건너뛰고, 글의 모양을 알아볼 수 없어도 건너뛴다.
(() => {
  const SECRET = /secret|lock|private|비밀/i;
  const clean = (html) => html.replace(/href="[^"]*"/g, "href=…");                   // 글 주소(href)에 든 낱말로 오판하지 않게 뺀다. 이미지 경로(src, 예: icon/lock)는 단서라서 남긴다
  /** 목록의 한 줄(tr)이 비밀글처럼 보이는가. */
  function secretRow(tr) {
    const cell = tr && tr.querySelector(".t-subject");
    return !cell || SECRET.test(clean(cell.innerHTML));
  }
  /** 글 보기 화면이 비밀글처럼 보이거나, 알아볼 수 있는 글 화면이 아닌가(접근이 막혀 다른 화면으로 돌아온 경우 등). */
  function secretArticle(doc) {
    const head = [".article-subject", ".article-info"].map((s) => { const e = doc.querySelector(s); return e ? clean(e.outerHTML) : ""; });
    return !head[0] || SECRET.test(head.join(""));
  }
  const api = { secretRow, secretArticle };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else window.SnowmateQna = api;
})();
