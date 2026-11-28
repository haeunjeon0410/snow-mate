// 영상 위에 뜨는 학습 도구 화면 (R14·R15): 말한 내용 검색, 영상 맨 앞의 지난 강의 돌아보기 제안, 영상이 끝난 뒤의 단원 정리. 확인 문제와 먼저 알면 좋은 개념은 11/25에 뺐다.
// 질문창(panel.html)과 따로 두었다: 질문창은 질문만 하고, 이 화면들은 플레이어의 버튼(손잡이 위의 단추, 영상 끝 화면)에서 열린다.
// 서버 호출과 북마크 저장은 부모(content.js)가 대신하고, 서버가 준 글은 모두 textContent로만 넣는다. 플레이어가 입력칸의 키를 가로채므로 이 화면도 별도 프레임이다.
// 읽기 쉬움이 먼저다: 글자 모양은 제목·본문·보조 셋뿐이고, 장식은 뜻이 있는 것(교수님 강조 별)만 둔다.
(() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const pad = (n) => String(n).padStart(2, "0");
  const fmt = (sec) => { const s = Math.max(0, Math.round(sec)), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`; };
  const PARENT = (location.ancestorOrigins && location.ancestorOrigins[0]) || "*";          // 부모(영상 플레이어) 주소에만 보낸다: 다른 주소의 프레임이 질문을 엿듣지 못하게. 개발용 단독 화면은 부모가 자기 자신이다
  const toParent = (msg) => window.parent.postMessage({ sm: 1, ...msg }, PARENT);
  const pending = new Map();
  let seq = 0, videoId = null, mode = null, lastSec = 0, token = 0;
  const card = $("card");

  const call = (path) => new Promise((resolve, reject) => {
    const id = ++seq;
    pending.set(id, (event, data) => {
      pending.delete(id);
      if (event === "done" && data && data.ok) resolve(data.data); else reject(Object.assign(new Error("api"), { status: data && data.status }));
    });
    toParent({ type: "api", id, path, method: "GET" });
    setTimeout(() => { if (pending.has(id)) { pending.delete(id); reject(Object.assign(new Error("timeout"), { status: 0 })); } }, 60000);
  });
  const close = () => toParent({ type: "close-tools" });

  // ---- 북마크: 단원 정리에서 아이콘을 눌러 저장하면 「내 학습 기록」의 북마크에 모인다 ----
  const marks = (op, payload) => new Promise((resolve) => {
    const id = ++seq;
    pending.set(id, (event, data) => { pending.delete(id); resolve(event === "done" ? data : null); });
    toParent({ type: "marks", id, op, videoId, ...payload });
    setTimeout(() => { if (pending.has(id)) { pending.delete(id); resolve(null); } }, 5000);
  });
  const { groupPoints, summaryDetail } = window.SnowmateDetail;
  const markKey = (src, t, text) => (src === "s" ? "s" : `${src}|${Math.round(t)}|${text}`);                    // 요약은 영상당 하나만 북마크한다
  let savedMarks = null;
  const loadSaved = () => marks("list", {}).then((r) => { savedMarks = new Map(); ((r && r.items) || []).filter((m) => m.kind === "b" && m.src).forEach((m) => savedMarks.set(markKey(m.src, m.t, m.text), m.id)); return savedMarks; });
  const bookmarkBtn = (src, t, text, answer, detail) => {                                                  // detail: 학습 기록에서 펼쳐 볼 내용(단원 정리 전체)을 돌려주는 함수
    const b = el("button", "bm"); b.type = "button"; b.title = "북마크"; b.setAttribute("aria-label", "북마크"); b.appendChild(SMI("bookmark", 14));
    const key = markKey(src, t, text), sync = () => { const on = !!savedMarks && savedMarks.has(key); b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); b.title = on ? "북마크 해제" : "북마크"; };
    (savedMarks ? Promise.resolve(savedMarks) : loadSaved()).then(sync);
    b.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (!savedMarks) await loadSaved();
      if (savedMarks.has(key)) { await marks("remove", { id: savedMarks.get(key) }); savedMarks.delete(key); }
      else { const r = await marks("add", { kind: "b", t, text: src === "s" && summaryData && summaryData.headline ? String(summaryData.headline).replace(/\*\*/g, "").slice(0, 200) : text, answer, src, detail: detail ? detail() : null }); if (r && r.id) savedMarks.set(key, r.id); }
      sync();
      if (b.classList.contains("on")) { b.classList.remove("pop"); void b.offsetWidth; b.classList.add("pop"); }          // 켤 때만 톡
    });
    return b;
  };

  const seek = (sec, andClose) => { toParent({ type: "seek", sec }); if (andClose) close(); };

  // 시각은 배경 없는 작은 글씨 링크다 (누르면 그 장면으로)
  const time = (sec, label, andClose) => {
    const c = el("button", "time", label == null ? fmt(sec) : label);
    c.type = "button"; c.title = "그 장면으로 이동";
    c.addEventListener("click", (e) => { e.stopPropagation(); seek(sec, andClose); });
    return c;
  };
  // 서버가 핵심 용어를 **용어**로 감싸 보낸다: 굵게만 보인다 (짝이 안 맞는 표시는 지운다)
  const rich = (text) => {
    const out = el("span"), parts = String(text).replace(/\\(?=\d)/g, "₩").split(/\*\*(.+?)\*\*/);          // 원화 기호가 역슬래시로 온 금액(「\10,000」)은 ₩로
    parts.forEach((t, i) => { const clean = t.replace(/\*\*/g, ""); if (!clean) return; if (i % 2) out.appendChild(el("strong", null, clean)); else out.append(clean); });
    return out;
  };
  // 기다리는 동안 (피드백 5차: AI를 부르는 곳이 많아 기다림이 지루하다): 마스코트가 흔들리며 지금 하는 일을 한 줄씩 바꿔 보이고, 줄이 바뀔 때 한 번 위를 올려다본다(생각하는 얼굴).
  // 저장해 둔 답은 바로 오므로 잠깐(0.35초) 뒤에야 나타난다: 순간 번쩍이지 않게.
  const loading = (text, lines) => {
    const b = el("div", "wait"), face = el("img", "wait-mascot"), t = el("span", "wait-text", text);
    face.src = "img/mascot.png"; face.alt = ""; face.width = 56; face.height = 49;
    b.append(face, t);
    if (lines && lines.length > 1) {
      let n = 0;
      const timer = setInterval(() => {
        if (!b.isConnected) { clearInterval(timer); return; }
        n += 1; t.textContent = lines[n % lines.length];
        t.classList.remove("swap"); void t.offsetWidth; t.classList.add("swap");
        face.src = "img/mascot-look.png"; setTimeout(() => { face.src = "img/mascot.png"; }, 900);
      }, 2400);
    }
    return b;
  };
  // 단원 정리를 만드는 동안 아래에 빈 카드: 챕터 이름을 알면 그 이름으로 (무엇이 나올지 먼저 보인다)
  const skeleton = (chapters) => {
    const box = el("div", "notes skel"), list = (chapters || []).slice(0, 6);
    (list.length ? list : [null, null, null, null]).forEach((c, i) => {
      const sec = el("section", "note");
      sec.appendChild(c ? el("h3", "note-h", c.title) : el("i", "sk-bar head"));
      [92, 78, 64].forEach((w, k) => { const bar = el("i", "sk-bar"); bar.style.width = `${w - ((i + k) % 3) * 6}%`; sec.appendChild(bar); });
      box.appendChild(sec);
    });
    return box;
  };
  const failure = (status, retry) => {
    const b = el("div", "wait fail"), face = el("img", "wait-mascot");
    face.src = "img/mascot-sad.png"; face.alt = ""; face.width = 48; face.height = 43;
    b.append(face, el("span", null, status === 404 ? "준비되지 않은 영상이에요" : status === 429 ? "잠시 뒤 다시 시도해 주세요" : "불러오지 못했어요"));
    if (status !== 404) { const r = el("button", "btn", "다시 시도"); r.type = "button"; r.addEventListener("click", retry); b.appendChild(r); }
    return b;
  };
  const flashNote = (host, text) => {                                                            // 그 자리에 3초 동안 짧은 알림
    const n = el("span", "head-note", text); host.prepend(n); setTimeout(() => n.remove(), 3000);
  };
  const closeBtn = () => { const x = el("button", "x"); x.type = "button"; x.title = "닫기"; x.setAttribute("aria-label", "닫기"); x.appendChild(SMI("x", 18)); x.addEventListener("click", close); return x; };
  const mascotImg = () => { const m = el("img", "mascot"); m.src = "img/mascot.png"; m.alt = ""; m.width = 24; m.height = 22; return m; };
  const head = (title, extra) => { const h = el("div", "head"); h.append(mascotImg(), el("h2", "head-title", title), ...(extra ? [extra] : []), closeBtn()); return h; };
  const setCard = (cls, ...kids) => {
    card.className = cls; card.replaceChildren(...kids); card.scrollTop = 0;
    const layout = cls === "end" ? "corner" : (mode === "search" ? "side" : "full");
    document.documentElement.classList.toggle("full", layout === "full");
    toParent({ type: "tools-layout", layout });
  };


  // 창을 옮기고 크기를 바꿀 수 있는 화면(단원 정리)에서는 머리글을 끌어 옮긴다. 창 크기는 내용에 따라 바뀌지 않고 늘 같다.
  let lastHeadDown = { t: 0, x: 0, y: 0 };
  card.addEventListener("pointerdown", (e) => {                                  // 머리글을 누르면 부모가 화면 전체에 투명한 막을 깔고 거기서 움직임을 읽는다 (창이 움직여도 좌표 기준이 흔들리지 않는다)
    const head = e.target.closest && e.target.closest(".head");
    if (!head || e.target.closest("button") || !document.documentElement.classList.contains("full") || e.button > 0) return;
    e.preventDefault();
    const now = Date.now(), twice = now - lastHeadDown.t < 400 && Math.hypot(e.clientX - lastHeadDown.x, e.clientY - lastHeadDown.y) < 8;
    lastHeadDown = twice ? { t: 0, x: 0, y: 0 } : { t: now, x: e.clientX, y: e.clientY };
    if (twice) { toParent({ type: "tools-reset" }); return; }                      // 머리글을 빠르게 두 번 누르면 기본 자리와 크기로 (막이 클릭을 삼키므로 누른 시각으로 직접 센다)
    toParent({ type: "tools-drag", x: e.clientX, y: e.clientY });
  });
  const dragEnd = () => toParent({ type: "tools-drag-end" });                    // 막이 만들어지기 전에 버튼이 올라온 빠른 클릭도 막이 남지 않게 끝을 한 번 더 알린다
  window.addEventListener("pointerup", dragEnd); window.addEventListener("pointercancel", dragEnd);

  // ---- 말한 내용 검색 + 챕터 ----
  function openSearch() {
    const mine = ++token;
    const top = el("div", "head"), box = el("label", "searchbox"), qin = el("input", "searchin");
    qin.type = "search"; qin.placeholder = "주제 검색"; qin.maxLength = 100; qin.setAttribute("aria-label", "주제 검색");
    box.append(SMI("search", 16), qin);
    top.append(mascotImg(), box, closeBtn());
    const results = el("div", "results"), home = el("div", "chapters-wrap");
    setCard("sheet", top, el("div", "sheet-body", ""));
    const body = card.querySelector(".sheet-body"); body.append(results, home);
    let chapters = [], timer = 0, seqS = 0;
    const markCurrent = () => {
      let cur = -1; chapters.forEach((c, i) => { if (c.t <= lastSec + 1) cur = i; });
      home.querySelectorAll(".chapter").forEach((b) => { if (+b.dataset.i === cur) b.setAttribute("aria-current", "true"); else b.removeAttribute("aria-current"); });
    };
    const renderChapters = () => {
      home.replaceChildren();
      if (!chapters.length) return;
      home.appendChild(el("h3", "sub", "챕터"));
      const list = el("ol", "chapters");
      chapters.forEach((c, i) => {
        const li = el("li"), b = el("button", "chapter"); b.type = "button"; b.dataset.i = String(i);
        b.append(el("span", "ch-time", fmt(c.t)), el("span", "ch-title", c.title));
        b.addEventListener("click", () => seek(c.t, true));
        li.appendChild(b); list.appendChild(li);
      });
      home.appendChild(list); markCurrent();
    };
    onTime = () => markCurrent();
    home.replaceChildren(loading("챕터를 나누는 중"));
    (chaptersData && chaptersData.length ? Promise.resolve({ chapters: chaptersData }) : call(`/lecture/${videoId}/chapters`)).then((d) => { chapters = d.chapters || []; if (chapters.length) chaptersData = chapters; if (mine === token) renderChapters(); })          // 한 번 받은 챕터는 이 영상 동안 다시 받지 않는다
      .catch((e) => { if (mine === token) home.replaceChildren(e.status === 404 ? el("p", "note", "챕터가 없어요") : failure(e.status, openSearch)); });
    const run = () => {
      const q = qin.value.trim(), s = ++seqS;
      if (q.length < 2) { results.replaceChildren(); home.hidden = false; return; }
      home.hidden = true;
      results.replaceChildren(loading("찾는 중"));
      call(`/lecture/${videoId}/search?q=${encodeURIComponent(q)}`).then((d) => {
        if (s !== seqS) return;
        if (!d.items.length) { results.replaceChildren(el("p", "note", "검색 결과가 없어요")); return; }
        // 교수님이 한 말을 그대로 늘어놓지 않는다: 그 말이 나온 챕터(어디서 다루는지)만 보인다. 챕터가 없으면 한 줄로 줄인 말과 시각.
        const where = (t) => { let k = -1; chapters.forEach((c, i) => { if (c.t <= t + 1) k = i; }); return k; };
        const seen = new Map();
        d.items.forEach((it) => { const k = chapters.length ? where(it.t) : -it.t - 2; if (!seen.has(k)) seen.set(k, { t: it.t, k, text: it.text, n: 0 }); seen.get(k).n++; });
        results.replaceChildren(...[...seen.values()].slice(0, 5).map((h) => {
          const row = el("button", "row-item"); row.type = "button";
          const label = h.k >= 0 ? chapters[h.k].title : (h.text.length > 36 ? h.text.slice(0, 36) + "…" : h.text);
          row.append(el("span", "ch-time", fmt(h.k >= 0 ? chapters[h.k].t : h.t)), el("span", "row-text", label));
          row.addEventListener("click", () => seek(h.k >= 0 ? chapters[h.k].t : h.t, true));
          return row;
        }));
      }).catch((e) => { if (s === seqS) results.replaceChildren(failure(e.status, run)); });
    };
    qin.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 350); });
    qin.addEventListener("keydown", (e) => { if (e.key === "Enter") { clearTimeout(timer); run(); } });
    setTimeout(() => qin.focus(), 50);
  }

  // ---- 영상이 끝난 뒤: 단원 정리 ----
  let summaryData = null, chaptersData = null;

  function openEnd(view) {
    if (view === "summary") return showSummary();
    const row = el("div", "end-choices");
    const mk = (text, fn) => { const b = el("button", "end-btn", text); b.type = "button"; b.addEventListener("click", fn); return b; };
    row.append(mk("단원 정리", showSummary));
    const bubble = el("div", "end-bubble"), x = closeBtn(); x.classList.add("end-x");
    bubble.append(x, el("div", "end-say", "수고했어요!"), el("div", "end-sub", "정리해 볼까요?"), row);
    const mascot = el("img", "end-mascot"); mascot.src = "img/mascot-done.png"; mascot.alt = ""; mascot.width = 76; mascot.height = 76;
    setCard("end", bubble, mascot);                                                              // 마스코트가 말을 거는 모양: 화면 한가운데 팝업이 아니라 오른쪽 아래에 가볍게
    warm();                                                                                     // 고르는 동안 미리 만들어 둔다 (처음 만들 때 10초 넘게 걸려서)
  }
  // ---- 영상 맨 앞: 지난 강의 복습 제안 (ADR-0042). 끝의 단원 정리 제안과 같은 모양(마스코트 + 말풍선 + 단추) ----
  // 지난 강의에 보충 자료가 있으면 그 소식, 없으면 「안녕하세요!」(피드백 4차). 누르면 질문창 위 「복습」 시트(머리의 복습 아이콘과 같은 시트. 위: 그 강의의 보충 자료, 아래: 많이 나온 질문). 보충 자료는 만든 강의에 속한다(11/26)
  function openStart(view) {                                                          // view "sup": 지난 강의에 보충 자료가 올라와 있다 (피드백 4차: 인사보다 그 소식을 먼저)
    const row = el("div", "end-choices");
    const b = el("button", "end-btn", "복습하기"); b.type = "button";
    b.addEventListener("click", () => toParent({ type: "recap-open" }));                     // 질문창을 열고 그 위 시트로 보인다 (부모가 자료를 갖고 있다)
    row.append(b);
    const bubble = el("div", "end-bubble"), x = closeBtn(); x.classList.add("end-x");
    bubble.append(x, el("div", "end-say", view === "sup" ? "지난 강의 보충 자료가 올라왔어요!" : "안녕하세요!"), el("div", "end-sub", view === "sup" ? "복습해 볼까요?" : "지난 강의 복습할까요?"), row);
    const mascot = el("img", "end-mascot"); mascot.src = "img/mascot-wink.png"; mascot.alt = ""; mascot.width = 76; mascot.height = 76;
    setCard("end", bubble, mascot);
  }
  const warm = () => {
    if (!summaryData && !warm.s) warm.s = call(`/lecture/${videoId}/summary`).then((d) => { summaryData = d; return d; }).catch((e) => { warm.s = null; warm.err = e; return null; });          // 실패 이유(404·429)를 남긴다: 「준비되지 않은 영상」을 「불러오지 못했다」로 보이던 것
    if (!chaptersData && !warm.c) warm.c = call(`/lecture/${videoId}/chapters`).then((d) => { chaptersData = d.chapters || []; return chaptersData; }).catch(() => { chaptersData = []; return []; });
  };

  function paper(title, body, foot, extra) {
    setCard("paper", head(title, extra), body, ...(foot ? [foot] : []));
  }

  // 단원 정리의 핵심: 한 챕터의 줄을 개념(lv 0)마다 묶고 정의 한 줄(**용어**가 든 줄, 없으면 첫 설명)과 교수님이 강조한 줄 하나만 남긴다. 예시는 뺀다
  function coreOf(items) {
    const groups = [];
    items.forEach((x) => { if (x.lv === 0) groups.push({ head: x, lines: [] }); else { if (!groups.length) groups.push({ head: null, lines: [] }); groups[groups.length - 1].lines.push(x); } });
    return groups.map(({ head, lines }) => {
      const body = lines.filter((x) => !x.ex);
      const first = body.find((x) => String(x.text).includes("**")) || body[0] || lines[0] || null;          // 설명 없이 예시뿐이면 그 예시라도
      const extra = body.find((x) => x.star && x !== first) || null;
      return { head, keep: [first, extra].filter(Boolean) };
    }).filter((g) => g.head || g.keep.length);
  }

  // 단원 정리 = 필기노트 (피드백 7차): 챕터가 한 줄로 이어지고, 챕터 안에서는 개념 소제목(lv 0) 아래에 설명(lv 1)을 들여 쓴다. 예시는 「예)」, 교수님이 강조한 줄은 별표. 접지 않는다
  function showSummary() {
    const mine = ++token;
    const body = el("div", "paper-body");
    const skel = skeleton(chaptersData);
    body.append(loading("강의 대본을 읽는 중", ["강의 대본을 읽는 중", "챕터별로 나누는 중", "핵심을 추리는 중", "용어를 고르는 중"]), skel);
    if (!chaptersData && warm.c) warm.c.then((c) => { if (skel.isConnected && c && c.length) skel.replaceWith(skeleton(c)); });
    const sumBm = bookmarkBtn("s", 0, "단원 정리", "", () => summaryDetail(summaryData, chaptersData)); sumBm.title = "단원 정리 북마크";
    const sumPdf = el("button", "bm"); sumPdf.type = "button"; sumPdf.title = "PDF 받기"; sumPdf.setAttribute("aria-label", "PDF 받기"); sumPdf.appendChild(SMI("download", 14));          // 보충 자료처럼 PDF로 (피드백 7차)
    sumPdf.addEventListener("click", () => {
      sumPdf.disabled = true;
      const id = ++seq, done = (r) => { pending.delete(id); sumPdf.disabled = false; if (!r || !r.ok) flashNote(sumActs, r && r.status === 429 ? "잠시 뒤 다시 받아 주세요" : "PDF를 만들지 못했어요"); };
      pending.set(id, (event, data) => done(event === "done" ? data : null));          // 부모가 대신 연다 (개발용 화면에는 chrome.runtime이 없다)
      toParent({ type: "summary-pdf", id });
      setTimeout(() => { if (pending.has(id)) done(null); }, 30000);
    });
    const sumActs = el("span", "head-acts"); sumActs.append(sumBm, sumPdf);          // 크게 보기와 같은 순서: 북마크, PDF
    paper("단원 정리", body, null, sumActs);
    warm();
    const go = (d, chapters) => {
      if (mine !== token) return;
      const frag = [], notes = el("div", "notes"), core = el("div", "notes core");
      if (d.headline) frag.push(el("p", "gist", String(d.headline).replace(/\*\*/g, "")));
      // 핵심 (11/28 하은 님: 필기 전체는 글이 너무 많아 「정리」 같지 않았다): 개념마다 이름 · 정의 한 줄(+ 교수님이 강조한 줄 하나). 예시는 뺀다. PDF(summary_pdf.core)와 같은 규칙
      groupPoints(d, chapters).forEach((g) => {
        const rows = coreOf(g.items);
        if (!rows.length) return;
        const sec = el("section", "note");
        if (g.c) { const h = el("h3", "note-h"); h.append(el("span", null, g.c.title), time(g.c.t, null, true)); sec.appendChild(h); }
        rows.forEach(({ head, keep }) => {
          const row = el("div", "core-row");
          if ((head && head.star) || keep.some((x) => x.star)) row.classList.add("star");
          if (head) row.appendChild(el("b", "core-k", String(head.text).replace(/\*\*/g, "")));
          if (keep[0]) { const v = el("span", "core-v"); v.appendChild(rich(keep[0].text)); row.appendChild(v); }
          sec.appendChild(row);
          keep.slice(1).forEach((x) => { const sub = el("div", "core-sub"); sub.appendChild(rich(x.text)); sec.appendChild(sub); });
        });
        core.appendChild(sec);
      });
      groupPoints(d, chapters).forEach((g) => {
        const sec = el("section", "note");
        if (g.c) { const h = el("h3", "note-h"); h.append(el("span", null, g.c.title), time(g.c.t, null, true)); sec.appendChild(h); }
        const ul = el("ul", "bullets");
        g.items.forEach((p) => {
          const li = ul.appendChild(el("li", p.lv === 0 ? "nh" : p.ex ? "ns ex" : "ns"));
          li.appendChild(p.lv === 0 ? document.createTextNode(String(p.text).replace(/\*\*/g, "")) : rich(p.text));
          if (p.star) li.classList.add("star");
        });
        sec.appendChild(ul);
        notes.appendChild(sec);
      });
      // 「핵심 / 필기 전체」: 고른 것을 기억한다. 필기 전체는 예전 필기노트 그대로
      const VIEW_KEY = "snowmate-sum-view";
      let view = "core"; try { view = localStorage.getItem(VIEW_KEY) === "full" ? "full" : "core"; } catch (e) { /* 기본은 핵심 */ }
      const seg = el("div", "sum-seg"), bCore = el("button", null, "핵심"), bFull = el("button", null, "필기 전체");
      [bCore, bFull].forEach((x) => { x.type = "button"; });
      const apply = () => { core.hidden = view !== "core"; notes.hidden = view === "core"; bCore.classList.toggle("on", view === "core"); bFull.classList.toggle("on", view === "full"); bCore.setAttribute("aria-pressed", String(view === "core")); bFull.setAttribute("aria-pressed", String(view === "full")); };
      bCore.addEventListener("click", () => { view = "core"; try { localStorage.setItem(VIEW_KEY, view); } catch (e) { /* 무시 */ } apply(); });
      bFull.addEventListener("click", () => { view = "full"; try { localStorage.setItem(VIEW_KEY, view); } catch (e) { /* 무시 */ } apply(); });
      seg.append(bCore, bFull);
      apply();
      frag.push(seg, core, notes);
      if ((d.terms || []).length) {
        const sec = el("section", "terms"), grid = el("div", "term-grid");
        sec.appendChild(el("h3", "note-h")).appendChild(el("span", null, "용어"));
        d.terms.forEach((t) => { const c = el("div", "term"), top = el("div", "term-top"); top.append(el("strong", null, t.ko)); if (t.en) top.append(el("span", "term-en", t.en)); c.append(top, el("p", null, t.def)); grid.appendChild(c); });
        sec.appendChild(grid); frag.push(sec);
      }
      body.replaceChildren(...frag);
    };
    Promise.all([summaryData ? Promise.resolve(summaryData) : (warm.s || call(`/lecture/${videoId}/summary`)), chaptersData ? Promise.resolve(chaptersData) : (warm.c || Promise.resolve([]))])
      .then(([d, c]) => d ? go(d, c) : Promise.reject(warm.err || Object.assign(new Error("x"), { status: 0 })))
      .catch((e) => { warm.s = null; if (mine === token) body.replaceChildren(failure(e.status, showSummary)); });
  }

  // ---- 부모와의 연결 ----
  let onTime = () => {};
  const reset = () => { token++; onTime = () => {}; };
  window.addEventListener("message", (e) => {
    if (e.source !== window.parent || (PARENT !== "*" && e.origin !== PARENT) || !e.data || e.data.sm !== 1) return;
    const d = e.data;
    if (d.type === "open") {
      if (videoId !== d.videoId) { savedMarks = null; summaryData = null; chaptersData = null; warm.s = null; warm.c = null; }
      videoId = d.videoId; lastSec = d.sec || 0; mode = d.mode;
      reset();
      document.documentElement.classList.toggle("side", mode === "search");
      if (mode === "search") openSearch();
      else if (mode === "end") openEnd(d.view);
      else if (mode === "start") openStart(d.view);
    } else if (d.type === "time") { lastSec = d.sec; onTime(); }
    else if (d.type === "reset") { reset(); card.replaceChildren(); }
    else if (d.type === "ask-event" && pending.has(d.id)) pending.get(d.id)(d.event, d.data);
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); close(); } });
  $("scrim").addEventListener("click", (e) => { if (e.target === $("scrim") && mode !== "end" && mode !== "start") close(); });
})();
