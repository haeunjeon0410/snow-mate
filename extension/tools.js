// 영상 위에 뜨는 학습 도구 화면 (R14~R16): 말한 내용 검색, 먼저 알면 좋은 개념, 영상이 끝난 뒤의 단원 정리와 확인 문제.
// 질문창(panel.html)과 따로 두었다: 질문창은 질문만 하고, 이 화면들은 플레이어의 버튼(손잡이 위의 단추, 영상 끝 화면)에서 열린다.
// 서버 호출과 북마크 저장은 부모(content.js)가 대신하고, 서버가 준 글은 모두 textContent로만 넣는다. 플레이어가 입력칸의 키를 가로채므로 이 화면도 별도 프레임이다.
// 읽기 쉬움이 먼저다: 글자 모양은 제목·본문·보조 셋뿐이고, 칩·색 면·별 같은 장식은 두지 않는다.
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

  // ---- 북마크: 요약 항목과 퀴즈 문제에서 아이콘을 눌러 저장하면 「내 학습 기록」의 북마크에 모인다 ----
  const marks = (op, payload) => new Promise((resolve) => {
    const id = ++seq;
    pending.set(id, (event, data) => { pending.delete(id); resolve(event === "done" ? data : null); });
    toParent({ type: "marks", id, op, videoId, ...payload });
    setTimeout(() => { if (pending.has(id)) { pending.delete(id); resolve(null); } }, 5000);
  });
  const { groupPoints, summaryDetail, quizDetail } = window.SnowmateDetail;
  const markKey = (src, t, text) => (src === "s" ? "s" : `${src}|${Math.round(t)}|${text}`);                    // 요약은 영상당 하나만 북마크한다
  let savedMarks = null;
  const loadSaved = () => marks("list", {}).then((r) => { savedMarks = new Map(); ((r && r.items) || []).filter((m) => m.kind === "b" && m.src).forEach((m) => savedMarks.set(markKey(m.src, m.t, m.text), m.id)); return savedMarks; });
  const bookmarkBtn = (src, t, text, answer, detail) => {                                                  // detail: 학습 기록에서 펼쳐 볼 내용(요약 전체, 문제의 보기와 해설)을 돌려주는 함수
    const b = el("button", "bm"); b.type = "button"; b.title = "북마크"; b.setAttribute("aria-label", "북마크"); b.appendChild(SMI("bookmark", 14));
    const key = markKey(src, t, text), sync = () => { const on = !!savedMarks && savedMarks.has(key); b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); b.title = on ? "북마크 해제" : "북마크"; };
    (savedMarks ? Promise.resolve(savedMarks) : loadSaved()).then(sync);
    b.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (!savedMarks) await loadSaved();
      if (savedMarks.has(key)) { await marks("remove", { id: savedMarks.get(key) }); savedMarks.delete(key); }
      else { const r = await marks("add", { kind: "b", t, text: src === "s" && summaryData && summaryData.headline ? String(summaryData.headline).replace(/\*\*/g, "").slice(0, 200) : text, answer, src, detail: detail ? detail() : null }); if (r && r.id) savedMarks.set(key, r.id); }
      sync();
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
    const out = el("span"), parts = String(text).split(/\*\*(.+?)\*\*/);
    parts.forEach((t, i) => { const clean = t.replace(/\*\*/g, ""); if (!clean) return; if (i % 2) out.appendChild(el("strong", null, clean)); else out.append(clean); });
    return out;
  };
  const loading = (text) => { const b = el("div", "wait"); const t = el("div", "dots"); t.append(el("i"), el("i"), el("i")); b.append(t, el("span", null, text)); return b; };
  const failure = (status, retry) => {
    const b = el("div", "wait");
    b.appendChild(el("span", null, status === 404 ? "준비되지 않은 영상입니다" : status === 429 ? "잠시 뒤 다시 시도해 주세요" : "불러오지 못했습니다"));
    if (status !== 404) { const r = el("button", "btn", "다시 시도"); r.type = "button"; r.addEventListener("click", retry); b.appendChild(r); }
    return b;
  };
  const closeBtn = () => { const x = el("button", "x"); x.type = "button"; x.title = "닫기"; x.setAttribute("aria-label", "닫기"); x.appendChild(SMI("x", 18)); x.addEventListener("click", close); return x; };
  const mascotImg = () => { const m = el("img", "mascot"); m.src = "img/mascot.png"; m.alt = ""; m.width = 24; m.height = 22; return m; };
  const head = (title, extra) => { const h = el("div", "head"); h.append(mascotImg(), el("h2", "head-title", title), ...(extra ? [extra] : []), closeBtn()); return h; };
  const setCard = (cls, ...kids) => {
    card.className = cls; card.replaceChildren(...kids); card.scrollTop = 0;
    const layout = cls === "end" ? "corner" : (mode === "search" || mode === "prereq" || mode === "faq" ? "side" : "full");
    document.documentElement.classList.toggle("full", layout === "full");
    toParent({ type: "tools-layout", layout });
  };


  // 창을 옮기고 크기를 바꿀 수 있는 화면(정리·퀴즈)에서는 머리글을 끌어 옮긴다. 창 크기는 내용에 따라 바뀌지 않고 늘 같다 (보기를 고르거나 문제가 넘어가도 흔들리지 않게).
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
    home.replaceChildren(loading("불러오는 중"));
    call(`/lecture/${videoId}/chapters`).then((d) => { if (mine === token) { chapters = d.chapters || []; renderChapters(); } })
      .catch((e) => { if (mine === token) home.replaceChildren(e.status === 404 ? el("p", "note", "챕터가 없습니다") : failure(e.status, openSearch)); });
    const run = () => {
      const q = qin.value.trim(), s = ++seqS;
      if (q.length < 2) { results.replaceChildren(); home.hidden = false; return; }
      home.hidden = true;
      results.replaceChildren(loading("찾는 중"));
      call(`/lecture/${videoId}/search?q=${encodeURIComponent(q)}`).then((d) => {
        if (s !== seqS) return;
        if (!d.items.length) { results.replaceChildren(el("p", "note", "검색 결과가 없습니다")); return; }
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

  // ---- 먼저 알면 좋은 개념 ----
  function openPrereq() {
    const mine = ++token;
    const body = el("div", "sheet-body"); body.appendChild(loading("찾는 중"));
    setCard("sheet", head("먼저 알면 좋은 개념"), body);
    call(`/lecture/${videoId}/prereq`).then((d) => {
      if (mine !== token) return;
      const items = d.items || [];
      if (!items.length) { body.replaceChildren(el("p", "note", "선행 개념이 없습니다")); return; }
      body.replaceChildren(...items.map((p) => {
        const c = el("div", "pre"), ul = el("ul", "bullets");
        (p.recap || []).forEach((r) => ul.appendChild(el("li", null, r)));
        const hd = el("div", "pre-h"); hd.append(el("b", null, p.name), el("span", "meta", String(p.where).replace(/ 「[^」]*」$/, ""))); c.append(hd, ul);
        return c;
      }));
    }).catch((e) => { if (mine === token) body.replaceChildren(e.status === 404 ? el("p", "note", "선행 개념이 없습니다") : failure(e.status, openPrereq)); });
  }

  // ---- 자주 나오는 질문: 질문을 누르면 답이 펼쳐진다. 교수님이 확인(수정·작성)한 항목에는 작은 표시 ----
  function openFaq() {
    const mine = ++token;
    const body = el("div", "sheet-body"); body.appendChild(loading("불러오는 중"));
    setCard("sheet", head("자주 나오는 질문"), body);
    call(`/lecture/${videoId}/faq`).then((d) => {
      if (mine !== token) return;
      const items = d.items || [];
      if (!items.length) { body.replaceChildren(el("p", "note", "아직 없습니다")); return; }
      body.replaceChildren(...items.map((it, i) => {
        const box = el("div", "faq" + (i === 0 ? " open" : "")), q = el("button", "faq-q");
        q.type = "button"; q.setAttribute("aria-expanded", String(i === 0));
        q.append(el("span", "faq-text", it.q), it.prof ? el("span", "faq-prof", "교수님 확인") : "", SMI("down", 14));
        q.addEventListener("click", () => { const on = box.classList.toggle("open"); q.setAttribute("aria-expanded", String(on)); });
        box.append(q, el("div", "faq-a", it.a));
        return box;
      }));
    }).catch((e) => { if (mine === token) body.replaceChildren(failure(e.status, openFaq)); });
  }

  // ---- 영상이 끝난 뒤: 단원 정리 / 확인 문제 ----
  let summaryData = null, chaptersData = null, quizWarm = null;

  function openEnd(view) {
    if (view === "summary") return showSummary();
    if (view === "quiz") return showQuiz();
    const row = el("div", "end-choices");
    const mk = (text, fn) => { const b = el("button", "end-btn", text); b.type = "button"; b.addEventListener("click", fn); return b; };
    row.append(mk("단원 정리", showSummary), mk("확인 문제", showQuiz));
    const bubble = el("div", "end-bubble"), x = closeBtn(); x.classList.add("end-x");
    bubble.append(x, el("div", "end-say", "수고했어요!"), el("div", "end-sub", "복습해 볼까요?"), row);
    const mascot = el("img", "end-mascot"); mascot.src = "img/mascot-done.png"; mascot.alt = ""; mascot.width = 76; mascot.height = 76;
    setCard("end", bubble, mascot);                                                              // 마스코트가 말을 거는 모양: 화면 한가운데 팝업이 아니라 오른쪽 아래에 가볍게
    warm();                                                                                     // 고르는 동안 미리 만들어 둔다 (처음 만들 때 10초 넘게 걸려서)
  }
  const warm = () => {
    if (!summaryData && !warm.s) warm.s = call(`/lecture/${videoId}/summary`).then((d) => { summaryData = d; return d; }).catch(() => { warm.s = null; return null; });
    if (!chaptersData && !warm.c) warm.c = call(`/lecture/${videoId}/chapters`).then((d) => { chaptersData = d.chapters || []; return chaptersData; }).catch(() => { chaptersData = []; return []; });
    if (!quizWarm) quizWarm = call(`/lecture/${videoId}/quiz`).catch(() => { quizWarm = null; return null; });
  };

  function paper(title, body, foot, extra) {
    setCard("paper", head(title, extra), body, ...(foot ? [foot] : []));
  }

  // 단원 정리: 한 줄 요약 아래에 챕터별로 짧은 글머리 기호. 핵심 용어만 굵게.
  function showSummary() {
    const mine = ++token;
    const body = el("div", "paper-body"); body.appendChild(loading("불러오는 중"));
    const sumBm = bookmarkBtn("s", 0, "단원 정리", "", () => summaryDetail(summaryData, chaptersData)); sumBm.title = "단원 정리 북마크";
    paper("단원 정리", body, null, sumBm);
    warm();
    const go = (d, chapters) => {
      if (mine !== token) return;
      const frag = [];
      if (d.headline) frag.push(el("p", "gist", String(d.headline).replace(/\*\*/g, "")));
      groupPoints(d, chapters).forEach((g) => {
        const sec = el("section", "note");
        if (g.c) { const h = el("h3", "note-h"); h.append(el("span", null, g.c.title), time(g.c.t, null, true)); sec.appendChild(h); }
        const ul = el("ul", "bullets");
        g.items.forEach((p) => { const li = ul.appendChild(el("li", null)); li.appendChild(rich(p.text)); if (p.star) li.classList.add("star"); });       // 교수님이 강조한 항목은 앞의 점이 별표
        sec.appendChild(ul); frag.push(sec);
      });
      if ((d.terms || []).length) {
        const sec = el("section", "note"), ul = el("ul", "bullets");
        sec.appendChild(el("h3", "note-h")).appendChild(el("span", null, "용어"));
        d.terms.forEach((t) => { const li = el("li"); li.append(el("strong", null, t.ko), t.en ? ` (${t.en})` : "", ` ${t.def}`); ul.appendChild(li); });
        sec.appendChild(ul); frag.push(sec);
      }
      const more = el("button", "btn", "확인 문제 풀기"); more.type = "button"; more.addEventListener("click", showQuiz);
      const row = el("div", "q-actions"); row.appendChild(more); frag.push(row);
      body.replaceChildren(...frag);
    };
    Promise.all([summaryData ? Promise.resolve(summaryData) : (warm.s || call(`/lecture/${videoId}/summary`)), chaptersData ? Promise.resolve(chaptersData) : (warm.c || Promise.resolve([]))])
      .then(([d, c]) => d ? go(d, c) : Promise.reject(Object.assign(new Error("x"), { status: 0 })))
      .catch((e) => { warm.s = null; if (mine === token) body.replaceChildren(failure(e.status, showSummary)); });
  }

  function showQuiz() {
    const mine = ++token;
    const body = el("div", "paper-body"); body.appendChild(loading("불러오는 중"));
    paper("확인 문제", body);
    const w = quizWarm; quizWarm = null;
    (w ? w.then((d) => d || call(`/lecture/${videoId}/quiz`)) : call(`/lecture/${videoId}/quiz`))
      .then((d) => { if (mine === token) runQuiz(d.items); })
      .catch((e) => { quizWarm = null; if (mine === token) body.replaceChildren(failure(e.status, showQuiz)); });
  }

  function runQuiz(items) {
    let n = 0, score = 0;
    const results = [];                                                                         // 문제마다 맞혔는지 (결과 화면의 다시 보기 목록)
    const L = "ABCDEFGH";
    const step = () => {
      if (n >= items.length) return done();
      const it = items[n], mine = ++token;
      const body = el("div", "paper-body quiz"), inner = el("div", "qz");                     // 글이 창 끝까지 늘어나지 않게 가운데 좁은 열에 둔다
      const list = el("ol", "choices"), after = el("div", "q-after");
      it.choices.forEach((c, i) => {
        const li = el("li"), b = el("button", "choice"); b.type = "button";
        const txt = el("span", "choice-text", c);
        const note = el("span", "choice-note"); note.hidden = true;                                 // 해설은 보기 안에 붙는다: 보기를 고르면 그 자리에서 이유가 보이고 화면이 길어지지 않는다
        if (it.notes && it.notes[i]) note.textContent = it.notes[i].replace(/^[OX]\.\s*/, "");
        txt.appendChild(note);
        b.append(el("span", "letter", L[i] || String(i + 1)), txt);
        li.append(b);
        b.addEventListener("click", () => {
          list.querySelectorAll(".choice").forEach((x, k) => {
            x.disabled = true;
            if (k === it.answer) { x.classList.add("right"); x.querySelector(".letter").replaceChildren(SMI("check", 13)); }
            else if (k !== i) x.classList.add("dim");                                         // 고르지 않은 오답은 한 단계 옅게: 정답과 내 답이 먼저 보인다
          });
          after.classList.add("on");
          results[n] = i === it.answer;
          if (i === it.answer) score++; else { b.classList.add("wrong"); b.querySelector(".letter").replaceChildren(SMI("x", 13)); }
          if (it.notes) list.querySelectorAll(".choice-note").forEach((nt) => { nt.hidden = !nt.textContent; });
          else if (it.why) after.appendChild(el("p", "why", it.why));
          const row = el("div", "q-actions");
          if (it.t != null) { const chip = el("button", "chip"); chip.type = "button"; chip.append(SMI("play", 10), ` ${fmt(it.t)}`); chip.title = "그 장면으로"; chip.addEventListener("click", () => seek(it.t, true)); row.appendChild(chip); }
          const next = el("button", "btn primary", n + 1 < items.length ? "다음" : "결과 보기"); next.type = "button";
          next.addEventListener("click", () => { n++; step(); });
          row.appendChild(next); after.appendChild(row);
          after.scrollIntoView({ block: "nearest", behavior: "smooth" });
        });
        list.appendChild(li);
      });
      const meter = el("div", "q-meter"), right = el("span", "q-right");
      right.append(el("span", "q-count", `${n + 1} / ${items.length}`), bookmarkBtn("z", it.t || 0, String(it.q).slice(0, 200), String(it.choices[it.answer] || "").slice(0, 300), () => quizDetail(it)));
      meter.append(el("span", "q-concept", it.concept || "확인 문제"), right);
      inner.append(meter, el("h2", "q-text", it.q), list, after);
      body.appendChild(inner);
      paper("확인 문제", body);
    };
    const done = () => {
      const body = el("div", "paper-body result"), inner = el("div", "qz");
      const mascot = el("img", "result-mascot"); mascot.src = "img/mascot-done.png"; mascot.alt = ""; mascot.width = 64; mascot.height = 64;
      const sc = el("div", "score"); sc.append(el("b", null, String(score)), el("span", null, ` / ${items.length}`));
      const review = el("ol", "review");                                                      // 문제마다 맞힘·틀림 한 줄
      items.forEach((it, k) => {
        const ok = !!results[k], li = el("li", ok ? "ok" : "no");
        const mark = el("span", "mark"); mark.appendChild(SMI(ok ? "check" : "x", 12));
        li.append(mark, el("span", "rv-concept", it.concept || `${k + 1}번`), el("span", "rv-q", it.q));
        review.appendChild(li);
      });
      const row = el("div", "q-actions");
      const again = el("button", "btn", "다시 풀기"); again.type = "button"; again.addEventListener("click", () => runQuiz(items));
      const back = el("button", "btn primary", "단원 정리"); back.type = "button"; back.addEventListener("click", showSummary);
      row.append(again, back);
      inner.append(mascot, sc, review, row);
      body.appendChild(inner);
      paper("확인 문제", body);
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
      if (videoId !== d.videoId) { savedMarks = null; summaryData = null; chaptersData = null; quizWarm = null; warm.s = null; warm.c = null; }
      videoId = d.videoId; lastSec = d.sec || 0; mode = d.mode;
      reset();
      document.documentElement.classList.toggle("side", mode === "search" || mode === "prereq" || mode === "faq");
      if (mode === "search") openSearch();
      else if (mode === "prereq") openPrereq();
      else if (mode === "faq") openFaq();
      else if (mode === "end") openEnd(d.view);
    } else if (d.type === "time") { lastSec = d.sec; onTime(); }
    else if (d.type === "reset") { reset(); card.replaceChildren(); }
    else if (d.type === "ask-event" && pending.has(d.id)) pending.get(d.id)(d.event, d.data);
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); close(); } });
  $("scrim").addEventListener("click", (e) => { if (e.target === $("scrim") && mode !== "end") close(); });
})();
