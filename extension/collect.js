// SNOWBOARD 영상 보기 페이지(mod/xncommons/viewer.php, 안에 cmaker iframe #ViewerFrame이 있다): 같은 장의 강의자료 PDF를 학생의 로그인으로 받아 서버에 올린다 (T08, spec 4).
// 영상 제목 "뇌질환 제6장 콘텐츠메이커"의 "제6장"과 강좌 페이지의 "제6장 강의자료 파일"을 짝지어 찾는다 (F43).
// 이미 준비된 영상이면 아무것도 받지 않는다. 실패해도 조용히 넘어간다 (질문 기능은 PDF 없이도 이미 준비된 강의로 동작).
(() => {
  if (window !== window.top) return;
  const send = (msg) => new Promise((resolve) => chrome.runtime.sendMessage(msg, (res) => resolve(chrome.runtime.lastError ? null : res)));
  const chapter = (s) => (String(s).match(/제\s*(\d+)\s*장/) || [])[1];

  function videoId() {
    const f = [...document.querySelectorAll("iframe")].map((x) => x.src).find((s) => /cmaker\.sookmyung\.ac\.kr\/em\//.test(s));
    return f && (f.match(/\/em\/([^/?#]+)/) || [])[1];
  }
  const toBase64 = (blob) => new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",")[1]);
    r.onerror = reject;
    r.readAsDataURL(blob);
  });

  // 같은 강좌의 Q&A 게시판 글쓰기 주소를 찾아 둔다: 질문창의 [Q&A에 질문 남기기]가 이 주소를 연다. 강좌 페이지의 "Q&A 게시판" 링크(view.php?id=N)에서 write.php?id=N을 만든다.
  async function rememberQna(doc) {
    const link = [...doc.querySelectorAll('a[href*="/mod/ubboard/view.php"]')].find((a) => /Q\s*&\s*A/i.test(a.textContent));
    const id = link && (new URL(link.getAttribute("href"), location.href).searchParams.get("id"));
    if (id && /^\d+$/.test(id)) chrome.storage.local.set({ snowmateQnaUrl: `https://snowboard.sookmyung.ac.kr/mod/ubboard/write.php?id=${id}` });
  }

  async function run() {
    let id = null;
    for (let i = 0; i < 20 && !id; i++) { id = videoId(); if (!id) await new Promise((r) => setTimeout(r, 500)); }
    if (!id) return;
    const ch = chapter(document.title);
    const cmid = new URLSearchParams(location.search).get("id");
    if (!cmid) return;
    // 보기 페이지에는 강좌 링크가 없어서, 같은 활동의 안내 페이지(view.php)에서 강좌 주소를 찾는다.
    const info = new DOMParser().parseFromString(await (await fetch(`/mod/xncommons/view.php?id=${encodeURIComponent(cmid)}`, { credentials: "include" })).text(), "text/html");
    const courseLink = info.querySelector('a[href*="/course/view.php?id="]');
    if (!courseLink) return;
    const html = await (await fetch(new URL(courseLink.getAttribute("href"), location.href).href, { credentials: "include" })).text();
    const doc = new DOMParser().parseFromString(html, "text/html");
    rememberQna(doc);
    const status = await send({ type: "material-status", videoId: id });
    if (!status || !status.ok || (status.data && status.data.ready)) return;          // 서버가 꺼져 있거나 이미 준비됨
    if (!ch) return;
    const file = [...doc.querySelectorAll('a[href*="/mod/ubfile/view.php"]')]
      .find((a) => chapter(a.textContent) === ch && /강의\s*자료/.test(a.textContent));
    if (!file) return;
    const res = await fetch(file.href, { credentials: "include" });                  // 파일 활동 주소는 PDF로 바로 이어진다
    const blob = await res.blob();
    if (!res.ok || blob.size === 0 || blob.size > 40 * 1024 * 1024) return;
    const out = await send({ type: "ingest-pdf", videoId: id, title: `제${ch}장 강의자료`, base64: await toBase64(blob) });
    console.debug("[SNOW:MATE] 강의자료 준비", out && out.ok ? "완료" : "실패");
  }
  run().catch(() => {});
})();
