// SNOWBOARD 강좌 홈(course/view.php)의 질문창 (spec 14, ADR-0046): 영상을 틀지 않고도 강좌 전체 자료와 공지사항·강의계획서로 질문한다.
// 입구는 SNOWBOARD의 TOP 버튼 위에 올라앉은 일반 마스코트다. TOP 버튼과 한 몸이라 같이 나타나고 같이 사라진다(하은 님 11/25).
// 누르면 영상 위의 질문창과 같은 화면(panel.html, 확장 주소의 별도 프레임)이 마스코트의 말풍선으로 그 자리에서 커지며 나온다.
// 질문의 자리는 영상 id 대신 「course-<강좌 번호>」이고 시점은 없다(0). 서버가 이 강좌를 알 때(자료가 한 번이라도 준비됐을 때)에만 버튼을 보인다.
// 학생 화면에만 있다(교수자 화면에는 「학생 질문 리포트」만). 서버 호출은 모두 background가 한다.
(() => {
  if (window !== window.top || window.__snowmateHome) return;
  window.__snowmateHome = true;
  const courseId = new URLSearchParams(location.search).get("id") || "";
  if (!/^\d{1,12}$/.test(courseId)) return;
  const VID = `course-${courseId}`, VIDEO_ID = /^[A-Za-z0-9_-]{1,64}$/;
  const alive = () => { try { return !!chrome.runtime.id; } catch (e) { return false; } };
  const send = (msg) => new Promise((resolve) => { try { chrome.runtime.sendMessage(msg, (res) => resolve(chrome.runtime.lastError ? null : res)); } catch (e) { resolve(null); } });
  const courseTitle = () => { const h = document.querySelector(".page-header-headings h1, #page-header h1, h1"); return ((h && h.textContent) || "").replace(/\s+/g, " ").trim().slice(0, 80); };

  // 이 강좌 화면의 영상: 영상 번호 → 항목 번호(cmid). 영상 번호는 videoid.js가 기억해 둔 것만 쓴다 (여기서 보기 페이지를 새로 열지 않는다).
  function videos() {
    const out = {};
    document.querySelectorAll("li[id^=module-].modtype_xncommons").forEach((li) => {
      const a = li.querySelector("a.aalink");
      const cmid = a && new URL(a.getAttribute("href"), location.href).searchParams.get("id");
      const vid = cmid && /^\d+$/.test(cmid) && window.SnowmateVideoId && window.SnowmateVideoId.cached(cmid);
      if (vid) out[vid] = cmid;
    });
    return out;
  }

  let btn = null, frame = null, card = null;                          // card: 말풍선(꼬리가 달린 틀), frame: 그 안의 질문창
  const isOpen = () => !!card && card.classList.contains("open");
  const toPanel = (msg) => {
    if (!frame || frame.dataset.ready !== "1" || !frame.contentWindow) return;          // 프레임이 다 올라오기 전에는 보내지 않는다 (load에서 다시 보낸다)
    try { frame.contentWindow.postMessage({ sm: 1, ...msg }, frame.dataset.origin); } catch (e) { /* 무시 */ }
  };
  const sendOpen = () => toPanel({ type: "open", askedAt: 0, videoId: VID, lectureReady: false, course: { id: courseId, title: courseTitle(), videos: Object.keys(videos()) } });

  function ensureFrame() {
    if (frame && frame.isConnected) return;
    card = document.createElement("div");
    card.className = "snowmate-home-card";
    frame = document.createElement("iframe");
    frame.className = "snowmate-home-frame";
    frame.src = chrome.runtime.getURL("panel.html");
    frame.dataset.origin = new URL(frame.src).origin;
    frame.title = "SNOW:MATE";
    frame.allow = "clipboard-write";                                  // 질문창의 「질문 복사」(Q&A 주소를 모를 때)가 막히지 않게
    const f = frame;
    f.addEventListener("load", () => { f.dataset.ready = "1"; if (isOpen()) { sendOpen(); if (window.SnowmateSlideViewer && window.SnowmateSlideViewer.context()) toPanel({ type: "view", on: true }); } });          // 크게 보기 옆에서 여는 중이었으면 안내도 (C)
    card.appendChild(frame);
    addGrips();
    document.body.appendChild(card);
    applySize();
  }

  // ---- 말풍선 크기: 기본은 폭 320px에 내용만큼의 높이다(질문창이 알려 준다). 왼쪽·위쪽 가장자리와 왼쪽 위 모서리를 끌면 그 크기로 고정되고 이 브라우저에 기억한다.
  //      가장자리를 빠르게 두 번 누르면 기본으로 돌아간다. 오른쪽 아래(마스코트 쪽)는 움직이지 않으므로 어떤 크기에서도 마스코트를 가리지 않는다.
  const SIZE_KEY = "snowmate-home-size", MIN_W = 260, MIN_H = 160;
  let size = null, autoH = 0;                                          // size: 사용자가 정한 {w, h} (없으면 기본), autoH: 질문창이 알려 준 내용 높이
  try { const z = JSON.parse(localStorage.getItem(SIZE_KEY) || "null"); if (z && z.w > 0 && z.h > 0) size = { w: z.w, h: z.h }; } catch (e) { /* 기억 못 해도 된다 */ }
  const clampSize = (z) => ({ w: Math.round(Math.max(MIN_W, Math.min(z.w, window.innerWidth - 110))), h: Math.round(Math.max(MIN_H, Math.min(z.h, window.innerHeight - 150))) });
  // 자리: 머리글을 끌어 옮기면 왼쪽 위({x, y})를 기억한다. 옮긴 말풍선은 마스코트에서 떨어지므로 꼬리를 감춘다. 머리글을 빠르게 두 번 누르면 기본 자리와 크기로.
  const POS_KEY = "snowmate-home-pos";
  let pos = null;
  try { const z = JSON.parse(localStorage.getItem(POS_KEY) || "null"); if (z && Number.isFinite(z.x) && Number.isFinite(z.y)) pos = z; } catch (e) { /* 기억 못 해도 된다 */ }
  function applySize() {
    if (!card) return;
    card.classList.toggle("sized", !!size);
    if (size) { const z = clampSize(size); card.style.width = `${z.w}px`; card.style.height = `${z.h}px`; }
    else { card.style.width = ""; card.style.height = autoH ? `${autoH}px` : ""; }
    card.classList.toggle("moved", !!pos);
    if (pos) {
      const w = card.offsetWidth || 320, h = parseFloat(card.style.height) || card.offsetHeight || 124;
      Object.assign(card.style, { left: `${Math.round(Math.max(0, Math.min(pos.x, window.innerWidth - w)))}px`, top: `${Math.round(Math.max(0, Math.min(pos.y, window.innerHeight - h)))}px`, right: "auto", bottom: "auto" });
    } else ["left", "top", "right", "bottom"].forEach((k) => card.style.removeProperty(k));
    follow();
  }
  // 말풍선의 실제 자리 (열리는 애니메이션의 크기 변환과 상관없이)
  function cardBox() {
    const w = card.offsetWidth;
    const left = pos ? parseFloat(card.style.left) || 0 : window.innerWidth - (parseFloat(getComputedStyle(card).right) || 0) - w;
    return { left, right: left + w };
  }
  const follow = () => { const sv = window.SnowmateSlideViewer; if (card && isOpen() && sv && sv.place) { const b = cardBox(); sv.place(b.left, b.right); } };
  let endDrag = null;
  function startDrag(px, py) {
    if (endDrag) endDrag();
    const b = card.getBoundingClientRect(), shield = document.createElement("div");
    shield.className = "snowmate-home-shield"; document.body.appendChild(shield);
    card.classList.add("resizing");
    const move = (e) => { pos = { x: b.left + (e.clientX - px), y: b.top + (e.clientY - py) }; applySize(); };
    const end = () => {
      shield.remove(); endDrag = null; card.classList.remove("resizing");
      if (pos) { pos = { x: Math.round(parseFloat(card.style.left) || 0), y: Math.round(parseFloat(card.style.top) || 0) }; try { localStorage.setItem(POS_KEY, JSON.stringify(pos)); } catch (e) { /* 무시 */ } }
    };
    endDrag = end;
    shield.addEventListener("pointermove", move); shield.addEventListener("pointerup", end); shield.addEventListener("pointercancel", end);
  }
  function resetPlace() { pos = null; size = null; try { localStorage.removeItem(POS_KEY); localStorage.removeItem(SIZE_KEY); } catch (e) { /* 무시 */ } applySize(); }
  function addGrips() {
    ["w", "n", "nw"].forEach((edge) => {
      const g = document.createElement("div");
      g.className = "snowmate-home-grip"; g.dataset.edge = edge;
      let start = null, moved = false, lastTap = 0;
      g.addEventListener("pointerdown", (e) => {
        const r = card.getBoundingClientRect();
        start = { x: e.clientX, y: e.clientY, w: r.width, h: r.height, left: r.left, top: r.top }; moved = false;
        g.setPointerCapture(e.pointerId); card.classList.add("resizing"); e.preventDefault();
      });
      g.addEventListener("pointermove", (e) => {
        if (!start) return;
        if (Math.abs(e.clientX - start.x) + Math.abs(e.clientY - start.y) > 3) moved = true;
        if (!moved) return;
        size = clampSize({ w: edge === "n" ? start.w : start.w - (e.clientX - start.x), h: edge === "w" ? start.h : start.h - (e.clientY - start.y) });
        if (pos) pos = { x: start.left + start.w - size.w, y: start.top + start.h - size.h };          // 옮긴 자리에서는 오른쪽 아래를 그대로 두고 왼쪽 위로 키운다
        applySize();
      });
      const end = () => {
        if (!start) return;
        start = null; card.classList.remove("resizing");
        if (!moved) {                                                   // 끌지 않고 누르기만 한 두 번: 기본 크기로
          const now = Date.now();
          if (now - lastTap < 400) { size = null; lastTap = 0; applySize(); try { localStorage.removeItem(SIZE_KEY); } catch (e) { /* 무시 */ } return; }
          lastTap = now;
          return;
        }
        try { localStorage.setItem(SIZE_KEY, JSON.stringify(size)); if (pos) localStorage.setItem(POS_KEY, JSON.stringify(pos)); } catch (e) { /* 무시 */ }
      };
      g.addEventListener("pointerup", end); g.addEventListener("pointercancel", end);
      card.appendChild(g);
    });
  }
  window.addEventListener("resize", () => { if (size) applySize(); });        // 창이 작아지면 그 안으로 줄인다
  function open() {
    if (!alive()) return;
    ensureFrame();
    hideHint(true);
    hintSave("opened");                                               // 한 번 열어 봤으면 제안은 다시 띄우지 않는다
    clearTimeout(closing);
    card.classList.remove("closing");
    card.classList.add("open");
    btn.classList.add("on"); btn.setAttribute("aria-expanded", "true");
    sync();                                                           // 열려 있는 동안은 TOP이 사라져도 마스코트가 남는다
    sendOpen();
    try { frame.contentWindow.focus(); } catch (e) { /* 아직 올라오는 중 */ }
  }
  let closing = 0;
  function close() {
    if (!isOpen()) return;
    if (window.SnowmateSlideViewer && window.SnowmateSlideViewer.unbeside) window.SnowmateSlideViewer.unbeside();          // 크게 보기가 비켜 둔 자리를 되돌린다 (C)
    card.classList.remove("open");
    card.classList.add("closing");                                    // 마스코트 쪽으로 작아지며 들어간다
    closing = setTimeout(() => { if (card) card.classList.remove("closing"); }, 160);
    if (btn) { btn.classList.remove("on"); btn.setAttribute("aria-expanded", "false"); }
    sync();
  }

  // TOP 버튼과 한 몸: TOP은 화면을 내리면 서서히 나타나고 맨 위로 가면 사라진다(페이지가 그 요소의 display·opacity를 바꾼다, 실제 페이지에서 확인 11/25).
  // 그 값을 그대로 옮겨 같이 나타나고 같이 사라진다. 질문창이 열려 있는 동안만 TOP이 없어도 남는다. TOP 버튼이 없는 화면이면 늘 보인다.
  const topBtn = () => document.querySelector("#coursemos-common-buttons .pagetop-btn");
  let watcher = null, watched = null, wasShown = false;
  function sync() {
    if (!btn) return;
    const t = topBtn();
    if (t !== watched) {                                              // TOP 요소를 (다시) 찾았으면 그 변화를 지켜본다
      if (watcher) watcher.disconnect();
      watched = t; watcher = null;
      if (t) { watcher = new MutationObserver(sync); watcher.observe(t, { attributes: true, attributeFilter: ["style", "class"] }); }
    }
    const cs = t ? getComputedStyle(t) : null;
    const shown = !t || cs.display !== "none" || isOpen();
    btn.style.display = shown ? "block" : "none";
    btn.style.opacity = !t || isOpen() || cs.display === "none" ? "1" : cs.opacity;
    if (shown && !wasShown) { btn.classList.remove("hop"); void btn.offsetWidth; btn.classList.add("hop"); showHint(); }
    if (!shown) hideHint(true);
    wasShown = shown;
  }

  // 마스코트의 제안 (하은 님 11/25): 마스코트가 나타날 때 옆에 한 줄 말풍선으로 무엇을 하는 것인지 알린다. 누르면 질문창이 열린다.
  // 귀찮게 하지 않는다: 이 강좌에서 질문창을 한 번이라도 열었으면 다시 띄우지 않고, 그 전에도 하루에 한 번만, 7초 뒤 저절로 사라진다.
  const HINT_KEY = "snowmate-home-hint", HINT_TEXT = "뭐든지 물어보세요", HINT_MS = 7000;
  const hintState = () => { try { return JSON.parse(localStorage.getItem(HINT_KEY) || "{}"); } catch (e) { return {}; } };
  const hintSave = (v) => { try { const all = hintState(); all[courseId] = v; localStorage.setItem(HINT_KEY, JSON.stringify(Object.fromEntries(Object.entries(all).slice(-50)))); } catch (e) { /* 기억 못 해도 된다 */ } };
  let hint = null, hintTimer = 0;
  // 팝업의 「처음 상태로」: 이 페이지 저장소의 안내 말풍선 기억도 지운다 (팝업은 이 저장소에 닿지 못한다)
  const RESET_SEEN = "snowmate-reset-seen";
  const applyReset = (at) => { try { if (at && at > Number(localStorage.getItem(RESET_SEEN) || 0)) { localStorage.removeItem(HINT_KEY); localStorage.setItem(RESET_SEEN, String(at)); } } catch (e) { /* 무시 */ } };
  chrome.storage.local.get("snowmateResetAt").then((v) => applyReset(v.snowmateResetAt)).catch(() => {});
  chrome.storage.onChanged.addListener((ch) => { if (ch.snowmateResetAt) applyReset(ch.snowmateResetAt.newValue); });
  function showHint() {
    const today = new Date().toLocaleDateString("sv-SE"), seen = hintState()[courseId];
    if (hint || isOpen() || seen === "opened" || seen === today) return;
    hintSave(today);
    hint = document.createElement("button");
    hint.type = "button"; hint.className = "snowmate-home-hint show"; hint.textContent = HINT_TEXT;
    hint.addEventListener("click", () => open());
    document.body.appendChild(hint);
    hintTimer = setTimeout(() => hideHint(false), HINT_MS);
  }
  function hideHint(now) {
    if (!hint) return;
    clearTimeout(hintTimer);
    const h = hint; hint = null;
    if (now) return h.remove();
    h.classList.remove("show"); h.classList.add("hide");
    setTimeout(() => h.remove(), 180);
  }

  function mount() {
    if (btn || !document.body) return;
    btn = document.createElement("button");
    btn.type = "button"; btn.className = "snowmate-home-btn"; btn.id = "snowmate-home-btn";
    btn.setAttribute("aria-label", "SNOW:MATE 질문"); btn.setAttribute("aria-expanded", "false"); btn.title = "SNOW:MATE";
    const img = document.createElement("img");
    img.src = chrome.runtime.getURL("img/mascot.png"); img.alt = "";
    btn.appendChild(img);
    btn.addEventListener("click", () => (isOpen() ? close() : open()));
    document.body.appendChild(btn);
    sync();
    window.addEventListener("scroll", sync, { passive: true });        // TOP 요소가 나중에 생기는 경우를 위해 스크롤 때도 한 번 본다
  }
  function unmount() {
    window.removeEventListener("scroll", sync);
    if (watcher) watcher.disconnect();
    watcher = watched = null; wasShown = false;
    clearTimeout(closing);
    if (window.SnowmateSlideViewer) window.SnowmateSlideViewer.close();
    hideHint(true);
    if (btn) btn.remove();
    if (card) card.remove();
    btn = frame = card = null;
  }

  // ---- 질문창이 부탁하는 일 (영상 위의 content.js와 같은 약속): 질문은 포트로 넘겨 서버의 조각 답을 그대로 돌려주고, 나머지는 한 번 묻고 답한다 ----
  const reply = (d, event, data) => toPanel({ type: "ask-event", id: d.id, event, data });
  const askPorts = new Map();
  function relayAsk(d) {
    let port, finished = false;
    try { port = chrome.runtime.connect({ name: "ask-stream" }); } catch (e) { return reply(d, "error", { status: 0, error: "" }); }
    askPorts.set(d.id, port);
    port.onMessage.addListener(({ event, data }) => {
      reply(d, event, data);
      if (event === "done" || event === "error") { finished = true; askPorts.delete(d.id); port.disconnect(); }
    });
    port.onDisconnect.addListener(() => { askPorts.delete(d.id); if (!finished) reply(d, "error", { status: 0, error: "" }); });
    const p = d.payload || {};
    const at = window.SnowmateSlideViewer && window.SnowmateSlideViewer.context();          // 크게 보기 옆에서 물었다 (C): 그 강의의 질문으로, 보고 있는 자료와 쪽을 싣는다
    const lec = at ? (/^sup-(.+)-\d+$/.exec(at.doc) || [null, at.doc])[1] : null;
    port.postMessage({ video_id: lec || VID, t: 0, question: String(p.question || "").slice(0, 500), mode: p.mode || null, history: Array.isArray(p.history) ? p.history.slice(-2) : [], regen: !!p.regen,
                       ...(at ? { doc: at.doc, page: at.page } : {}),
                       ...(/^[A-Za-z0-9]{8,40}$/.test(p.thread || "") ? { thread: p.thread } : {}), ...(/^[A-Za-z0-9]{8,40}$/.test(p.prev || "") ? { prev: p.prev } : {}) });      // 자리는 늘 이 강좌의 홈이다
  }
  async function relaySlide(d) {
    if (!VIDEO_ID.test(String(d.videoId)) || !Number.isInteger(d.page)) return reply(d, "error", {});
    const res = await send({ type: "slide", videoId: d.videoId, page: d.page });
    reply(d, res && res.ok ? "done" : "error", res && res.ok ? { url: res.url } : {});
  }
  async function relayQna(d) {
    const res = await send({ type: "qna", draft: { videoId: VID, t: 0, question: String(d.question || "").slice(0, 500), course: courseId } });
    reply(d, res && res.ok ? "done" : "error", {});
  }
  // 근거 칩의 영상 시점: 그 영상을 새 탭으로 열고 그 장면으로 간다 (「내 학습 기록」과 같은 방식: 이동할 장면을 맡겨 두면 content.js가 영상이 시작될 때 옮긴다)
  function openVideo(videoId, sec) {
    const cmid = videos()[String(videoId)];
    if (!cmid) return;
    window.open(new URL(`/mod/xncommons/viewer.php?id=${encodeURIComponent(cmid)}`, location.href).href, "_blank");
    try { chrome.storage.local.set({ snowmatePendingSeek: { videoId: String(videoId), t: Math.max(0, Number(sec) || 0), at: Date.now() } }); } catch (e) { /* 무시 */ }
  }
  function openSyllabus() {
    const a = document.querySelector('a[href*="/local/ubion/course/syllabus.php"]');
    if (a) window.open(a.href, "_blank", "noopener");
  }

  window.addEventListener("message", (e) => {
    if (!frame || e.source !== frame.contentWindow || e.origin !== frame.dataset.origin || !e.data || e.data.sm !== 1 || !alive()) return;
    const d = e.data;
    if (d.type === "close") close();
    else if (d.type === "panel-drag") { if (Number.isFinite(d.x) && Number.isFinite(d.y)) { const r = frame.getBoundingClientRect(); startDrag(r.left + d.x, r.top + d.y); } }
    else if (d.type === "panel-drag-end") { if (endDrag) endDrag(); }
    else if (d.type === "panel-reset") resetPlace();
    else if (d.type === "size") { const h = Number(d.h); if (Number.isFinite(h) && h > 0) { autoH = Math.min(Math.round(h), 2000); if (!size) applySize(); } }      // 기본 크기에서는 말풍선이 내용만큼만 크다 (상한·하한은 CSS)
    else if (d.type === "ask") relayAsk(d);
    else if (d.type === "ask-cancel") { const port = askPorts.get(d.id); if (port) { askPorts.delete(d.id); try { port.disconnect(); } catch (e) { /* 이미 끊김 */ } } }
    else if (d.type === "warm") send({ type: "ask-warm", videoId: VID, question: String(d.q || "").slice(0, 500) });
    else if (d.type === "slide") relaySlide(d);
    else if (d.type === "slide-view") window.SnowmateSlideViewer.open(String(d.videoId), Number(d.page));
    else if (d.type === "qna") relayQna(d);
    else if (d.type === "open-video") openVideo(d.videoId, d.sec);
    else if (d.type === "open-syllabus") openSyllabus();
  });
  document.addEventListener("keydown", (e) => {                       // 초점이 페이지에 있을 때의 Esc (강의자료 크게 보기가 열려 있으면 그것이 먼저 닫힌다)
    if (e.key !== "Escape" || !isOpen() || (window.SnowmateSlideViewer && window.SnowmateSlideViewer.isOpen())) return;
    if (frame.dataset.ready === "1") toPanel({ type: "esc" }); else close();
  });

  // 학생 화면에서, 서버가 이 강좌를 알 때만 보인다 (서버가 꺼져 있거나 자료가 하나도 없으면 눌러도 답할 수 없다)
  let known = null;
  async function start() {
    if (btn || !alive()) return;
    if (known === null) { const st = await send({ type: "course-status", course: courseId }); known = !!(st && st.ok && st.data && st.data.known); }
    if (known) mount();
  }
  // 자료 보며 묻기 (C): 크게 보기의 마스코트를 누르면 이 질문창을 열고 그 폭을 알려 준다(크게 보기가 그만큼 비킨다). 닫히면 안내를 원래대로
  function asker(on) {
    if (!btn) return 0;
    if (on) { open(); toPanel({ type: "view", on: true }); return cardBox(); }          // 열리는 애니메이션(크기 변환) 중에도 실제 자리로 잰다 (크게 보기가 그 쪽을 비운다)
    toPanel({ type: "view", on: false });
    return 0;
  }
  const apply = ({ role }) => {
    if (window.SnowmateSlideViewer) window.SnowmateSlideViewer.setAsker(role === "student" ? asker : null);
    return role === "student" ? start() : unmount();
  };
  window.SnowmateRole.get().then(apply);
  window.SnowmateRole.onChange(apply);
})();
