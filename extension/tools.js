// 영상 위에 뜨는 학습 도구 화면 (R14~R16): 말한 내용 검색, 먼저 알면 좋은 개념, 영상이 끝난 뒤의 요약과 확인퀴즈.
// 질문창(panel.html)과 따로 두었다: 질문창은 질문만 하고, 이 화면들은 플레이어의 버튼(손잡이 위의 단추, 영상 끝 화면)에서 열린다.
// 서버 호출과 북마크 저장은 부모(content.js)가 대신하고, 서버가 준 글은 모두 textContent로만 넣는다. 플레이어가 입력칸의 키를 가로채므로 이 화면도 별도 프레임이다.
(() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const pad = (n) => String(n).padStart(2, "0");
  const fmt = (sec) => { const s = Math.max(0, Math.round(sec)), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`; };
  const toParent = (msg) => window.parent.postMessage({ sm: 1, ...msg }, "*");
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
  const seek = (sec, andClose) => { toParent({ type: "seek", sec }); if (andClose) close(); };

  const timeChip = (sec, label, andClose) => {
    const c = el("button", "chip", label == null ? fmt(sec) : label);
    c.type = "button"; c.title = "그 장면으로 이동"; c.prepend(SMI("play", 10));
    c.addEventListener("click", (e) => { e.stopPropagation(); seek(sec, andClose); });
    return c;
  };
  const loading = (text) => { const b = el("div", "wait"); const t = el("div", "dots"); t.append(el("i"), el("i"), el("i")); b.append(t, el("span", null, text)); return b; };
  const failure = (status, retry) => {
    const b = el("div", "wait");
    b.appendChild(el("span", null, status === 404 ? "교수님 설명이 아직 반영되지 않았어요" : status === 429 ? "잠시 뒤에 다시 시도해 주세요" : "불러오지 못했어요"));
    if (status !== 404) { const r = el("button", "btn", "다시 시도"); r.type = "button"; r.addEventListener("click", retry); b.appendChild(r); }
    return b;
  };
  const closeBtn = () => { const x = el("button", "x"); x.type = "button"; x.title = "닫기"; x.setAttribute("aria-label", "닫기"); x.appendChild(SMI("x", 18)); x.addEventListener("click", close); return x; };
  const mascotImg = () => { const m = el("img", "mascot"); m.src = "img/mascot.png"; m.alt = ""; m.width = 24; m.height = 22; return m; };
  const setCard = (cls, ...kids) => { card.className = cls; card.replaceChildren(...kids); card.scrollTop = 0; };

  // ---- 말한 내용 검색 + 챕터 ----
  function openSearch() {
    const mine = ++token;
    const top = el("div", "sheet-top"), box = el("label", "searchbox"), qin = el("input", "searchin");
    qin.type = "search"; qin.placeholder = "말한 내용으로 검색"; qin.maxLength = 100; qin.setAttribute("aria-label", "말한 내용으로 검색");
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
    home.replaceChildren(loading("챕터를 만드는 중"));
    call(`/lecture/${videoId}/chapters`).then((d) => { if (mine === token) { chapters = d.chapters || []; renderChapters(); } })
      .catch((e) => { if (mine === token) home.replaceChildren(e.status === 404 ? el("p", "note", "챕터가 아직 없어요") : failure(e.status, openSearch)); });
    const hl = (text, q) => {
      const out = el("span"), i = q ? text.toLowerCase().indexOf(q.toLowerCase()) : -1;
      if (i < 0) { out.textContent = text; return out; }
      out.append(text.slice(0, i), el("mark", null, text.slice(i, i + q.length)), text.slice(i + q.length));
      return out;
    };
    const run = () => {
      const q = qin.value.trim(), s = ++seqS;
      if (q.length < 2) { results.replaceChildren(); home.hidden = false; return; }
      home.hidden = true;
      results.replaceChildren(loading("찾는 중"));
      call(`/lecture/${videoId}/search?q=${encodeURIComponent(q)}`).then((d) => {
        if (s !== seqS) return;
        if (!d.items.length) { results.replaceChildren(el("p", "note", "찾지 못했어요. 다른 말로 검색해 보세요")); return; }
        results.replaceChildren(...d.items.map((it) => {
          const row = el("button", "row-item"); row.type = "button";
          row.append(timeChip(it.t, null, true), hl(it.text, it.exact ? q : ""));
          row.addEventListener("click", () => seek(it.t, true));
          return row;
        }));
      }).catch((e) => { if (s === seqS) results.replaceChildren(failure(e.status, run)); });
    };
    qin.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 350); });
    qin.addEventListener("keydown", (e) => { if (e.key === "Enter") { clearTimeout(timer); run(); } });
    setTimeout(() => qin.focus(), 50);
  }

  // ---- 먼저 알면 좋은 개념 ----
  function openPrereq() {
    const mine = ++token;
    const head = el("div", "sheet-top"); head.append(mascotImg(), el("h2", "sheet-title", "먼저 알면 좋은 개념"), closeBtn());
    const body = el("div", "sheet-body"); body.appendChild(loading("찾는 중"));
    setCard("sheet", head, body);
    call(`/lecture/${videoId}/prereq`).then((d) => {
      if (mine !== token) return;
      const items = d.items || [];
      if (!items.length) { body.replaceChildren(el("p", "note", "앞 주차에서 따로 짚을 개념이 없어요")); return; }
      body.replaceChildren(...items.map((p) => {
        const c = el("div", "pre");
        const t = el("div", "pre-top"); t.append(el("b", null, p.name), el("span", "tag", p.where));
        c.append(t, el("div", "pre-why", p.why));
        return c;
      }));
    }).catch((e) => { if (mine === token) body.replaceChildren(e.status === 404 ? el("p", "note", "앞 주차에서 따로 짚을 개념이 없어요") : failure(e.status, openPrereq)); });
  }

  // ---- 영상이 끝난 뒤: 요약 / 확인퀴즈 ----
  let summaryData = null, quizWarm = null;
  const star = (n = 14) => { const s = el("span", "star"); s.appendChild(SMI("star", n)); return s; };

  function openEnd(view) {
    if (view === "summary") return showSummary();
    if (view === "quiz") return showQuiz();
    const top = el("div", "head"); top.append(mascotImg(), el("span", "grow"), closeBtn());
    const row = el("div", "end-choices");
    const mk = (icon, text, fn) => { const b = el("button", "end-btn"); b.type = "button"; b.append(SMI(icon, 22), el("span", null, text)); b.addEventListener("click", fn); return b; };
    row.append(mk("list", "요약 보기", showSummary), mk("check", "확인퀴즈 풀기", showQuiz));
    setCard("end", top, row);
    warm();                                                                                     // 고르는 동안 요약과 퀴즈를 미리 만들어 둔다 (처음 만들 때 10초 넘게 걸려서)
  }
  const warm = () => {
    if (!summaryData && !warm.s) warm.s = call(`/lecture/${videoId}/summary`).then((d) => { summaryData = d; return d; }).catch(() => { warm.s = null; return null; });
    if (!quizWarm) quizWarm = call(`/lecture/${videoId}/quiz`).catch(() => { quizWarm = null; return null; });
  };

  // 요약 | 퀴즈를 머리글의 전환으로 오간다 (대시보드의 「질문 | 다시 본 구간」과 같은 모양)
  function paper(which, body, foot) {
    const bar = el("div", "head"), seg = el("div", "seg");
    seg.setAttribute("role", "tablist");
    [["summary", "요약", showSummary], ["quiz", "퀴즈", showQuiz]].forEach(([k, t, fn]) => {
      const b = el("button", null, t); b.type = "button"; b.setAttribute("role", "tab"); b.setAttribute("aria-selected", String(k === which));
      b.addEventListener("click", () => { if (k !== which) fn(); });
      seg.appendChild(b);
    });
    bar.append(mascotImg(), seg, el("span", "grow"), closeBtn());
    setCard("paper", bar, body, ...(foot ? [foot] : []));
  }

  function showSummary() {
    const mine = ++token;
    const body = el("div", "paper-body"); body.appendChild(loading("요약을 만드는 중"));
    paper("summary", body);
    warm();
    const go = (d) => {
      if (mine !== token) return;
      summaryData = d;
      const frag = [];
      if (d.emphasis.length) {
        frag.push(el("h3", "sub", "교수님이 강조한 부분"));
        d.emphasis.forEach((e) => {
          const c = el("div", "emph");
          const t = el("div", "emph-top"); t.append(star(), el("b", null, e.label), timeChip(e.t, null, true));
          c.append(t, el("blockquote", null, e.quote));
          frag.push(c);
        });
      }
      frag.push(el("h3", "sub", "내용 요약"));
      const ol = el("ol", "points");
      d.points.forEach((p) => {
        const li = el("li", "point"), txt = el("span", "point-text", p.text);
        if (p.star) { const s2 = star(12); s2.title = "교수님이 강조한 부분이 들어 있어요"; txt.appendChild(s2); }
        li.append(timeChip(p.t, null, true), txt);
        ol.appendChild(li);
      });
      frag.push(ol);
      body.replaceChildren(...frag);
      const foot = el("div", "paper-foot"), q = el("button", "btn primary", "확인퀴즈 풀기"); q.type = "button"; q.addEventListener("click", showQuiz);
      foot.appendChild(q);
      card.appendChild(foot);
    };
    (summaryData ? Promise.resolve(summaryData) : (warm.s || call(`/lecture/${videoId}/summary`))).then((d) => d ? go(d) : Promise.reject(Object.assign(new Error("x"), { status: 0 })))
      .catch((e) => { warm.s = null; if (mine === token) body.replaceChildren(failure(e.status, showSummary)); });
  }

  function showQuiz() {
    const mine = ++token;
    const body = el("div", "paper-body"); body.appendChild(loading("문제를 만드는 중"));
    paper("quiz", body);
    const w = quizWarm; quizWarm = null;
    (w ? w.then((d) => d || call(`/lecture/${videoId}/quiz`)) : call(`/lecture/${videoId}/quiz`))
      .then((d) => { if (mine === token) runQuiz(d.items); })
      .catch((e) => { quizWarm = null; if (mine === token) body.replaceChildren(failure(e.status, showQuiz)); });
  }

  function runQuiz(items) {
    let n = 0, score = 0;
    const L = "ABCDEFGH";
    const step = () => {
      if (n >= items.length) return done();
      const it = items[n], mine = ++token;
      const body = el("div", "paper-body quiz");
      const prog = el("div", "q-prog"), fill = el("i");
      fill.style.width = `${(n / items.length) * 100}%`; prog.appendChild(fill);
      const head = el("div", "q-head");
      head.append(el("span", null, `${n + 1} / ${items.length}`));
      if (it.emphasized) { const s2 = star(13); s2.title = "교수님이 강조한 내용"; head.appendChild(s2); }
      const list = el("ol", "choices"), after = el("div", "q-after");
      it.choices.forEach((c, i) => {
        const li = el("li"), b = el("button", "choice"); b.type = "button";
        b.append(el("span", "letter", L[i] || String(i + 1)), el("span", "choice-text", c));
        b.addEventListener("click", () => {
          list.querySelectorAll(".choice").forEach((x, k) => { x.disabled = true; if (k === it.answer) x.classList.add("right"); });
          if (i === it.answer) score++; else b.classList.add("wrong");
          if (it.why) after.appendChild(el("p", "why", it.why));
          const row = el("div", "q-actions");
          if (it.t != null) row.appendChild(timeChip(it.t, `그 장면 ${fmt(it.t)}`, true));
          const next = el("button", "btn primary", n + 1 < items.length ? "다음" : "결과 보기"); next.type = "button";
          next.addEventListener("click", () => { n++; step(); });
          row.appendChild(next); after.appendChild(row);
          after.scrollIntoView({ block: "nearest", behavior: "smooth" });
        });
        li.appendChild(b); list.appendChild(li);
      });
      body.append(prog, head, el("h2", "q-text", it.q), list, after);
      paper("quiz", body);
    };
    const done = () => {
      const body = el("div", "paper-body result");
      const sc = el("div", "score"); sc.append(el("b", null, String(score)), el("span", null, ` / ${items.length}`));
      const row = el("div", "q-actions");
      const again = el("button", "btn", "다시 풀기"); again.type = "button"; again.addEventListener("click", () => runQuiz(items));
      const back = el("button", "btn primary", "요약 보기"); back.type = "button"; back.addEventListener("click", showSummary);
      row.append(again, back);
      body.append(sc, row);
      paper("quiz", body);
    };
    step();
  }

  // ---- 부모와의 연결 ----
  let onTime = () => {};
  const reset = () => { token++; onTime = () => {}; };
  window.addEventListener("message", (e) => {
    if (e.source !== window.parent || !e.data || e.data.sm !== 1) return;
    const d = e.data;
    if (d.type === "open") {
      if (videoId !== d.videoId) { summaryData = null; quizWarm = null; warm.s = null; }
      videoId = d.videoId; lastSec = d.sec || 0; mode = d.mode;
      reset();
      if (mode === "search") openSearch();
      else if (mode === "prereq") openPrereq();
      else if (mode === "end") openEnd(d.view);
    } else if (d.type === "time") { lastSec = d.sec; onTime(); }
    else if (d.type === "reset") { reset(); card.replaceChildren(); }
    else if (d.type === "ask-event" && pending.has(d.id)) pending.get(d.id)(d.event, d.data);
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); close(); } });
  $("scrim").addEventListener("click", (e) => { if (e.target === $("scrim") && mode !== "end") close(); });
})();
