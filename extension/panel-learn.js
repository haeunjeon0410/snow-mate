// 질문창의 탐색·요약·기록 화면 (R13~R16). 질문(chat) 화면은 panel.js가 맡고, 여기서는 위쪽 탭으로 화면을 바꾼다.
// 서버 호출과 기록 저장은 부모(content.js)가 대신하며(P.call, P.marks), 서버가 준 글은 모두 textContent로만 넣는다.
// 흐름: 영상을 보다가 ? 손잡이 → 질문 / 탐색(챕터, 말한 내용 검색, 먼저 알면 좋은 개념) / 영상이 끝나면 요약(교수님이 강조한 부분 → 내용 요약 → 확인퀴즈) / 내가 저장한 답과 북마크.
(() => {
  const P = window.SMPanel, el = P.el, $ = (id) => document.getElementById(id);
  const pad = (n) => String(n).padStart(2, "0");
  const fmt = (sec) => { const s = Math.max(0, Math.round(sec)), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`; };
  const seek = (sec) => P.toParent({ type: "seek", sec });

  const timeChip = (sec, label) => {
    const c = el("button", "chip", label == null ? fmt(sec) : label);
    c.type = "button"; c.title = "그 장면으로 이동"; c.prepend(SMI("play", 10));
    c.addEventListener("click", (e) => { e.stopPropagation(); seek(sec); });
    return c;
  };
  const sectionTitle = (text, count) => { const h = el("h3", "sec", text); if (count != null) h.appendChild(el("span", "sec-count", String(count))); return h; };
  const note = (text) => el("p", "muted", text);
  const loading = (text) => { const b = el("div", "view-loading"); const t = el("div", "typing"); t.append(el("i"), el("i"), el("i")); b.append(t, el("span", null, text)); return b; };
  const failure = (status, retry) => {
    const b = el("div", "view-loading");
    b.appendChild(el("span", null, status === 404 ? "교수님 설명이 아직 반영되지 않았어요" : status === 429 ? "잠시 뒤에 다시 시도해 주세요" : "불러오지 못했어요"));
    if (status !== 404) { const r = el("button", "action", "다시 시도"); r.type = "button"; r.addEventListener("click", retry); b.appendChild(r); }
    return b;
  };

  // ---- 탭 ----
  const views = { chat: [$("body"), $("form")], explore: [$("v-explore")], summary: [$("v-summary")], mine: [$("v-mine")] };
  let curVideo = null, lastSec = 0;
  const loaded = {};                                                          // 탭 → 이미 그린 영상 (같은 영상에서 다시 누르면 그대로)
  function show(tab) {
    P.tab = tab;
    document.querySelectorAll("#tabs .tab").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === tab)));
    Object.entries(views).forEach(([k, list]) => list.forEach((n) => { n.hidden = k !== tab; }));
    if (tab === "explore") loadExplore();
    else if (tab === "summary") loadSummary();
    else if (tab === "mine") loadMine();
    else $("input").focus();
  }
  $("tabs").addEventListener("click", (e) => { const b = e.target.closest(".tab"); if (b) show(b.dataset.tab); });
  $("tabs").addEventListener("keydown", (e) => {                               // 탭은 좌우 방향키로도 옮긴다
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    const tabs = [...document.querySelectorAll("#tabs .tab")], i = tabs.findIndex((b) => b.getAttribute("aria-selected") === "true");
    const next = tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
    next.focus(); show(next.dataset.tab);
  });

  // ---- 북마크 (머리글의 깃발) ----
  const markBtn = $("mark");
  markBtn.appendChild(SMI("flag", 17));
  let marks = [];
  async function refreshMarks() {
    const r = await P.marks("list", {});
    marks = (r && r.items) || [];
    const near = marks.find((m) => m.kind === "b" && Math.abs(m.t - P.askedAt) <= 3);
    markBtn.classList.toggle("on", !!near); markBtn.setAttribute("aria-pressed", String(!!near));
    markBtn.title = near ? "북마크 빼기" : "이 장면 북마크";
    if (P.tab === "mine") renderMine();
  }
  markBtn.addEventListener("click", async () => {
    const near = marks.find((m) => m.kind === "b" && Math.abs(m.t - P.askedAt) <= 3);
    if (near) { await P.marks("remove", { id: near.id }); P.toast("북마크를 뺐어요"); }
    else { await P.marks("add", { kind: "b", t: P.askedAt, text: "" }); P.toast(`${fmt(P.askedAt)} 북마크했어요`); }
    refreshMarks();
  });

  // ---- 탐색: 말한 내용 검색, 먼저 알면 좋은 개념, 챕터 ----
  const ex = $("v-explore");
  let chapters = [], prereq = [], searchTimer = 0, searchSeq = 0;
  const box = el("label", "searchbox"), qin = el("input", "searchin");
  qin.type = "search"; qin.placeholder = "말한 내용으로 검색"; qin.maxLength = 100; qin.setAttribute("aria-label", "말한 내용으로 검색");
  box.append(SMI("search", 16), qin);
  const results = el("div", "results"), home = el("div", "explore-home");
  ex.append(box, results, home);

  function highlight(text, q) {
    const out = el("span"), i = q ? text.toLowerCase().indexOf(q.toLowerCase()) : -1;
    if (i < 0) { out.textContent = text; return out; }
    out.append(text.slice(0, i), el("mark", null, text.slice(i, i + q.length)), text.slice(i + q.length));
    return out;
  }
  function runSearch() {
    const q = qin.value.trim(), mine = ++searchSeq;
    if (q.length < 2) { results.replaceChildren(); home.hidden = false; return; }
    home.hidden = true;
    results.replaceChildren(loading("찾는 중"));
    P.call(`/lecture/${P.videoId}/search?q=${encodeURIComponent(q)}`).then((d) => {
      if (mine !== searchSeq) return;
      if (!d.items.length) { results.replaceChildren(note("찾지 못했어요. 다른 말로 검색해 보세요")); return; }
      results.replaceChildren(...d.items.map((it) => {
        const row = el("button", "row-item"); row.type = "button";
        row.append(timeChip(it.t), highlight(it.text, it.exact ? q : ""));
        row.addEventListener("click", () => seek(it.t));
        return row;
      }));
    }).catch((e) => { if (mine === searchSeq) results.replaceChildren(failure(e.status, runSearch)); });
  }
  qin.addEventListener("input", () => { clearTimeout(searchTimer); searchTimer = setTimeout(runSearch, 350); });
  qin.addEventListener("keydown", (e) => { if (e.key === "Enter") { clearTimeout(searchTimer); runSearch(); } e.stopPropagation(); });

  function renderHome() {
    home.replaceChildren();
    if (prereq.length) {
      home.appendChild(sectionTitle("먼저 알면 좋은 개념"));
      prereq.forEach((p) => {
        const card = el("div", "card-item");
        const top = el("div", "card-top");
        top.append(el("b", null, p.name), el("span", "chip chip-slide", p.where));
        const ask = el("button", "action", "물어보기"); ask.type = "button";
        ask.addEventListener("click", () => { show("chat"); P.fill(`${p.name} 설명해줘`); });
        card.append(top, el("div", "card-sub", p.why), ask);
        home.appendChild(card);
      });
    }
    home.appendChild(sectionTitle("챕터", chapters.length || null));
    if (!chapters.length) { home.appendChild(note("챕터가 아직 없어요")); return; }
    const list = el("ol", "chapters");
    chapters.forEach((c, i) => {
      const li = el("li"), b = el("button", "chapter"); b.type = "button"; b.dataset.i = String(i);
      b.append(el("span", "ch-time", fmt(c.t)), el("span", "ch-title", c.title));
      b.addEventListener("click", () => seek(c.t));
      li.appendChild(b); list.appendChild(li);
    });
    home.appendChild(list);
    markCurrentChapter();
  }
  function markCurrentChapter() {
    let cur = -1;
    chapters.forEach((c, i) => { if (c.t <= lastSec + 1) cur = i; });
    home.querySelectorAll(".chapter").forEach((b) => { if (+b.dataset.i === cur) b.setAttribute("aria-current", "true"); else b.removeAttribute("aria-current"); });
  }
  function loadExplore() {
    if (loaded.explore === P.videoId) return;
    loaded.explore = P.videoId;
    home.replaceChildren(loading("챕터를 만드는 중"));
    Promise.allSettled([P.call(`/lecture/${P.videoId}/chapters`), P.call(`/lecture/${P.videoId}/prereq`)]).then(([c, p]) => {
      prereq = p.status === "fulfilled" ? p.value.items || [] : [];
      // 영상 대본이 아직 없어 챕터를 못 만들어도 먼저 알면 좋은 개념은 슬라이드로 나오므로(영상 시작 알림의 「보기」가 여기로 온다) 그것은 보여 준다.
      if (c.status === "rejected" && !(c.reason.status === 404 && prereq.length)) { loaded.explore = null; home.replaceChildren(failure(c.reason.status, loadExplore)); return; }
      chapters = c.status === "fulfilled" ? c.value.chapters || [] : [];
      renderHome();
    });
  }

  // ---- 요약: 교수님이 강조한 부분 → 내용 요약 → 확인퀴즈 ----
  const sm = $("v-summary");
  let summaryData = null, quizWarm = null;               // quizWarm: 요약을 읽는 동안 미리 만들어 두는 퀴즈 (처음 만들 때 10초 넘게 걸려서)
  function loadSummary() {
    if (loaded.summary === P.videoId) return;
    loaded.summary = P.videoId;
    sm.replaceChildren(loading("요약을 만드는 중"));
    P.call(`/lecture/${P.videoId}/summary`).then((d) => { summaryData = d; renderSummary(); quizWarm = P.call(`/lecture/${P.videoId}/quiz`).catch(() => null); })
      .catch((e) => { loaded.summary = null; sm.replaceChildren(failure(e.status, loadSummary)); });
  }
  function renderSummary() {
    const d = summaryData, wrap = el("div", "summary");
    wrap.appendChild(sectionTitle("교수님이 강조한 부분", d.emphasis.length || null));
    if (!d.emphasis.length) wrap.appendChild(note("뚜렷한 강조 표현은 없었어요"));
    d.emphasis.forEach((e) => {
      const card = el("div", "card-item emph");
      const top = el("div", "card-top");
      const star = el("span", "star"); star.appendChild(SMI("star", 14));
      top.append(star, el("b", null, e.label));
      card.append(top, el("blockquote", "quote", e.quote), timeChip(e.t));
      wrap.appendChild(card);
    });
    wrap.appendChild(sectionTitle("내용 요약"));
    const list = el("ol", "points");
    d.points.forEach((p) => {
      const li = el("li", "point" + (p.star ? " starred" : ""));
      const mark = el("span", "point-star"); if (p.star) { mark.appendChild(SMI("star", 13)); mark.title = "교수님이 강조한 부분이 들어 있어요"; }
      li.append(timeChip(p.t), el("span", "point-text", p.text), mark);
      list.appendChild(li);
    });
    wrap.appendChild(list);
    const go = el("button", "action primary wide", "확인퀴즈 풀기"); go.type = "button";
    go.addEventListener("click", startQuiz);
    wrap.appendChild(go);
    sm.replaceChildren(wrap);
    sm.scrollTop = 0;
  }

  function startQuiz() {
    sm.replaceChildren(loading("문제를 만드는 중"));
    const warm = quizWarm, fresh = () => P.call(`/lecture/${P.videoId}/quiz`);
    quizWarm = null;
    (warm ? warm.then((d) => d || fresh()) : fresh()).then((d) => runQuiz(d.items))
      .catch((e) => sm.replaceChildren(failure(e.status, startQuiz), backLink()));
  }
  const backLink = () => { const b = el("button", "link-btn", "요약으로"); b.type = "button"; b.prepend(SMI("arrow-left", 14)); b.addEventListener("click", renderSummary); return b; };
  function runQuiz(items) {
    let n = 0, score = 0;
    const step = () => {
      if (n >= items.length) return done();
      const it = items[n], wrap = el("div", "quiz");
      const head = el("div", "quiz-head");
      head.append(el("span", "quiz-count", `${n + 1} / ${items.length}`));
      if (it.emphasized) { const s = el("span", "star"); s.appendChild(SMI("star", 14)); s.title = "교수님이 강조한 내용"; head.appendChild(s); }
      wrap.append(head, el("h3", "quiz-q", it.q));
      const choices = el("div", "choices"), after = el("div", "quiz-after");
      it.choices.forEach((c, i) => {
        const b = el("button", "choice", c); b.type = "button";
        b.addEventListener("click", () => {
          choices.querySelectorAll(".choice").forEach((x, k) => { x.disabled = true; if (k === it.answer) x.classList.add("right"); });
          if (i === it.answer) score++; else b.classList.add("wrong");
          after.append(el("div", "why", it.why || ""));
          if (it.t != null) after.appendChild(timeChip(it.t, `그 장면 ${fmt(it.t)}`));
          const next = el("button", "action primary", n + 1 < items.length ? "다음" : "결과 보기"); next.type = "button";
          next.addEventListener("click", () => { n++; step(); });
          after.appendChild(next);
        });
        choices.appendChild(b);
      });
      wrap.append(choices, after);
      sm.replaceChildren(wrap); sm.scrollTop = 0;
    };
    const done = () => {
      const wrap = el("div", "quiz");
      wrap.append(el("h3", "quiz-q", `${items.length}문제 중 ${score}개 맞혔어요`));
      const again = el("button", "action", "다시 풀기"); again.type = "button"; again.addEventListener("click", () => runQuiz(items));
      const back = el("button", "action primary", "요약으로"); back.type = "button"; back.addEventListener("click", renderSummary);
      const row = el("div", "quiz-after"); row.append(again, back);
      wrap.appendChild(row); sm.replaceChildren(wrap);
    };
    step();
  }

  // ---- 기록: 이 영상에서 북마크한 곳과 저장한 답 ----
  const mine = $("v-mine");
  function loadMine() { refreshMarks(); renderMine(); }
  function renderMine() {
    const list = [...marks].sort((a, b) => a.t - b.t);
    if (!list.length) { mine.replaceChildren(note("북마크한 곳과 저장한 답이 여기 모여요")); return; }
    mine.replaceChildren(sectionTitle("이 영상에서", list.length), ...list.map((m) => {
      const row = el("div", "mark-row"), main = el("div", "mark-main");
      const icon = el("span", "mark-icon"); icon.appendChild(SMI(m.kind === "q" ? "message" : "flag", 15));
      const body = el("div", "mark-body");
      body.appendChild(el("div", "mark-title", m.kind === "q" ? m.text : "북마크"));
      if (m.kind === "q") {
        const a = el("div", "mark-answer", m.answer || ""); body.appendChild(a);
        icon.addEventListener("click", () => a.classList.toggle("open"));
        main.addEventListener("click", (e) => { if (!e.target.closest(".chip, .del")) a.classList.toggle("open"); });
      }
      main.append(icon, body, timeChip(m.t));
      const del = el("button", "del"); del.type = "button"; del.title = "지우기"; del.setAttribute("aria-label", "지우기"); del.appendChild(SMI("x", 14));
      del.addEventListener("click", async () => { await P.marks("remove", { id: m.id }); refreshMarks(); });
      row.append(main, del);
      return row;
    }));
  }

  // ---- 부모와의 연결 ----
  P.opened = (d) => {
    if (curVideo !== d.videoId) { curVideo = d.videoId; Object.keys(loaded).forEach((k) => delete loaded[k]); chapters = []; prereq = []; summaryData = null; quizWarm = null; qin.value = ""; results.replaceChildren(); home.hidden = false; }
    lastSec = d.askedAt || 0;
    refreshMarks();
    if (d.tab) show(d.tab);
    else if (!P.tab) show("chat");
  };
  P.time = (sec) => { lastSec = sec; if (P.tab === "explore") markCurrentChapter(); };
  P.show = show;
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && document.activeElement === qin && qin.value) { qin.value = ""; runSearch(); e.stopPropagation(); } }, true);
})();
