// SNOWBOARD 영상 보기 페이지(mod/xncommons/viewer.php, 안에 cmaker iframe #ViewerFrame이 있다): 같은 장의 강의자료 PDF를 학생의 로그인으로 받아 서버에 올린다 (T08, spec 4).
// 같은 강좌 페이지에서 영상과 같은 주차에 있는 PDF를 찾고, 여러 개거나 다른 주에 있으면 이름이 닮은 것(장 번호, 단원 이름)을 고른다 (extension/pairing.js).
// 이미 준비된 영상이면 아무것도 받지 않는다. 실패해도 조용히 넘어간다 (질문 기능은 PDF 없이도 이미 준비된 강의로 동작).
(() => {
  if (window !== window.top) return;
  const send = (msg) => new Promise((resolve) => chrome.runtime.sendMessage(msg, (res) => resolve(chrome.runtime.lastError ? null : res)));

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
  async function rememberQna(doc, courseId, videoId) {
    const link = [...doc.querySelectorAll('a[href*="/mod/ubboard/view.php"]')].find((a) => /Q\s*&\s*A/i.test(a.textContent));
    const id = link && (new URL(link.getAttribute("href"), location.href).searchParams.get("id"));
    const url = id && /^\d+$/.test(id) ? `https://snowboard.sookmyung.ac.kr/mod/ubboard/write.php?id=${id}` : null;
    const st = await chrome.storage.local.get(["snowmateQnaUrls", "snowmateVideoCourse"]);        // 강좌마다 따로 기억한다: 여러 과목을 듣는 학생이 다른 과목 게시판에 쓰지 않게
    const urls = { ...(st.snowmateQnaUrls || {}) }, vids = { ...(st.snowmateVideoCourse || {}) };
    if (/^\d+$/.test(courseId || "")) { if (url) urls[courseId] = url; if (videoId) vids[videoId] = courseId; }      // Q&A 게시판이 없는 강좌도 영상의 강좌는 기억한다 (다른 과목의 주소로 넘어가지 않게)
    const keep = (o) => Object.fromEntries(Object.entries(o).slice(-200));                      // 오래된 것은 버린다
    chrome.storage.local.set({ ...(url ? { snowmateQnaUrl: url } : {}), snowmateQnaUrls: keep(urls), snowmateVideoCourse: keep(vids) });
  }

  // Q&A 게시판에서 교수님이 단 답을 읽어 서버에 알린다 (R19). 학생의 로그인으로 학생이 볼 수 있는 글만 읽는다.
  // 게시판은 질문 글 아래에 「[RE] 제목」으로 교수님의 답 글이 따로 달린다(답 글 본문 끝에는 원래 질문이 인용되어 붙는다). 교수님은 강의 화면 머리글의 교수자 이름(.course-professors)과 작성자가 같은 사람이다.
  // 첨부 파일이 있는 글은 개인 문의일 가능성이 커서 보내지 않는다. 서버가 이름·개인정보를 가리고 개인 문의를 한 번 더 거른다. 강좌마다 12시간에 한 번.
  async function collectQna(doc, courseId, videoId) {
    const READ = "snowmate-qna-read", SENT = "snowmate-qna-sent2", DAY = 12 * 3600 * 1000;
    let read = {}, sent = {};
    try { read = JSON.parse(localStorage.getItem(READ) || "{}"); sent = JSON.parse(localStorage.getItem(SENT) || "{}"); } catch (e) { /* 기억이 깨졌으면 새로 시작 */ }
    if (Date.now() - (read[courseId] || 0) < DAY) return;
    const link = [...doc.querySelectorAll('a[href*="/mod/ubboard/view.php"]')].find((a) => /Q\s*&\s*A/i.test(a.textContent));
    const profs = [...doc.querySelectorAll(".course-professors a.prof")].map((a) => a.textContent.trim()).filter(Boolean);
    if (!link || !profs.length) return;
    const parse = (html) => new DOMParser().parseFromString(html, "text/html");
    const Q = window.SnowmateQna;                                                  // 비밀글 판정 (qnaparse.js)
    const MAX_ITEMS = 30;
    const trs = await Q.readListRows(new URL(link.getAttribute("href"), location.href).href, async (u) => parse(await (await fetch(u, { credentials: "include" })).text()));
    const rows = trs.filter((r) => r.querySelector(".t-subject a")).map((r) => {
      const a = r.querySelector(".t-subject a");
      return { secret: Q.secretRow(r), day: ((r.querySelector(".t-date") || {}).textContent || "").trim(), subject: a.textContent.trim(), writer: ((r.querySelector(".t-writer") || {}).textContent || "").trim(), href: new URL(a.getAttribute("href"), location.href).href, key: new URL(a.getAttribute("href"), location.href).searchParams.get("bwid") };
    });
    const norm = (t) => t.replace(/\s+/g, " ").trim();
    const PERSONAL = /출결|출석|결석|공결|병결|성적|점수|학점|이의\s*신청|학번|휴학|환불|장학|등록금|제\s*경우/;          // server/professor.py PERSONAL과 같다
    const body = async (href) => { const d = parse(await (await fetch(href, { credentials: "include" })).text()); const c = d.querySelector(".article-content"); return { text: c ? norm(c.textContent) : "", files: d.querySelectorAll(".article-files a").length, secret: Q.secretArticle(d) }; };
    const items = [], keys = [];
    for (const re of rows.filter((r) => /^\[RE\]\s*/.test(r.subject) && profs.includes(r.writer))) {
      if (items.length >= MAX_ITEMS) break;
      if (!re.key || sent[re.key]) continue;
      const subject = re.subject.replace(/^\[RE\]\s*/, "");
      if (re.secret || PERSONAL.test(subject)) continue;                         // 비밀글과 개인 사안(출결·성적…)은 읽지도 않는다 (서버도 거르지만 보내기 전에)
      const cands = rows.filter((r) => r.subject === subject && !profs.includes(r.writer) && !r.secret).slice(0, 3);
      if (!cands.length) continue;
      const ab = await body(re.href);
      if (ab.secret || !ab.text || PERSONAL.test(ab.text)) continue;
      let qb = null, cut = -1;
      for (const c of cands) {                                                  // 같은 제목의 질문이 여럿이면 답 글이 인용한 질문과 짝짓는다 (「질문 있습니다」처럼 흔한 제목)
        const b = await body(c.href);
        const at = b.text ? ab.text.indexOf(b.text.slice(0, 12)) : -1;
        if (at > 0 || cands.length === 1) { qb = b; cut = at; break; }
      }
      if (!qb || qb.secret || qb.files || !qb.text || PERSONAL.test(qb.text)) continue;
      const answer = norm((cut > 0 ? ab.text.slice(0, cut) : ab.text).replace(/\s*SP\s*$/, ""));
      if (answer) { items.push({ question: qb.text.slice(0, 1000), answer: answer.slice(0, 3000), day: /^\d{4}-\d{2}-\d{2}$/.test(re.day) ? re.day : null, url: re.href }); keys.push(re.key); }
    }
    let { snowmateInstall: reporter } = await chrome.storage.local.get("snowmateInstall");      // 이 확장 설치를 가리는 무작위 값 (사람을 가리키지 않는다)
    if (!reporter) { reporter = crypto.randomUUID().replace(/-/g, ""); await chrome.storage.local.set({ snowmateInstall: reporter }); }
    for (let i = 0; i < items.length; i += 10) {                                     // 서버는 한 번에 10개까지 받는다
      const res = await send({ type: "qa-ingest", payload: { video_id: videoId, course: courseId, reporter, items: items.slice(i, i + 10) } });
      if (!res || !res.ok) return;                                                   // 서버에 닿지 않으면 다음 방문에 다시 (보낸 묶음은 기억해 둔다)
      keys.slice(i, i + 10).forEach((k) => { sent[k] = Date.now(); });
      try { localStorage.setItem(SENT, JSON.stringify(Object.fromEntries(Object.entries(sent).slice(-300)))); } catch (e) { /* 무시 */ }
    }
    read[courseId] = Date.now();
    try { localStorage.setItem(READ, JSON.stringify(read)); } catch (e) { /* 무시 */ }
  }

  async function run() {
    let id = null;
    for (let i = 0; i < 20 && !id; i++) { id = videoId(); if (!id) await new Promise((r) => setTimeout(r, 500)); }
    if (!id) return;
    const cmid = new URLSearchParams(location.search).get("id");
    if (!cmid) return;
    const DONE_KEY = "snowmate-collected", DAY = 24 * 3600 * 1000;                       // 이 영상을 이미 다 모았으면 하루 동안은 강좌 페이지를 다시 받지 않는다 (방문마다 SNOWBOARD에 요청 두 번과 약 1초의 백그라운드 통신을 덜어 낸다, F80)
    let done = {};
    try { done = JSON.parse(localStorage.getItem(DONE_KEY) || "{}"); } catch (e) { done = {}; }
    if (done[cmid] && Date.now() - done[cmid] < DAY) return;
    let incomplete = false;                                                              // 올리다 막힌 것이 있으면 다음 방문에 이어서 하도록 기록하지 않는다
    const info = new DOMParser().parseFromString(await (await fetch(`/mod/xncommons/view.php?id=${encodeURIComponent(cmid)}`, { credentials: "include" })).text(), "text/html");
    const courseLink = info.querySelector('a[href*="/course/view.php?id="]');
    if (!courseLink) return;
    const html = await (await fetch(new URL(courseLink.getAttribute("href"), location.href).href, { credentials: "include" })).text();
    const doc = new DOMParser().parseFromString(html, "text/html");
    rememberQna(doc, (new URL(courseLink.getAttribute("href"), location.href).searchParams.get("id")) || "", id);
    collectQna(doc, (new URL(courseLink.getAttribute("href"), location.href).searchParams.get("id")) || "", id).catch((e) => console.debug("[SNOW:MATE] Q&A 읽기 중 오류", e && e.message));
    const status = await send({ type: "material-status", videoId: id });
    if (!status || !status.ok) return;                                                  // 서버가 꺼져 있다
    const nameOf = (li) => { const n = li && li.querySelector(".instancename"); return n ? [...n.childNodes].filter((x) => x.nodeType === 3).map((x) => x.nodeValue).join("").trim() : ""; };
    const sectionOf = (li) => li && li.closest("li.section");
    const weekOf = (li) => { const sec = sectionOf(li); const t = sec && sec.querySelector(".sectionname"); return t ? t.textContent.trim() : null; };
    // 몇 주차인지: 주차 이름에 쓰인 숫자("3주차")를 먼저, 없으면 섹션 번호. 질문이 다른 주차 내용인지 가리는 데 쓴다.
    const weekNo = (li) => { const sec = sectionOf(li); const m = (weekOf(li) || "").match(/(\d+)\s*주/) || ((sec && sec.id) || "").match(/section-(\d+)/); return m ? Number(m[1]) : null; };
    const courseId = (new URL(courseLink.getAttribute("href"), location.href).searchParams.get("id")) || "";
    const heading = doc.querySelector(".page-header-headings h1, #page-header h1, h1");
    const courseTitle = ((heading && heading.textContent) || (doc.title || "").split("|")[0].replace(/^(Course|강좌)\s*:\s*/i, "")).trim().slice(0, 80);
    const videoLi = doc.getElementById(`module-${cmid}`);
    if (!videoLi || !/^\d+$/.test(courseId)) return;
    const videoName = nameOf(videoLi);
    const course = { id: courseId, title: courseTitle, week: weekNo(videoLi) };
    if (!status.data || !status.data.course) await send({ type: "material-meta", videoId: id, title: videoName, course });          // 이미 준비된 영상도 강좌·주차를 한 번 알려 준다
    const seen = new Set();
    const pdfs = [...doc.querySelectorAll('li.activity a[href*="/mod/ubfile/view.php"]')].map((a) => ({ a, li: a.closest("li.activity") }))
      .filter(({ a }) => (seen.has(a.getAttribute("href")) ? false : (seen.add(a.getAttribute("href")), true)))
      .map(({ a, li }) => ({ name: nameOf(li) || a.textContent.trim(), week: weekOf(li), weekNo: weekNo(li), href: new URL(a.getAttribute("href"), location.href).href }));
    const MAX_BYTES = 40 * 1024 * 1024, SKIP = { ok: false, status: "skip" };             // SKIP: 받을 수 없거나(403·404) 너무 큰 파일. 다시 해도 같으므로 7일 동안 다시 받지 않는다
    const settled = (out) => !!out && (out.ok || out.status === 400 || out.status === "skip");      // 400: 서버가 읽을 수 없는 형식(hwp, zip 등)이라고 했다. 다시 해도 같다
    const upload = async (file, vid, title, meta) => {
      let ctl = new AbortController(), res;
      try { res = await fetch(file.href, { credentials: "include", signal: ctl.signal }); } catch (e) { return null; }      // 파일 활동 주소는 보통 PDF로 바로 이어진다
      if (res.ok && /text\/html/i.test(res.headers.get("content-type") || "")) {        // 문서 뷰어로 열리게 올린 파일: 안내 페이지가 온다. 뷰어의 다운로드 단추와 같은 주소로 받는다 (12/09, 산업조직론)
        ctl.abort();
        const m = file.href.match(/[?&]id=(\d+)/);
        if (!m) return SKIP;
        ctl = new AbortController();
        try { res = await fetch(`/local/ubdoc/download.php?id=${m[1]}&tp=m&pg=ubfile`, { credentials: "include", signal: ctl.signal }); } catch (e) { return null; }
        if (/text\/html/i.test(res.headers.get("content-type") || "")) { ctl.abort(); return SKIP; }   // 다운로드를 막아 둔 자료: 받지 않는다
      }
      if (!res.ok || Number(res.headers.get("content-length") || 0) > MAX_BYTES) {          // 크기를 알면 본문을 받기 전에 멈춘다 (큰 파일을 방문마다 통째로 받지 않게)
        ctl.abort();
        return !res.ok && res.status >= 500 ? null : SKIP;
      }
      const blob = await res.blob().catch(() => null);
      if (!blob) return null;
      if (blob.size === 0 || blob.size > MAX_BYTES) return SKIP;
      return send({ type: "ingest-pdf", videoId: vid, title, base64: await toBase64(blob), course: meta });
    };
    const file = window.SnowmatePairing.pick(pdfs, { name: videoName, week: weekOf(videoLi) });
    const noSource = (d) => !!d && d.source === false && d.slides > 0;          // 예전에 준비돼 원본이 없는 자료: 같은 파일을 한 번 더 보내면 서버가 원본만 보관한다 (모델 호출 없음, ADR-0044)
    if (file && (!(status.data && status.data.slides > 0) || noSource(status.data))) {          // 교수님 설명만 먼저 준비된 영상(ready)에도 강의자료가 없으면 올린다. 같은 주차에도, 이름이 닮은 것도 없으면 올리지 않는다
      const out = await upload(file, id, videoName || file.name, course);
      if (!settled(out)) incomplete = true;
      console.debug("[SNOW:MATE] 강의자료 준비", out && out.ok ? "완료" : "실패");
    }
    // 같은 강좌의 나머지 PDF도 서버에 한 번씩 올려 둔다: 질문이 다른 주차에서 다루는 내용인지 가리려면 강좌 전체의 자료가 필요하다 (백그라운드로 가까운 주차부터, 이미 있으면 건너뜀).
    // 읽을 글이 없는 PDF(스캔본 등)는 올려도 "준비됨"이 되지 않으므로 매번 다시 시도하지 않게 브라우저에 기억해 둔다 (7일).
    let tried = {};
    try { tried = JSON.parse(localStorage.getItem("snowmate-pdf-tried") || "{}"); } catch (e) { tried = {}; }
    const now = Date.now(), WEEK = 7 * 24 * 3600 * 1000;
    let left = 30;
    const near = (p) => (p.weekNo == null || course.week == null ? 99 : Math.abs(p.weekNo - course.week));
    for (const p of [...pdfs].sort((x, y) => near(x) - near(y))) {            // 지금 보는 주차와 가까운 주차의 자료부터
      if (left <= 0) break;
      if (p === file) continue;
      const m = p.href.match(/[?&]id=(\d+)/);
      if (!m) continue;
      const vid = `pdf-${courseId}-${m[1]}`;
      if (tried[vid] && now - tried[vid] < WEEK) continue;
      const st = await send({ type: "material-status", videoId: vid });
      if (!st || !st.ok || (st.data && st.data.ready && !noSource(st.data))) continue;
      left--;
      const out = await upload(p, vid, p.name, { id: courseId, title: courseTitle, week: p.weekNo });
      if (out && out.status === 429) { incomplete = true; break; }                     // 서버의 한도에 걸렸다: 이번 방문은 여기까지, 기록하지 않고 다음 방문에 이어서 올린다
      if (!settled(out)) { incomplete = true; continue; }                              // 실패는 기록하지 않아 다음 방문에 다시 해 본다
      tried[vid] = now;                                                                // 처리했거나(읽을 글이 없는 PDF 포함) 다시 해도 같은 것(400, SKIP)은 7일 동안 다시 받지 않는다
      try { localStorage.setItem("snowmate-pdf-tried", JSON.stringify(tried)); } catch (e) { /* 무시 */ }
    }
    if (!incomplete) {
      done[cmid] = Date.now();
      const keep = Object.fromEntries(Object.entries(done).slice(-100));
      try { localStorage.setItem(DONE_KEY, JSON.stringify(keep)); } catch (e) { /* 무시 */ }
    }
  }
  // 페이지가 다 뜨고 영상이 자리 잡은 뒤에 시작한다 (같은 주소로 나가는 페이지 자신의 요청과 다투지 않게)
  setTimeout(() => run().catch((e) => console.debug("[SNOW:MATE] 강의자료 준비 중 오류", e && e.message)), 2500);      // 조용히 넘어가되 원인은 콘솔에 남긴다
})();
