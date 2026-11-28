// SNOWBOARD 강좌 홈(course/view.php): 과목 공지사항과 강의계획서를 학생의 로그인으로 읽어 서버에 알린다 (spec 14, ADR-0046). 강좌 홈 질문이 시험 일정·범위·평가 기준을 답할 때의 근거다.
// - 공지: 강좌의 「공지사항 게시판」(강의 개요의 게시판 활동) 목록과 글을 읽는다. 왼쪽 메뉴의 「공지사항」은 학교 전체 공지라서 읽지 않는다. 비밀글 표시가 있으면 건너뛴다(qnaparse.js).
//   새 공지는 바로 반영한다(하은 님 11/25): 강좌 페이지를 열 때마다(5분에 한 번까지) 목록 한 쪽만 읽어 서버에 없는 글만 열어 보내고, 목록에서 사라진 글은 내리게 한다.
//   글을 고친 것은 목록에 드러나지 않으므로 6시간에 한 번은 모든 글을 다시 보낸다(서버는 내용이 같으면 다시 처리하지 않는다). 서버가 전화·이메일·학번 모양을 가린다.
// - 강의계획서: 다른 서버(oz.sookmyung.ac.kr)의 보고서 뷰어가 캔버스에 그림으로 그린다(글자가 없다). 보이지 않는 프레임으로 열면 그 안의 syllabus.js가 쪽 그림을 찍어 서버로 보내고,
//   서버가 이미지 모델로 읽는다. 강의계획서는 학기 중에 바뀌지 않고 학기마다 강좌(번호)가 새로 생기므로 강좌마다 한 번만 읽는다(하은 님 11/25). 서버에 없으면 하루에 한 번 해 본다.
// 학생 화면에서, 서버가 이 강좌를 알 때만 한다. 실패해도 조용히 넘어간다 (질문창은 이미 있는 자료로 동작한다).
(() => {
  if (window !== window.top || window.__snowmateDocs) return;
  window.__snowmateDocs = true;
  const courseId = new URLSearchParams(location.search).get("id") || "";
  if (!/^\d{1,12}$/.test(courseId)) return;
  const send = (msg) => new Promise((resolve) => { try { chrome.runtime.sendMessage(msg, (res) => resolve(chrome.runtime.lastError ? null : res)); } catch (e) { resolve(null); } });
  const readJson = (key) => { try { return JSON.parse(localStorage.getItem(key) || "{}"); } catch (e) { return {}; } };
  const writeJson = (key, v) => { try { localStorage.setItem(key, JSON.stringify(v)); } catch (e) { /* 기억 못 해도 된다 */ } };
  const parse = (html) => new DOMParser().parseFromString(html, "text/html");
  const boards = () => [...document.querySelectorAll('li.activity a[href*="/mod/ubboard/view.php"]')];

  // 이 강좌의 Q&A 글쓰기 주소를 기억해 둔다 (영상 보기 페이지의 collect.js와 같은 기억): 강좌 홈 질문창의 [Q&A에 질문 남기기]가 이 주소를 연다.
  async function rememberQna() {
    const link = boards().find((a) => /Q\s*&\s*A/i.test(a.textContent));
    const id = link && new URL(link.getAttribute("href"), location.href).searchParams.get("id");
    if (!id || !/^\d+$/.test(id)) return;
    const url = `https://snowboard.sookmyung.ac.kr/mod/ubboard/write.php?id=${id}`;
    const st = await chrome.storage.local.get(["snowmateQnaUrls"]);
    const urls = { ...(st.snowmateQnaUrls || {}), [courseId]: url };
    chrome.storage.local.set({ snowmateQnaUrl: url, snowmateQnaUrls: Object.fromEntries(Object.entries(urls).slice(-200)) });
  }

  // 글 본문을 줄바꿈을 살려 글로 (게시판 글은 <p>·<br>로 줄을 나눈다: 날짜와 장소가 한 줄씩 있는 공지를 한 덩어리로 붙이지 않는다)
  function textOf(node) {
    const c = node.cloneNode(true);
    c.querySelectorAll("script, style").forEach((x) => x.remove());
    c.querySelectorAll("br").forEach((b) => b.replaceWith("\n"));
    c.querySelectorAll("p, div, li, tr, h1, h2, h3, h4").forEach((b) => b.append("\n"));
    return c.textContent.replace(/[ \t ]+/g, " ").replace(/\s*\n\s*/g, "\n").trim();
  }

  async function notices(status) {
    const READ = "snowmate-notice-read", EVERY = 6 * 3600 * 1000, MAX = 20;
    const read = readJson(READ), LOOK = "snowmate-notice-look", LOOK_EVERY = 5 * 60 * 1000;
    const look = readJson(LOOK), now = Date.now();
    const full = now - (read[courseId] || 0) >= EVERY;                                        // 처음이거나 6시간이 지났으면 모든 글을, 아니면 새 글만 (서버에 공지가 없어도 매번 모두 읽지 않는다)
    if (now - (look[courseId] || 0) < LOOK_EVERY) return;                                     // 목록 확인은 5분에 한 번까지 (SNOWBOARD에 요청을 덜 보낸다)
    look[courseId] = now; writeJson(LOOK, look);
    const link = boards().find((a) => /공지/.test(a.textContent));
    if (!link) return;
    const Q = window.SnowmateQna;
    const fetchDoc = async (u) => parse(await (await fetch(u, { credentials: "include" })).text());
    const trs = await Q.readListRows(new URL(link.getAttribute("href"), location.href).href, fetchDoc, full ? 2 : 1);
    const pageFull = trs.length >= 15;                                                        // 첫 쪽만 읽었는데 쪽이 다 찼다: 뒤쪽에 글이 더 있을 수 있다 (비밀글도 센다)
    const rows = trs.map((r) => {
      const a = r.querySelector(".t-subject a");
      if (!a || Q.secretRow(r)) return null;
      const u = new URL(a.getAttribute("href"), location.href), id = u.searchParams.get("id"), key = u.searchParams.get("bwid");
      if (u.pathname !== "/mod/ubboard/article.php" || !/^\d+$/.test(id || "") || !/^\d{1,12}$/.test(key || "")) return null;
      const day = ((r.querySelector(".t-date") || {}).textContent || "").trim();
      return { key, title: a.textContent.replace(/\s+/g, " ").trim().slice(0, 200), day: /^\d{4}-\d{2}-\d{2}$/.test(day) ? day : null, url: `https://snowboard.sookmyung.ac.kr/mod/ubboard/article.php?id=${id}&bwid=${key}` };
    }).filter(Boolean);
    const present = [...new Set(rows.map((r) => r.key))];
    const known = new Set((status.notice_keys || []).map(String));
    const targets = full ? rows : rows.filter((r) => !known.has(r.key));                     // 새 글만 연다
    const gone = full ? [] : [...known].filter((k) => !present.includes(k));
    if (!full && !targets.length && (!gone.length || pageFull)) return;                       // 새 글도 지운 글도 없다 (첫 쪽이 다 찼으면 거기 없는 글은 뒤쪽에 있는 것이지 지운 것이 아니다)
    const items = [];
    for (const r of targets.slice(0, MAX)) {
      const d = await fetchDoc(r.url);
      const c = d.querySelector(".article-content");
      if (!c || Q.secretArticle(d)) continue;
      const text = textOf(c).slice(0, 8000);
      if (text && r.title) items.push({ ...r, text });
    }
    let { snowmateInstall: reporter } = await chrome.storage.local.get("snowmateInstall");      // 이 확장 설치를 가리는 무작위 값 (사람을 가리키지 않는다)
    if (!reporter) { reporter = crypto.randomUUID().replace(/-/g, ""); await chrome.storage.local.set({ snowmateInstall: reporter }); }
    if (targets.length && !items.length) return;                                              // 열어야 할 글을 하나도 못 읽었다(접근이 막혔을 수 있다): 지워진 것으로 알리지 않는다
    for (let i = 0; i < Math.max(items.length, 1); i += 10) {                                   // 서버는 한 번에 20개까지 받는다. 글이 없는 게시판이면 「지금 보이는 글 없음」만 알린다
      const res = await send({ type: "course-notices", payload: { course: courseId, reporter, items: items.slice(i, i + 10), present: full || !pageFull ? present : present.concat([...known]) } });      // 첫 쪽만 읽었고 그 쪽이 다 차지 않았으면 목록 전체다. 다 찼으면 뒤쪽 글을 지우지 않게 이미 있는 글도 「보임」으로 넘긴다
      if (!res || !res.ok) return;                                                             // 서버에 닿지 않으면 다음 방문에 다시
    }
    document.dispatchEvent(new CustomEvent("snowmate-course-docs"));                            // 강의를 준비하지 않은 과목이면 이제야 서버가 이 강좌를 안다: 강좌 홈 마스코트가 다시 본다
    if (full) { read[courseId] = Date.now(); writeJson(READ, read); }
  }

  function syllabus(status) {
    const TRIED = "snowmate-syllabus-tried", DAY = 24 * 3600 * 1000;
    const tried = readJson(TRIED);
    if (status.syllabus || Date.now() - (tried[courseId] || 0) < DAY) return;                     // 서버에 있으면 다시 읽지 않는다. 없으면(실패했으면) 하루에 한 번
    const a = document.querySelector('a[href*="/local/ubion/course/syllabus.php"]');
    if (!a) return;
    const f = document.createElement("iframe");
    f.name = `snowmate-syl-${courseId}`;                                // 프레임 안의 syllabus.js가 이 이름을 보고 어느 강좌의 강의계획서인지 안다 (학생이 직접 연 강의계획서 창은 건드리지 않는다)
    f.src = a.href;
    f.setAttribute("aria-hidden", "true"); f.tabIndex = -1;
    f.style.cssText = "position:fixed;left:0;top:0;width:1400px;height:1900px;border:0;opacity:0;pointer-events:none;z-index:-1";      // 화면 안에 두되 보이지 않게: 화면 밖 프레임은 브라우저가 그리기를 늦춘다
    let finished = false;
    const finish = (ok, status) => {
      if (finished) return;
      finished = true;
      window.removeEventListener("message", onMsg);
      f.remove();
      if (ok !== null) { tried[courseId] = Date.now() + (status === 403 ? 29 * DAY : 0); writeJson(TRIED, tried); }
      if (ok) document.dispatchEvent(new CustomEvent("snowmate-course-docs"));      // 이 PC나 접근 코드가 아니라 서버가 받지 않는다(403): 매일 찍어 보내지 않게 한 달 쉰다
    };
    const onMsg = (e) => { if (e.source === f.contentWindow && e.origin === "https://oz.sookmyung.ac.kr" && e.data && e.data.sm === 1 && e.data.type === "syllabus-done") finish(!!e.data.ok, e.data.status); };
    window.addEventListener("message", onMsg);
    document.body.appendChild(f);
    setTimeout(() => finish(false), 120000);
  }

  async function run() {
    const { role } = await window.SnowmateRole.get();
    if (role !== "student") return;
    const st = await send({ type: "course-status", course: courseId });
    if (!st || !st.ok || !st.data) return;                                                  // 서버가 아직 모르는 강좌도 보낸다: 강의를 준비하지 않은 과목은 공지·강의계획서로 운영 질문에 답한다 (이 PC·접근 코드만 받는다)
    rememberQna().catch(() => {});
    await notices(st.data).catch((e) => console.debug("[SNOW:MATE] 공지 읽기 중 오류", e && e.message));
    syllabus(st.data);
  }
  setTimeout(() => run().catch((e) => console.debug("[SNOW:MATE] 강좌 자료 준비 중 오류", e && e.message)), 1800);      // 페이지 자신의 요청과 다투지 않게 조금 뒤에
})();
