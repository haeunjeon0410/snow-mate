// SNOW:MATE: 영상 위 ? 버튼과 질문창 프레임을 붙이고 영상을 제어한다.
// 질문창 화면은 panel.html(확장 프로그램의 별도 프레임)이다. 플레이어가 자기 단축키(f, c, 지우기 등)로 입력칸의 키를 가로채기 때문에
// 같은 문서에 입력칸을 두면 글자를 지울 수 없다. 다른 문서(프레임) 안의 입력은 플레이어에 닿지 않는다.
// SNOWBOARD 강의 영상은 cmaker.sookmyung.ac.kr/em/<영상ID> 문서 안(iframe)에서 재생되어서, 이 스크립트를 그 문서에 직접 넣는다.
// 호스트마다 재생 시점과 제어 방법이 달라서 어댑터로 분리해 두었다 (ADR-0001).
(() => {
  const parseClock = (text) => {
    const parts = String(text || "").trim().split(":").map(Number);
    return parts.length >= 2 && parts.every((n) => Number.isFinite(n)) ? parts.reduce((a, b) => a * 60 + b, 0) : null;
  };

  const snowboard = {
    videoId: () => (location.pathname.match(/\/em\/([^/?#]+)/) || [])[1],
    // 영상 요소는 여러 개 만들어져 있다. 강의 내용은 media_files/ 아래의 영상이다: 교수님 화면이 있는 강의는 메인(main.mp4)과 보조(sub.mp4)가 같은 시간축으로 돌고,
    // 화면 녹화 강의(알고리즘 등)는 screen.mp4 하나다. 파일 이름을 main/sub로만 보면 다른 과목에서 손잡이가 영영 안 뜬다 (11/17 알고리즘 강의에서 확인).
    // 플레이어의 로딩 영상(preloader.mp4)은 media_files 밖이라 걸러진다.
    videos: () => [...document.querySelectorAll("video")].filter((v) => /\/media_files\/[^/?#]+\.(mp4|webm|m4v)/i.test(v.currentSrc || "")),
    // 사용자가 눈으로 보는 플레이어 시계를 읽는다. 없으면 영상 요소에서 읽는다.
    seconds() {
      const s = parseClock((document.querySelector(".vc-pctrl-curr-time") || {}).textContent);
      if (s != null) return s;
      const vs = this.videos();
      return vs.length ? Math.max(...vs.map((v) => v.currentTime || 0)) : 0;
    },
    playing: () => !!document.querySelector(".vc-pctrl-play-pause-btn.vc-pctrl-on-playing"),
    // 영상 요소를 직접 멈추면 플레이어 화면이 어긋나므로 플레이어의 버튼을 누른다.
    toggle: () => { const b = document.querySelector(".vc-pctrl-play-pause-btn"); if (b) b.click(); },
    seek(sec) { this.videos().forEach((v) => { v.currentTime = sec; }); },
  };
  const host = snowboard;

  // 확장을 다시 불러오면 이미 열려 있던 페이지의 옛 스크립트는 확장과 끊긴 채 타이머만 계속 돈다("Extension context invalidated").
  // 그래서 확장이 살아 있는지 확인하고, 끊겼으면 타이머를 멈춘다.
  const alive = () => { try { return !!chrome.runtime.id; } catch (e) { return false; } };
  let devOn = false;                                     // 서버가 개발 모드일 때만 로그를 보낸다
  const dlog = (msg) => { if (devOn && alive()) { try { chrome.runtime.sendMessage({ type: "dev-log", src: "content", msg: String(msg) }); } catch (e) { /* 무시 */ } } };

  // 질문창은 확장 주소(chrome-extension://)에서 불러온다. 개발 서버 주소(http://127.0.0.1)에서 불러오면 크롬이 "로컬 네트워크 접근" 권한을 막아
  // 빈 칸이 될 수 있어서(2026-11-14 확인) 기본으로 쓰지 않는다. 브라우저 자동화 도구로 화면을 확인할 때만 localStorage["snowmate-dev-panel"]="1"로 켠다.
  const DEV_PANEL = "http://127.0.0.1:8790/dev/panel/panel.html";
  const useDevPanel = () => { try { return devOn && localStorage.getItem("snowmate-dev-panel") === "1"; } catch (e) { return false; } };
  const panelUrl = () => (useDevPanel() ? `${DEV_PANEL}?t=${Date.now()}` : chrome.runtime.getURL("panel.html"));
  const panelOrigin = () => (frame && frame.dataset.origin) || "";
  let frame = null;
  let pausedByUs = false;                              // 우리가 멈춘 경우에만 닫을 때 다시 재생한다

  // 플레이어의 전체화면은 #viewer-root 요소 하나만 전체화면으로 만든다. body에 붙이면 전체화면에서 버튼과 질문창이 사라지므로
  // 전체화면 요소 안에 붙인다. 플레이어가 화면을 다시 그려 우리 요소를 지울 수 있어서 1초마다 확인한다.
  // 위치는 고정이다(버튼은 오른쪽 위, 질문창은 오른쪽 아래). 움직이는 요소는 어지럽고, 슬라이드를 가릴 때는 접으면 된다.
  const mountPoint = () => document.getElementById("viewer-root") || document.body;

  // 프레임이 다 올라오기 전에는 안의 문서가 아직 부모 페이지와 같은 출처라서, 확장 출처로 보내면 브라우저가 오류를 던진다.
  // 그래서 로드가 끝난 뒤(dataset.ready)에만 보내고, 그래도 실패하면 삼킨다.
  const toPanel = (msg) => {
    if (!frame || frame.dataset.ready !== "1" || !frame.contentWindow) { dlog(`toPanel skipped ${msg.type} (ready=${frame && frame.dataset.ready})`); return; }
    try { frame.contentWindow.postMessage({ sm: 1, ...msg }, panelOrigin()); dlog(`toPanel sent ${msg.type}`); } catch (e) { dlog(`toPanel threw ${e.message}`); }
  };
  let lastOpen = null;                                   // 질문창에 알려 줄 질문 시점과 영상 ID
  const sendOpen = () => { if (lastOpen) toPanel({ type: "open", ...lastOpen }); };

  // 손잡이(?)는 오른쪽 가장자리에 붙어 있고 위아래로만 끌어 옮길 수 있다(플레이어 버튼을 가릴 때). 질문창도 가장자리에 붙어 고정이다. 위치는 이 브라우저에만 기억한다.
  // 영상 맨 앞의 학교 인트로(별도 영상)에서는 질문할 일이 없어서 숨기고, 본 영상(media_files/의 영상)이 재생을 시작하면 바로 보인다 (facts F32).
  // 질문창이 열려 있을 때도 숨긴다.
  let mainStarted = false;
  let btnBottom = null;                                  // 화면 아래에서 손잡이까지의 거리 (위아래로만 움직인다)
  try { btnBottom = JSON.parse(localStorage.getItem("snowmate-btn") || "null"); } catch (e) { /* 기억 못 해도 된다 */ }
  if (typeof btnBottom !== "number") btnBottom = null;
  const L = window.SnowmateLayout;                                          // 자리 계산 규칙 (layout.js): 어떤 화면 크기에서도 재생 막대를 가리지 않는다
  const BTN_H = 96;
  const vp = () => ({ w: window.innerWidth, h: window.innerHeight });
  // 재생 막대 높이는 플레이어의 컨트롤 영역에서 직접 잰다 (화면 크기와 플레이어 버전에 따라 달라질 수 있어서 고정값을 쓰지 않는다).
  const bar = () => { const c = document.querySelector(".vc-pctrl-container"); return L.barHeight(vp(), c ? c.getBoundingClientRect().top : NaN); };
  const placeButton = (b) => {
    if (btnBottom == null) return;
    b.style.bottom = `${Math.min(Math.max(btnBottom, bar() + L.GAP), window.innerHeight - BTN_H - 2)}px`;
  };
  // 직접 옮기지 않았다면, 교수님 영상(오른쪽 영상)을 가리지 않는 자리로 자동으로 놓는다 (규칙은 layout.js).
  // 교수님 화면 크기와 위치는 강의마다·화면 전환마다 달라서 1초마다 다시 계산한다.
  const autoPlaceButton = (b) => {
    if (btnBottom != null) return;
    const next = `${L.buttonBottom(vp(), bar(), host.videos().map((v) => v.getBoundingClientRect()), BTN_H)}px`;
    if (b.style.bottom !== next) b.style.bottom = next;
  };
  function makeDraggable(b) {
    let start = null, moved = false;
    b.addEventListener("pointerdown", (e) => {
      start = { y: e.clientY, bottom: window.innerHeight - b.getBoundingClientRect().bottom };
      moved = false;
      b.setPointerCapture(e.pointerId);
    });
    b.addEventListener("pointermove", (e) => {
      if (!start) return;
      const dy = e.clientY - start.y;
      if (!moved && Math.abs(dy) < 5) return;             // 살짝 눌렀을 때는 클릭으로 본다
      moved = true;
      b.classList.add("dragging");
      btnBottom = start.bottom - dy;
      placeButton(b);
    });
    b.addEventListener("pointerup", () => {
      if (!start) return;
      start = null;
      b.classList.remove("dragging");
      if (moved) { try { localStorage.setItem("snowmate-btn", JSON.stringify(btnBottom)); } catch (e) { /* 무시 */ } }
      else openPanel();
    });
  }

  let role = "student";                                                      // 교수자 화면에서는 질문창이 뜨지 않는다 (role.js)
  SnowmateRole.get().then((v) => { role = v.role; ensureButton(); });
  SnowmateRole.onChange((v) => { role = v.role; ensureButton(); });

  // 재생바처럼 동작한다: 마우스가 움직이면 나타나고, AWAKE_MS 동안 가만히 있으면 (영상이 멈춰 있어도) 사라진다. 마우스가 손잡이 위에 있거나 끌고 있을 때만 계속 보인다.
  const AWAKE_MS = 3000;
  let lastMove = 0;
  const handleAwake = (b) => Date.now() - lastMove < AWAKE_MS || b.matches(":hover") || b.classList.contains("dragging");
  const wake = () => { lastMove = Date.now(); const b = document.querySelector(".snowmate-btn"); if (b) b.classList.add("awake"); };
  ["mousemove", "pointerdown", "touchstart", "keydown"].forEach((ev) => document.addEventListener(ev, wake, { capture: true, passive: true }));

  let preloaded = false;
  function ensureButton() {
    if (!document.body) return;
    if (role !== "student") {
      const gone = document.querySelector(".snowmate-btn"); if (gone) gone.remove();
      if (frame && frame.classList.contains("open")) { frame.classList.remove("open"); applySize(); if (pausedByUs && !host.playing()) host.toggle(); pausedByUs = false; }
      return;
    }
    const old = document.querySelector(".snowmate-btn");
    if (old && old.parentElement !== mountPoint()) { old.remove(); }
    let b = document.querySelector(".snowmate-btn");
    if (!b) {
      b = document.createElement("button");
      b.className = "snowmate-btn";
      b.type = "button";
      b.setAttribute("aria-label", "SNOW:MATE에게 질문하기");
      b.title = "SNOW:MATE에게 질문하기 (위아래로 끌어서 옮길 수 있어요)";
      placeButton(b);
      makeDraggable(b);
      mountPoint().appendChild(b);
    }
    const open = !!(frame && frame.classList.contains("open"));
    if (!mainStarted && host.videos().some((v) => v.currentTime > 0.1)) mainStarted = true;
    b.classList.toggle("hidden", open || !mainStarted);
    if (mainStarted && !preloaded) {                      // 손잡이가 보이면 질문창을 숨겨 둔 채 미리 올려 둔다: 누르는 순간 바로 입력할 수 있다 (글꼴 2MB와 화면 코드를 그때 읽지 않게). 영상 재생이 안정된 뒤에, 한가할 때
      preloaded = true;
      const go = () => { if (alive() && role === "student") ensureFrame(); };
      setTimeout(() => (window.requestIdleCallback ? requestIdleCallback(go, { timeout: 4000 }) : go()), 2500);
    }
    b.classList.toggle("awake", handleAwake(b));
    autoPlaceButton(b);
  }

  function ensureFrame() {
    if (frame && frame.isConnected && frame.parentElement === mountPoint()) return;
    const was = frame ? ["open"].filter((c) => frame.classList.contains(c)) : [];
    if (frame) frame.remove();
    frame = document.createElement("iframe");
    frame.className = ["snowmate-frame", ...was].join(" ");
    frame.src = panelUrl();
    frame.dataset.origin = new URL(frame.src).origin;
    frame.title = "SNOW:MATE";
    const f = frame;
    dlog(`frame created src=${frame.src.replace(/^chrome-extension:\/\/[a-z]+/, "ext:")} top=${window === window.top}`);
    f.addEventListener("load", () => { f.dataset.ready = "1"; dlog(`frame load event, open=${f.classList.contains("open")}`); if (f.classList.contains("open")) sendOpen(); });
    mountPoint().appendChild(frame);
  }

  // ---- 질문창 크기: 왼쪽·위쪽 가장자리와 왼쪽 위 모서리를 끌어서 바꾼다 (오른쪽 아래에 붙어 있어서). 크기는 이 브라우저에만 기억한다. ----
  let size = null;                                    // 사용자가 끌어서 정한 크기 (없으면 화면 크기에 맞는 기본 크기)
  try { const z = JSON.parse(localStorage.getItem("snowmate-size") || "null"); if (z && z.w > 0 && z.h > 0) size = z; } catch (e) { /* 기억 못 해도 된다 */ }
  const curSize = () => (size ? L.clampPanel(size, vp(), bar()) : L.panelDefault(vp(), bar()));
  function applySize() {
    if (!frame) return;
    const v = vp(), br = bar(), sz = curSize(), rect = L.panelRect(sz, v, br);
    frame.style.width = `${sz.w}px`; frame.style.height = `${sz.h}px`; frame.style.bottom = `${L.panelBottom(br)}px`;
    const open = frame.classList.contains("open"), left = rect.left, top = rect.top;
    const geo = { w: [left - 4, top + 14, 8, sz.h - 14], n: [left + 14, top - 4, sz.w - 14, 8], nw: [left - 4, top - 4, 18, 18] };
    document.querySelectorAll(".snowmate-grip").forEach((g) => {
      const [x, y, w, h] = geo[g.dataset.edge];
      g.style.cssText = `left:${x}px;top:${y}px;width:${w}px;height:${h}px`;
      g.classList.toggle("on", open);
    });
  }
  function ensureGrips() {
    if (document.querySelector(".snowmate-grip")) return;
    ["w", "n", "nw"].forEach((edge) => {
      const g = document.createElement("div");
      g.className = "snowmate-grip"; g.dataset.edge = edge;
      let start = null, moved = false, lastTap = 0;
      g.addEventListener("pointerdown", (e) => { const cs = curSize(); start = { x: e.clientX, y: e.clientY, w: cs.w, h: cs.h }; moved = false; g.setPointerCapture(e.pointerId); if (frame) frame.style.pointerEvents = "none"; e.preventDefault(); });
      g.addEventListener("pointermove", (e) => {
        if (!start) return;
        if (Math.abs(e.clientX - start.x) + Math.abs(e.clientY - start.y) > 3) moved = true;
        size = { ...(size || curSize()) };
        if (edge !== "n") size.w = start.w - (e.clientX - start.x);
        if (edge !== "w") size.h = start.h - (e.clientY - start.y);
        applySize();
      });
      const end = () => {
        if (!start) return;
        start = null;
        if (frame) frame.style.pointerEvents = "";
        // 가장자리나 모서리를 빠르게 두 번 누르면 기본 크기로 돌아간다 (끌지 않고 누르기만 한 두 번)
        if (!moved) {
          const now = Date.now();
          if (now - lastTap < 400) { size = null; lastTap = 0; applySize(); try { localStorage.removeItem("snowmate-size"); } catch (e) { /* 무시 */ } return; }
          lastTap = now;
          return;
        }
        try { localStorage.setItem("snowmate-size", JSON.stringify(curSize())); } catch (e) { /* 무시 */ }
      };
      g.addEventListener("pointerup", end); g.addEventListener("pointercancel", end);
      mountPoint().appendChild(g);
    });
  }

  function openPanel() {
    if (host.playing()) { host.toggle(); pausedByUs = true; }   // 플레이어의 멈춤 버튼을 눌러 화면과 영상이 같이 멈춘다
    const askedAt = host.seconds();
    ensureFrame();
    frame.classList.add("open");
    ensureGrips();
    applySize();
    lastOpen = { askedAt, videoId: host.videoId(), lectureReady };
    ensureButton();
    sendOpen();                                          // 프레임이 아직 올라오는 중이면 load에서 다시 보낸다
    askLecture().then((s) => { lectureReady = isReady(s); if (lastOpen) { lastOpen.lectureReady = lectureReady; sendOpen(); } });   // 교수님 설명이 준비됐는지 다시 확인해 첫 화면에 알린다
  }

  function seekTo(sec) {
    host.seek(sec);
    pausedByUs = false;
    if (!host.playing()) host.toggle();
    // 먼 시점은 영상 자료를 새로 받아야 해서 플레이어 시계가 바뀌기까지 0.2~1초 이상 걸린다(실제 플레이어에서 0.2~0.8초 확인). 0.9초만 보면 가는 중인데도 못 간다고 알리므로
    // 도착할 때까지 기다리고, 재생을 막 시작한 직후에는 첫 이동이 무시될 수 있어 2.5초 뒤에 한 번 더 시도한다. 7초가 지나도 못 가면 그때 알린다.
    const t0 = Date.now();
    let retried = false;
    const check = () => {
      if (!alive() || Math.abs(host.seconds() - sec) <= 5) return;
      const waited = Date.now() - t0;
      if (!retried && waited >= 2500) { retried = true; host.seek(sec); }
      if (waited >= 7000) { toPanel({ type: "notice", text: "그 시점으로 이동하지 못했어요. 직접 이동해 주세요." }); return; }
      setTimeout(check, 400);
    };
    setTimeout(check, 400);
  }

  // 질문창의 질문을 background로 넘기고(포트), 서버의 조각 답을 그대로 질문창에 돌려준다.
  function relayAsk(d) {
    const reply = (event, data) => toPanel({ type: "ask-event", id: d.id, event, data });
    let port, finished = false;
    try { port = chrome.runtime.connect({ name: "ask-stream" }); } catch (e) { return reply("error", { status: 0, error: "" }); }
    port.onMessage.addListener(({ event, data }) => {
      reply(event, data);
      if (event === "done" || event === "error") { finished = true; port.disconnect(); }
    });
    port.onDisconnect.addListener(() => { if (!finished) reply("error", { status: 0, error: "" }); });
    port.postMessage(d.payload);
  }

  // 근거 쪽 화면: 서버의 이미지를 background가 받아 data 주소로 돌려준다 (질문창은 서버를 직접 부르지 않는다).
  function relaySlide(d) {
    const reply = (event, data) => toPanel({ type: "ask-event", id: d.id, event, data });
    try {
      chrome.runtime.sendMessage({ type: "slide", videoId: d.videoId, page: d.page }, (res) => {
        if (chrome.runtime.lastError || !res || !res.ok) return reply("error", {});
        reply("done", { url: res.url });
      });
    } catch (e) { reply("error", {}); }
  }

  // 강의자료 크게 보기: 질문창의 쪽 화면을 누르면 영상 위에 크게 띄우고, PDF 뷰어처럼 이전·다음 쪽으로 넘긴다 (단추, 방향키, Esc).
  const slideCache = new Map(), SLIDE_CACHE_MAX = 12;
  const getSlide = (videoId, page) => new Promise((resolve) => {
    const k = `${videoId}/${page}`;
    if (slideCache.has(k)) { const u = slideCache.get(k); slideCache.delete(k); slideCache.set(k, u); return resolve(u); }            // 쓴 것은 맨 뒤로
    try {
      chrome.runtime.sendMessage({ type: "slide", videoId, page }, (res) => {
        const u = !chrome.runtime.lastError && res && res.ok ? res.url : null;
        if (u) { slideCache.set(k, u); while (slideCache.size > SLIDE_CACHE_MAX) slideCache.delete(slideCache.keys().next().value); }          // 쪽 이미지는 크므로 최근 것만 둔다
        resolve(u);
      });
    } catch (e) { resolve(null); }
  });
  const getPageCount = (videoId) => new Promise((resolve) => {
    try { chrome.runtime.sendMessage({ type: "slide-count", videoId }, (res) => resolve(!chrome.runtime.lastError && res && res.ok ? res.pages : 0)); } catch (e) { resolve(0); }
  });
  let viewer = null;
  function closeViewer() {
    if (!viewer) return;
    document.removeEventListener("keydown", viewer.onKey, true);
    viewer.root.remove(); viewer = null;
  }
  async function openViewer(videoId, page) {
    closeViewer();
    const make = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
    const root = make("div", "snowmate-viewer"); root.setAttribute("role", "dialog"); root.setAttribute("aria-label", "강의자료");
    const bar = make("div", "sv-bar"), title = make("span", "sv-title"), x = make("button", "sv-close", "×"); x.type = "button"; x.setAttribute("aria-label", "닫기");
    bar.append(title, x);
    const stage = make("div", "sv-stage"), prev = make("button", "sv-nav", "‹"), next = make("button", "sv-nav", "›"), img = make("img", "sv-img");
    prev.type = next.type = "button"; prev.setAttribute("aria-label", "이전 쪽"); next.setAttribute("aria-label", "다음 쪽"); img.alt = "";
    stage.append(prev, img, next);
    root.append(bar, stage);
    let total = 0, cur = page, token = 0;
    const show = async (p) => {
      const mine = ++token;
      cur = Math.min(Math.max(1, p), total || p);
      title.textContent = total ? `강의자료 ${cur} / ${total}쪽` : `강의자료 ${cur}쪽`;
      prev.disabled = cur <= 1; next.disabled = !!total && cur >= total;
      img.classList.add("loading");
      const url = await getSlide(videoId, cur);
      if (!viewer || viewer.root !== root || mine !== token) return;
      if (url) { img.src = url; img.classList.remove("loading"); } else { img.removeAttribute("src"); title.textContent += " (화면을 불러오지 못했어요)"; }
      if (!prev.disabled) getSlide(videoId, cur - 1);                // 이웃 쪽을 미리 받아 둔다
      if (!next.disabled) getSlide(videoId, cur + 1);
    };
    const go = (d) => { if ((d < 0 && !prev.disabled) || (d > 0 && !next.disabled)) show(cur + d); };
    const onKey = (e) => {
      if (e.key === "Escape") closeViewer();
      else if (e.key === "ArrowLeft" || e.key === "PageUp") go(-1);
      else if (e.key === "ArrowRight" || e.key === "PageDown") go(1);
      else return;
      e.preventDefault(); e.stopPropagation();                      // 플레이어의 단축키가 같이 반응하지 않게
    };
    prev.addEventListener("click", () => go(-1)); next.addEventListener("click", () => go(1)); x.addEventListener("click", closeViewer);
    root.addEventListener("click", (e) => { if (e.target === root || e.target === stage) closeViewer(); });
    document.addEventListener("keydown", onKey, true);
    viewer = { root, onKey };
    mountPoint().appendChild(root);
    root.tabIndex = -1; root.focus({ preventScroll: true });          // 질문창(iframe)에서 눌렀으므로 키보드 초점을 이쪽으로 가져와야 방향키·Esc가 듣는다
    show(page);
    total = await getPageCount(videoId);
    if (viewer && viewer.root === root) show(cur);
  }

  // Q&A에 질문 남기기: 질문을 background에 넘기면 Q&A 글쓰기 화면이 새 탭으로 열리고 질문이 채워진다 (등록은 학생이 누른다).
  function relayQna(d) {
    const reply = (event, data) => toPanel({ type: "ask-event", id: d.id, event, data });
    try {
      chrome.runtime.sendMessage({ type: "qna", draft: { videoId: d.videoId, t: d.t, question: d.question } }, (res) => {
        if (chrome.runtime.lastError || !res || !res.ok) return reply("error", {});
        reply("done", {});
      });
    } catch (e) { reply("error", {}); }
  }

  window.addEventListener("resize", () => { const b = document.querySelector(".snowmate-btn"); if (b) placeButton(b); applySize(); });

  window.addEventListener("message", (e) => {
    if (!frame || e.source !== frame.contentWindow || e.origin !== panelOrigin() || !e.data || e.data.sm !== 1) return;
    const d = e.data;
    if (d.type === "dlog") dlog(`panel: ${d.msg}`);
    else if (d.type === "ask") relayAsk(d);
    else if (d.type === "warm" && typeof d.q === "string" && typeof d.videoId === "string") { try { chrome.runtime.sendMessage({ type: "ask-warm", videoId: d.videoId, question: d.q }); } catch (e) {} }
    else if (d.type === "qna") relayQna(d);
    else if (d.type === "slide") relaySlide(d);
    else if (d.type === "slide-view" && Number.isInteger(d.page) && d.page >= 1 && typeof d.videoId === "string") openViewer(d.videoId, d.page);
    else if (d.type === "close") {
      frame.classList.remove("open");
      applySize();
      ensureButton();
      if (pausedByUs && !host.playing()) host.toggle();   // 보던 중에 눌렀다면 이어서 재생
      pausedByUs = false;
    } else if (d.type === "seek" && Number.isFinite(d.sec)) {
      seekTo(d.sec);
    }
  });

  // ---- 교수님 설명이 준비된 영상이면 마스코트가 한 번 인사한다 (spec 4) ----
  // 본 영상이 시작되면 웃는 마스코트와 "교수님 설명 반영됨" 한 줄이 잠깐 나타났다 사라진다 (과한 연출 없이).
  // 시연 중에는 임시 진행(simulated)을 실제 준비처럼 보이지 않게, 개발 모드가 아니면 임시 준비에서는 인사하지 않는다.
  const askLecture = () => new Promise((resolve) => {
    const id = host.videoId();
    if (!id || !alive()) return resolve(null);
    try {
      chrome.runtime.sendMessage({ type: "api", path: `/lecture/${id}/status`, method: "GET" }, (res) => resolve(chrome.runtime.lastError || !res || !res.ok ? null : res.data));
    } catch (e) { resolve(null); }
  });
  const isReady = (s) => !!(s && s.state === "ready" && (!s.simulated || devOn));
  let lectureReady = false, helloAsked = false;

  function showHello() {
    document.querySelectorAll(".snowmate-hello").forEach((e) => e.remove());
    const make = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
    const root = make("div", "snowmate-hello"); root.setAttribute("role", "status");
    const img = make("img", "sm-mascot"); img.alt = ""; img.draggable = false;
    img.addEventListener("error", () => { img.src = chrome.runtime.getURL("img/mascot.png"); }, { once: true });   // 전용 그림이 없으면 기본 마스코트
    img.src = chrome.runtime.getURL("img/mascot-done.png");
    root.style.bottom = `${L.helloBottom(bar())}px`;                 // 재생 막대 위
    root.append(make("div", "sm-chip", "교수님 설명 반영됨"), img);
    mountPoint().appendChild(root);
    setTimeout(() => { root.classList.add("out"); setTimeout(() => root.remove(), 350); }, 4500);
  }

  async function maybeHello() {
    if (helloAsked || role !== "student" || !mainStarted) return;
    helloAsked = true;
    const s = await askLecture();
    lectureReady = isReady(s);
    if (!lectureReady) return;
    const key = `snowmate-hello-${host.videoId()}`;
    if (!devOn) { try { if (sessionStorage.getItem(key)) return; sessionStorage.setItem(key, "1"); } catch (e) { /* 기억 못 해도 된다 */ } }       // 같은 영상에서는 브라우저를 켜는 동안 한 번만 (개발 중에는 매번)
    showHello();
  }

  // 개발 중에는 확장 파일이 바뀌면 확장과 이 페이지를 자동으로 새로고침한다 (서버가 SNOWMATE_DEV=1일 때만 켜지고, 아니면 아무것도 하지 않는다).
  // 서버가 꺼져 있으면 점점 드물게 묻는다(2초 → 최대 30초): 모든 영상 페이지가 꺼진 서버를 2초마다 두드리지 않게.
  let devVersion = null, devDelay = 2000, devTimer = 0;
  const devPoll = () => {
    if (!alive()) return;
    try {
      chrome.runtime.sendMessage({ type: "dev-version" }, (res) => {
        if (chrome.runtime.lastError || !res) { devDelay = Math.min(devDelay * 2, 30000); devTimer = setTimeout(devPoll, devDelay); return; }          // 서버가 꺼져 있다
        if (!res.dev) return;                                          // 개발 모드가 아니면(제출용 서버) 더 묻지 않는다
        devOn = true; devDelay = 2000;
        if (devVersion === null) devVersion = res.v;
        else if (res.v !== devVersion) {
          chrome.runtime.sendMessage({ type: "dev-reload" });          // 확장을 다시 불러오고
          setTimeout(() => location.reload(), 1000);                    // 새 코드가 들어오도록 페이지도 새로고침한다
          return;
        }
        devTimer = setTimeout(devPoll, devDelay);
      });
    } catch (e) { /* 확장이 이미 다시 불러와졌다면 이 스크립트는 끝낸다 */ }
  };
  devTimer = setTimeout(devPoll, devDelay);

  ensureButton();
  new MutationObserver(ensureButton).observe(document.documentElement, { childList: true, subtree: false });
  const ensureTimer = setInterval(() => {
    if (!alive()) { clearInterval(ensureTimer); return; }
    ensureButton();
    maybeHello();
    if (frame && frame.classList.contains("open")) { ensureFrame(); ensureGrips(); applySize(); }
  }, 1000);
})();
