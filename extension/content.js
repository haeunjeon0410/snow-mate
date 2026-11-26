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
  let frame = null;
  let pausedByUs = false;                              // 우리가 멈춘 경우에만 닫을 때 다시 재생한다
  let ignorePauseUntil = 0, ownSeekUntil = 0;           // 학생이 질문창에서 누른 이동·멈춤은 「다시 본 구간」 집계에 넣지 않는다 (R17)

  // 플레이어의 전체화면은 #viewer-root 요소 하나만 전체화면으로 만든다. body에 붙이면 전체화면에서 버튼과 질문창이 사라지므로
  // 전체화면 요소 안에 붙인다. 플레이어가 화면을 다시 그려 우리 요소를 지울 수 있어서 1초마다 확인한다.
  // 위치는 고정이다(버튼은 오른쪽 위, 질문창은 오른쪽 아래). 움직이는 요소는 어지럽고, 슬라이드를 가릴 때는 접으면 된다.
  const mountPoint = () => document.getElementById("viewer-root") || document.body;

  // 프레임이 다 올라오기 전에는 안의 문서가 아직 부모 페이지와 같은 출처라서, 확장 출처로 보내면 브라우저가 오류를 던진다.
  // 그래서 로드가 끝난 뒤(dataset.ready)에만 보내고, 그래도 실패하면 삼킨다.
  const toFrame = (fr, msg) => {
    if (!fr || fr.dataset.ready !== "1" || !fr.contentWindow) { if (msg.type !== "time") dlog(`toFrame skipped ${msg.type} (ready=${fr && fr.dataset.ready})`); return; }
    try { fr.contentWindow.postMessage({ sm: 1, ...msg }, fr.dataset.origin); if (msg.type !== "time") dlog(`toFrame sent ${msg.type}`); } catch (e) { dlog(`toFrame threw ${e.message}`); }      // 1초마다 가는 시점은 개발 로그에 남기지 않는다
  };
  const toPanel = (msg) => toFrame(frame, msg);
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
    b.addEventListener("click", (e) => { if (e.detail === 0) openPanel(); });          // 키보드(Tab → Enter·Space)로도 연다: 마우스는 아래 pointerup이 연다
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
      if (toolsOpen()) closeTools(true);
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
      b.title = "SNOW:MATE에게 질문하기";
      placeButton(b);
      makeDraggable(b);
      mountPoint().appendChild(b);
    }
    const open = panelOpen() || toolsOpen();
    if (!mainStarted && host.videos().some((v) => v.currentTime > 0.1)) mainStarted = true;
    b.classList.toggle("hidden", open || !mainStarted);
    if (mainStarted && !preloaded) {                      // 손잡이가 보이면 질문창을 숨겨 둔 채 미리 올려 둔다: 누르는 순간 바로 입력할 수 있다 (글꼴 2MB와 화면 코드를 그때 읽지 않게). 영상 재생이 안정된 뒤에, 한가할 때
      preloaded = true;
      const go = () => { if (alive() && role === "student") { ensureFrame(); ensureTools(); } };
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
    frame.allow = "clipboard-write";                      // 질문창의 「질문 복사」(Q&A 주소를 모를 때)가 막히지 않게
    const f = frame;
    dlog(`frame created src=${frame.src.replace(/^chrome-extension:\/\/[a-z]+/, "ext:")} top=${window === window.top}`);
    f.addEventListener("load", () => { f.dataset.ready = "1"; dlog(`frame load event, open=${f.classList.contains("open")}`); if (f.classList.contains("open")) { sendOpen(); if (viewer && viewer.asking) toPanel({ type: "view", on: true }); } });          // 크게 보기 옆에서 여는 중이었으면 안내도 (C)
    mountPoint().appendChild(frame);
  }

  // ---- 질문창 크기: 왼쪽·위쪽 가장자리와 왼쪽 위 모서리를 끌어서 바꾼다 (오른쪽 아래에 붙어 있어서). 크기는 이 브라우저에만 기억한다. ----
  let size = null;                                    // 사용자가 끌어서 정한 크기 (없으면 화면 크기에 맞는 기본 크기)
  try { const z = JSON.parse(localStorage.getItem("snowmate-size") || "null"); if (z && z.w > 0 && z.h > 0) size = z; } catch (e) { /* 기억 못 해도 된다 */ }
  const curSize = () => (size ? L.clampPanel(size, vp(), bar()) : L.panelDefault(vp(), bar()));
  // 자리: 머리글을 끌어 옮기면 그 왼쪽 위({x, y})를 기억한다 (없으면 오른쪽 아래, 막대 위). 화면 밖으로는 나가지 않는다.
  let pos = null;
  try { const z = JSON.parse(localStorage.getItem("snowmate-pos") || "null"); if (z && Number.isFinite(z.x) && Number.isFinite(z.y)) pos = z; } catch (e) { /* 기억 못 해도 된다 */ }
  const curPos = (sz, v, br) => (pos ? { left: Math.round(Math.max(0, Math.min(pos.x, v.w - sz.w))), top: Math.round(Math.max(0, Math.min(pos.y, v.h - L.panelBottom(br) - sz.h))) } : L.panelRect(sz, v, br));
  function applySize() {
    if (!frame) return;
    const v = vp(), br = bar(), sz = curSize(), rect = curPos(sz, v, br);
    frame.style.width = `${sz.w}px`; frame.style.height = `${sz.h}px`;
    if (pos) Object.assign(frame.style, { left: `${rect.left}px`, top: `${rect.top}px`, right: "auto", bottom: "auto" });
    else { frame.style.removeProperty("left"); frame.style.removeProperty("top"); frame.style.removeProperty("right"); frame.style.bottom = `${L.panelBottom(br)}px`; }
    frame.classList.toggle("moved", !!pos);
    const open = frame.classList.contains("open"), left = rect.left, top = rect.top;
    followViewer(left, left + sz.w);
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
      g.addEventListener("pointerdown", (e) => { const cs = curSize(), r0 = frame ? frame.getBoundingClientRect() : { left: 0, top: 0 }; start = { x: e.clientX, y: e.clientY, w: cs.w, h: cs.h, left: r0.left, top: r0.top }; moved = false; g.setPointerCapture(e.pointerId); if (frame) frame.style.pointerEvents = "none"; e.preventDefault(); });
      g.addEventListener("pointermove", (e) => {
        if (!start) return;
        if (Math.abs(e.clientX - start.x) + Math.abs(e.clientY - start.y) > 3) moved = true;
        size = { ...(size || curSize()) };
        if (edge !== "n") size.w = start.w - (e.clientX - start.x);
        if (edge !== "w") size.h = start.h - (e.clientY - start.y);
        if (pos) { const z = curSize(); pos = { x: start.left + start.w - z.w, y: start.top + start.h - z.h }; }          // 옮긴 자리에서는 오른쪽 아래를 그대로 두고 왼쪽 위로 키운다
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
        try { localStorage.setItem("snowmate-size", JSON.stringify(curSize())); if (pos) localStorage.setItem("snowmate-pos", JSON.stringify(pos)); } catch (e) { /* 무시 */ }
      };
      g.addEventListener("pointerup", end); g.addEventListener("pointercancel", end);
      mountPoint().appendChild(g);
    });
  }

  // 머리글을 끌어 옮긴다 (질문창 안에서 알려 준 좌표). 끄는 동안은 화면 전체의 투명한 막이 움직임을 받는다.
  let endPanelDrag = null;
  function startPanelDrag(px, py) {
    if (endPanelDrag) endPanelDrag();
    if (!frame) return;
    const r0 = frame.getBoundingClientRect(), shield = document.createElement("div");
    shield.className = "snowmate-shield"; mountPoint().appendChild(shield);
    const move = (e) => { pos = { x: r0.left + (e.clientX - px), y: r0.top + (e.clientY - py) }; applySize(); };
    const end = () => {
      shield.removeEventListener("pointermove", move); shield.removeEventListener("pointerup", end); shield.removeEventListener("pointercancel", end);
      shield.remove(); endPanelDrag = null;
      if (pos) { const r = frame.getBoundingClientRect(); pos = { x: Math.round(r.left), y: Math.round(r.top) }; try { localStorage.setItem("snowmate-pos", JSON.stringify(pos)); } catch (e) { /* 무시 */ } }
    };
    endPanelDrag = end;
    shield.addEventListener("pointermove", move); shield.addEventListener("pointerup", end); shield.addEventListener("pointercancel", end);
  }
  function resetPanel() { pos = null; size = null; try { localStorage.removeItem("snowmate-pos"); localStorage.removeItem("snowmate-size"); } catch (e) { /* 무시 */ } applySize(); }
  // 크게 보기 옆에서 물을 때: 크게 보기는 질문창이 있는 쪽을 비운다 (질문창을 옮기거나 크기를 바꾸면 따라간다)
  function followViewer(left, right) {
    if (!viewer || !viewer.asking) return;
    const vw = window.innerWidth, st = viewer.root.style;
    if ((left + right) / 2 >= vw / 2) { st.left = ""; st.right = `${Math.max(0, Math.round(vw - left + 12))}px`; }
    else { st.right = ""; st.left = `${Math.round(right + 12)}px`; }
  }
  const unbeside = () => { if (viewer && viewer.asking) { viewer.asking = false; viewer.root.classList.remove("beside"); viewer.root.style.right = ""; viewer.root.style.left = ""; } };

  let sheetReq = null;                                                              // 질문창을 열면서 얹을 시트 (돌아보기 말풍선을 눌렀을 때)
  function openPanel() {
    closeTools(false);
    ignorePauseUntil = Date.now() + 1500;                       // 우리가 멈춘 것은 「일시정지」 신호로 세지 않는다
    if (host.playing()) { host.toggle(); pausedByUs = true; }   // 플레이어의 멈춤 버튼을 눌러 화면과 영상이 같이 멈춘다
    const askedAt = host.seconds();
    ensureFrame();
    frame.classList.add("open");
    ensureGrips();
    applySize();
    lastOpen = { askedAt, videoId: host.videoId(), lectureReady, sheet: sheetReq, own: ownSups };
    sheetReq = null;
    ensureButton();
    sendOpen();                                          // 프레임이 아직 올라오는 중이면 load에서 다시 보낸다
    askLecture().then((s) => { lectureReady = isReady(s); if (lastOpen) { lastOpen.lectureReady = lectureReady; sendOpen(); } });   // 교수님 설명이 준비됐는지 다시 확인해 첫 화면에 알린다
  }

  function closePanel() {
    if (!frame) return;
    unbeside();          // 크게 보기가 비켜 둔 자리를 되돌린다
    frame.classList.remove("open");
    applySize();
    ensureButton();
    try { window.focus(); } catch (e) { /* 무시 */ }
    if (pausedByUs && !host.playing()) host.toggle();   // 보던 중에 눌렀다면 이어서 재생
    pausedByUs = false;
  }

  let seekGen = 0;
  function seekTo(sec) {
    const gen = ++seekGen;                                                         // 새 이동이 오면 이전 이동의 재시도는 멈춘다 (칩 두 개를 연달아 누르면 서로 되돌렸다)
    ownSeekUntil = Date.now() + 2500; ignorePauseUntil = Date.now() + 1500;       // 학생이 누른 이동은 「다시 본 구간」으로 세지 않는다
    host.seek(sec);
    pausedByUs = false;
    if (!host.playing()) host.toggle();
    // 먼 시점은 영상 자료를 새로 받아야 해서 플레이어 시계가 바뀌기까지 0.2~1초 이상 걸린다(실제 플레이어에서 0.2~0.8초 확인). 0.9초만 보면 가는 중인데도 못 간다고 알리므로
    // 도착할 때까지 기다리고, 재생을 막 시작한 직후에는 첫 이동이 무시될 수 있어 2.5초 뒤에 한 번 더 시도한다. 7초가 지나도 못 가면 그때 알린다.
    const t0 = Date.now();
    let retried = false;
    const check = () => {
      if (!alive() || gen !== seekGen || Math.abs(host.seconds() - sec) <= 5) return;
      const waited = Date.now() - t0;
      if (!retried && waited >= 2500) { retried = true; host.seek(sec); }
      if (waited >= 7000) { toPanel({ type: "notice", text: "그 시점으로 이동하지 못했습니다. 직접 이동해 주세요." }); return; }
      setTimeout(check, 400);
    };
    setTimeout(check, 400);
  }

  // ---- 학습 도구 화면 (tools.html): 말한 내용 검색, 영상이 끝난 뒤의 단원 정리 ----
  // 질문창은 질문만 한다. 이 화면들은 손잡이 위의 단추나 영상 끝 화면에서 영상 위에 따로 뜬다 (재생 막대는 가리지 않는다).
  let tools = null, toolsMsg = null;
  const toolsOpen = () => !!(tools && tools.classList.contains("open"));
  const panelOpen = () => !!(frame && frame.classList.contains("open"));
  const toolsUrl = () => (useDevPanel() ? `http://127.0.0.1:8790/dev/panel/tools.html?t=${Date.now()}` : chrome.runtime.getURL("tools.html"));
  const sendToolsOpen = () => { if (toolsMsg) toFrame(tools, { type: "open", ...toolsMsg }); };
  // 단원 정리는 질문창처럼 크기를 바꾸고 옮길 수 있는 창이다: 처음에는 내용만큼(가운데 위쪽), 끌어서 바꾸면 그 자리와 크기를 이 브라우저에 기억한다.
  let toolsRect = null;
  const FULL_W = 1000, FULL_H = 660;                   // 단원 정리 창의 기본 크기: 챕터 카드가 두 줄로 놓이는 폭 (피드백 3차). 화면이 작으면 화면 안으로 줄고, 내용이 늘거나 줄어도 바뀌지 않는다 (넘치면 창 안에서 스크롤)
  try { const z = JSON.parse(localStorage.getItem("snowmate-tools-rect") || "null"); if (z && z.w > 0 && z.h > 0) toolsRect = z; } catch (e) { /* 기억 못 해도 된다 */ }
  const T_MIN = { w: 320, h: 200 }, T_EDGE = 8;
  function toolsGeom() {
    const v = vp(), br = bar(), maxW = v.w - 2 * T_EDGE, maxH = v.h - br - 2 * T_EDGE;
    const w = Math.round(Math.min(Math.max(toolsRect ? toolsRect.w : FULL_W, Math.min(T_MIN.w, maxW)), maxW));
    const h = Math.round(Math.min(Math.max(toolsRect ? toolsRect.h : FULL_H, Math.min(T_MIN.h, maxH)), maxH));
    const x = Math.round(Math.min(Math.max(toolsRect ? toolsRect.x : (v.w - w) / 2, T_EDGE), Math.max(T_EDGE, v.w - w - T_EDGE)));
    const y = Math.round(Math.min(Math.max(toolsRect ? toolsRect.y : T_EDGE + 4, T_EDGE), Math.max(T_EDGE, v.h - br - h - T_EDGE)));
    return { x, y, w, h };
  }
  const applyToolsSize = () => {
    if (!tools) return;
    tools.style.setProperty("--sm-bar", `${bar() + 8}px`);
    const full = !tools.classList.contains("side") && !tools.classList.contains("corner");
    if (full) {
      const g = toolsGeom();
      Object.assign(tools.style, { left: `${g.x}px`, top: `${g.y}px`, width: `${g.w}px`, height: `${g.h}px`, right: "auto" });
    } else {
      ["left", "top", "width", "height", "right"].forEach((k) => tools.style.removeProperty(k));
      if (!tools.classList.contains("corner")) tools.style.height = `calc(100% - ${bar()}px)`;           // 옆 패널은 CSS가 폭을 정하고 높이는 막대까지
    }
    placeToolsGrips(full && tools.classList.contains("open"));
  };
  let endToolsDrag = null;
  function startToolsDrag(px, py) {
    if (endToolsDrag) endToolsDrag();
    const g0 = toolsGeom(), shield = document.createElement("div");
    shield.className = "snowmate-shield"; mountPoint().appendChild(shield);
    const move = (e) => { toolsRect = { ...g0, x: g0.x + (e.clientX - px), y: g0.y + (e.clientY - py) }; applyToolsSize(); };
    const end = () => {
      shield.removeEventListener("pointermove", move); shield.removeEventListener("pointerup", end); shield.removeEventListener("pointercancel", end);
      shield.remove(); endToolsDrag = null; if (toolsRect) { toolsRect = toolsGeom(); saveToolsRect(); }
    };
    endToolsDrag = end;
    shield.addEventListener("pointermove", move); shield.addEventListener("pointerup", end); shield.addEventListener("pointercancel", end);
  }
  const saveToolsRect = () => { try { localStorage.setItem("snowmate-tools-rect", JSON.stringify(toolsRect)); } catch (e) { /* 무시 */ } };
  const GRIP_EDGES = ["n", "s", "e", "w", "ne", "nw", "se", "sw"];
  function placeToolsGrips(on) {
    let grips = document.querySelectorAll(".snowmate-tgrip");
    if (on && !grips.length) {
      GRIP_EDGES.forEach((edge) => {
        const g = document.createElement("div");
        g.className = "snowmate-tgrip"; g.dataset.edge = edge;
        let start = null, moved = false, lastTap = 0;
        g.addEventListener("pointerdown", (e) => { start = { x: e.clientX, y: e.clientY, r: toolsGeom() }; moved = false; g.setPointerCapture(e.pointerId); if (tools) tools.style.pointerEvents = "none"; e.preventDefault(); });
        g.addEventListener("pointermove", (e) => {
          if (!start) return;
          const dx = e.clientX - start.x, dy = e.clientY - start.y;
          if (Math.abs(dx) + Math.abs(dy) > 3) moved = true;
          let { x, y, w, h } = start.r;
          if (edge.includes("e")) w = start.r.w + dx;
          if (edge.includes("s")) h = start.r.h + dy;
          if (edge.includes("w")) { w = start.r.w - dx; x = start.r.x + dx; }
          if (edge.includes("n")) { h = start.r.h - dy; y = start.r.y + dy; }
          if (w < T_MIN.w) { if (edge.includes("w")) x -= T_MIN.w - w; w = T_MIN.w; }
          if (h < T_MIN.h) { if (edge.includes("n")) y -= T_MIN.h - h; h = T_MIN.h; }
          toolsRect = { x, y, w, h }; applyToolsSize();
        });
        const end = () => {
          if (!start) return;
          start = null; if (tools) tools.style.pointerEvents = "";
          if (!moved) {                                                             // 가장자리를 빠르게 두 번 누르면 기본 자리와 크기로 돌아간다
            const now = Date.now();
            if (now - lastTap < 400) { toolsRect = null; lastTap = 0; try { localStorage.removeItem("snowmate-tools-rect"); } catch (e) { /* 무시 */ } applyToolsSize(); return; }
            lastTap = now; return;
          }
          toolsRect = toolsGeom(); saveToolsRect();
        };
        g.addEventListener("pointerup", end); g.addEventListener("pointercancel", end);
        mountPoint().appendChild(g);
      });
      grips = document.querySelectorAll(".snowmate-tgrip");
    }
    const g0 = toolsGeom(), T = 8;
    const geo = { n: [g0.x + T, g0.y - T / 2, g0.w - 2 * T, T], s: [g0.x + T, g0.y + g0.h - T / 2, g0.w - 2 * T, T], w: [g0.x - T / 2, g0.y + T, T, g0.h - 2 * T], e: [g0.x + g0.w - T / 2, g0.y + T, T, g0.h - 2 * T],
      nw: [g0.x - T / 2, g0.y - T / 2, 2 * T, 2 * T], ne: [g0.x + g0.w - 1.5 * T, g0.y - T / 2, 2 * T, 2 * T], sw: [g0.x - T / 2, g0.y + g0.h - 1.5 * T, 2 * T, 2 * T], se: [g0.x + g0.w - 1.5 * T, g0.y + g0.h - 1.5 * T, 2 * T, 2 * T] };
    grips.forEach((g) => { const [x, y, w, h] = geo[g.dataset.edge]; g.style.cssText = `left:${x}px;top:${y}px;width:${w}px;height:${h}px`; g.classList.toggle("on", on); });
  }
  function ensureTools() {
    if (tools && tools.isConnected && tools.parentElement === mountPoint()) return;
    const was = toolsOpen();
    if (tools) tools.remove();
    tools = document.createElement("iframe");
    tools.className = "snowmate-tools" + (was ? " open" : "");
    tools.src = toolsUrl();
    tools.dataset.origin = new URL(tools.src).origin;
    tools.title = "SNOW:MATE";
    const t = tools;
    t.addEventListener("load", () => { t.dataset.ready = "1"; if (t.classList.contains("open")) sendToolsOpen(); });
    mountPoint().appendChild(tools);
    applyToolsSize();
  }
  const setToolsLayout = (l) => { if (!tools) return; tools.classList.toggle("side", l === "side"); tools.classList.toggle("corner", l === "corner"); };
  function openTools(mode, view) {
    if (panelOpen()) { frame.classList.remove("open"); applySize(); }                // 질문창과 겹치지 않게 (멈춘 영상은 그대로 둔다)
    ignorePauseUntil = Date.now() + 1500;
    ensureTools();
    setToolsLayout(mode === "search" ? "side" : (mode === "end" && !view) || mode === "start" ? "corner" : "full");           // 검색: 영상을 멈추지 않고 오른쪽에 붙는 패널 (유튜브의 챕터 패널처럼). 단원 정리는 가운데 큰 화면
    tools.classList.add("open");
    applyToolsSize();
    toolsMsg = { mode, view: view || null, videoId: host.videoId(), sec: host.seconds() };
    ensureButton();
    sendToolsOpen();
    const corner = (mode === "end" && !view) || mode === "start";                    // 구석의 제안 말풍선은 저절로 뜬다: 키보드(스페이스로 멈춤 등)를 플레이어에서 빼앗지 않는다
    if (!corner) { try { tools.contentWindow.focus(); } catch (e) { /* 아직 올라오는 중이면 로드가 끝난 뒤 Esc는 부모에서 받는다 */ } }
  }
  const toggleTools = (mode) => { if (toolsOpen() && toolsMsg && toolsMsg.mode === mode) closeTools(true); else openTools(mode); };      // 같은 단추를 한 번 더 누르면 닫힌다
  document.addEventListener("keydown", (e) => {                                   // 초점이 아직 부모 페이지에 있을 때의 Esc (강의자료 크게 보기가 열려 있으면 그것만 닫는다)
    if (e.key !== "Escape" || viewer) return;
    if (toolsOpen()) { closeTools(true); e.stopPropagation(); }
    else if (panelOpen()) { if (frame.dataset.ready === "1") toFrame(frame, { type: "esc" }); else closePanel(); e.stopPropagation(); }      // 질문창은 시트가 열려 있으면 시트부터 닫으므로 판단을 질문창에 맡긴다
  }, true);
  function closeTools(resume) {
    if (!toolsOpen()) return;
    if (resume && toolsMsg && toolsMsg.mode === "start") markReviewed();             // 학생이 복습 제안을 닫았다(X·Esc): 이 강의에서는 다시 띄우지 않는다 (앞부분을 지나 저절로 닫힌 것은 아니다)
    tools.classList.remove("open");
    placeToolsGrips(false);
    toFrame(tools, { type: "reset" });
    ensureButton();
    try { window.focus(); } catch (e) { /* 무시 */ }                                   // 닫힌 프레임에 키보드가 남지 않게
    if (resume) { if (pausedByUs && !host.playing()) host.toggle(); pausedByUs = false; }
  }

  // 질문창의 질문을 background로 넘기고(포트), 서버의 조각 답을 그대로 질문창에 돌려준다.
  const askPorts = new Map();                                  // 질문창이 멈춘 것으로 본 질문은 포트를 끊어 서버 호출도 멈춘다 (다시 보내면 답을 두 번 받는 값이 든다)
  function relayAsk(d) {
    const reply = (event, data) => toPanel({ type: "ask-event", id: d.id, event, data });
    let port, finished = false;
    try { port = chrome.runtime.connect({ name: "ask-stream" }); } catch (e) { return reply("error", { status: 0, error: "" }); }
    askPorts.set(d.id, port);
    port.onMessage.addListener(({ event, data }) => {
      reply(event, data);
      if (event === "done" || event === "error") { finished = true; askPorts.delete(d.id); port.disconnect(); }
    });
    port.onDisconnect.addListener(() => { askPorts.delete(d.id); if (!finished) reply("error", { status: 0, error: "" }); });
    const p = { ...(d.payload || {}) };
    if (viewer && viewer.asking && viewer.doc) {                                     // 크게 보기 옆에서 물었다: 보고 있는 자료와 쪽을 싣는다. 다른 강의의 자료면 그 강의의 질문으로 (시점은 없다)
      p.doc = viewer.doc; p.page = viewer.page;
      const lec = lectureOf(viewer.doc);
      if (lec !== p.video_id) { p.video_id = lec; p.t = 0; }
    }
    port.postMessage(p);
  }
  function cancelAsk(id) { const port = askPorts.get(id); if (port) { askPorts.delete(id); try { port.disconnect(); } catch (e) { /* 이미 끊김 */ } } }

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
  let viewer = null, viewerPaused = false;                                         // 크게 보기를 여는 동안 영상을 멈춘다: 읽는 동안 강의가 지나가지 않게 (닫으면 이어서)
  function closeViewer() {
    if (!viewer) return;
    document.removeEventListener("keydown", viewer.onKey, true);
    if (viewer.asking) toPanel({ type: "view", on: false });                       // 질문창은 그대로 두고 안내만 원래대로
    viewer.root.remove(); viewer = null;
    if (viewerPaused && !panelOpen() && !host.playing()) host.toggle();
    viewerPaused = false;
  }
  function askBeside(root) {                                                       // 크게 보기를 질문창 폭만큼 왼쪽으로 비키고 질문창을 연다 (질문창은 지금 것 그대로)
    if (!viewer || viewer.root !== root) return;
    viewer.asking = true;
    if (!panelOpen()) openPanel();
    root.classList.add("beside");
    applySize();                                                                    // followViewer가 질문창 자리에 맞춰 비킨다
    toPanel({ type: "view", on: true });
    try { frame.contentWindow.focus(); } catch (e) { /* 아직 올라오는 중 */ }
  }
  const lectureOf = (doc) => { const m = /^sup-(.+)-\d+$/.exec(doc); return m ? m[1] : doc; };
  async function openViewer(videoId, page) {
    closeViewer();
    if (host.playing()) { ignorePauseUntil = Date.now() + 1500; host.toggle(); viewerPaused = true; }
    const sup = /^sup-.+-(\d+)$/.exec(videoId);
    if (sup) chrome.runtime.sendMessage({ type: "supplement-view", id: Number(sup[1]) }).catch(() => {});          // 보충 자료를 연 학생 수 (교수자 화면, 이름 없이)
    const make = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
    const root = make("div", "snowmate-viewer"); root.setAttribute("role", "dialog"); root.setAttribute("aria-label", "강의자료");
    const bar = make("div", "sv-bar"), title = make("span", "sv-title"), x = make("button", "sv-close"); x.type = "button"; x.setAttribute("aria-label", "닫기"); x.append(SMI("x", 18));
    const supId = /^sup-.+-(\d+)$/.exec(videoId);
    if (supId) {                                                                    // 보충 자료: 북마크와 PDF 받기 (ADR-0047)
      const id = Number(supId[1]), acts = make("div", "sv-acts");
      const act = (icon, label, fn) => { const b = make("button", "sv-close"); b.type = "button"; b.title = label; b.setAttribute("aria-label", label); b.append(SMI(icon, 16)); b.addEventListener("click", fn); return b; };
      const mark = act("bookmark", "북마크", () => { const on = !mark.classList.contains("on"); mark.classList.toggle("on", on); mark.setAttribute("aria-pressed", String(on)); mark.classList.remove("pop"); if (on) { void mark.offsetWidth; mark.classList.add("pop"); } chrome.runtime.sendMessage({ type: "supplement-mark", id, on }).catch(() => {}); });
      chrome.storage.local.get("snowmateSupMarks").then((v) => { const on = (v.snowmateSupMarks || []).includes(id); mark.classList.toggle("on", on); mark.setAttribute("aria-pressed", String(on)); }).catch(() => {});
      acts.append(mark, act("download", "PDF 받기", () => chrome.runtime.sendMessage({ type: "open-pdf", id }).catch(() => {})), x);
      bar.append(title, acts);
    } else bar.append(title, x);
    const stage = make("div", "sv-stage"), prev = make("button", "sv-nav"), next = make("button", "sv-nav"), img = make("img", "sv-img");
    prev.append(SMI("left", 26)); next.append(SMI("right", 26));
    prev.type = next.type = "button"; prev.setAttribute("aria-label", "이전 쪽"); next.setAttribute("aria-label", "다음 쪽"); img.alt = "";
    stage.append(prev, img, next);
    if (role === "student") {                                                       // 자료 보며 묻기 (C, 11/26): 마스코트를 누르면 크게 보기가 비키고 지금 질문창이 옆에 열린다. 그때부터 묻는 질문에는 보고 있는 자료와 쪽이 실린다
      const ask = make("button", "sv-ask"), face = make("img");
      ask.type = "button"; ask.title = "이 쪽에 대해 묻기"; ask.setAttribute("aria-label", "이 쪽에 대해 묻기");
      face.src = chrome.runtime.getURL("img/mascot-snow.png"); face.alt = "";
      ask.appendChild(face);
      ask.addEventListener("click", (e) => { e.stopPropagation(); askBeside(root); });
      stage.appendChild(ask);
    }
    root.append(bar, stage);
    let total = 0, cur = page, token = 0;
    const show = async (p) => {
      const mine = ++token;
      cur = Math.min(Math.max(1, p), total || p);
      if (viewer && viewer.root === root) { viewer.page = cur; if (viewer.asking) toPanel({ type: "view", on: true }); }
      const what = /^sup-/.test(videoId) ? "보충 자료" : "강의자료";                          // 교수자가 올린 보충 자료 PDF도 같은 보기로 넘겨 본다 (ADR-0043)
      title.textContent = total ? `${what} ${cur} / ${total}쪽` : `${what} ${cur}쪽`;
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
    viewer = { root, onKey, doc: videoId, page: cur, asking: false };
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

  // 탐색·요약 화면의 서버 호출: 질문창은 서버를 직접 부르지 않고 background가 대신 부른다 (허용된 주소만, background.js).
  function relayApi(d, fr) {
    const reply = (event, data) => toFrame(fr || frame, { type: "ask-event", id: d.id, event, data });
    if (typeof d.path !== "string" || d.path.charAt(0) !== "/") return reply("error", {});
    try {
      chrome.runtime.sendMessage({ type: "api", path: d.path, method: d.method === "POST" ? "POST" : "GET", body: d.body }, (res) => reply(chrome.runtime.lastError || !res ? "error" : "done", chrome.runtime.lastError || !res ? { ok: false, status: 0 } : res));
    } catch (e) { reply("error", { ok: false, status: 0 }); }
  }

  // 내 북마크와 저장한 답은 이 브라우저(chrome.storage.local)에만 둔다. 영상마다 60개, 영상 100개까지.
  const MARKS_KEY = "snowmateMarks", VIDEO_ID_RE = /^[A-Za-z0-9_-]{1,64}$/;
  async function marksOp(d) {
    const vid = String(d.videoId || "");
    if (!VIDEO_ID_RE.test(vid)) return null;
    const all = (await chrome.storage.local.get(MARKS_KEY))[MARKS_KEY] || {};
    const rec = all[vid] || { items: [] };
    if (d.op === "list") return { items: rec.items };
    if (d.op === "add") {
      const t = Number(d.t);
      if (!Number.isFinite(t) || t < 0 || (d.kind !== "b" && d.kind !== "q")) return null;
      const item = { id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6), kind: d.kind, t, at: Date.now(), text: String(d.text || "").slice(0, 200) };
      if (d.kind === "q") { item.answer = String(d.answer || "").slice(0, 1500); item.sources = Array.isArray(d.sources) ? d.sources.slice(0, 6).map((x) => String(x).slice(0, 30)) : []; }
      if (d.kind === "b") { item.src = "s"; item.answer = String(d.answer || "").slice(0, 300); if (d.detail && typeof d.detail === "object") { try { if (JSON.stringify(d.detail).length <= 9000) item.detail = d.detail; } catch (e) { /* 저장하지 않는다 */ } } }                // 북마크는 단원 정리(s)에서 누른 것만 있다 (장면 북마크는 없앴다)
      rec.items.push(item);
      if (rec.items.length > 60) rec.items.sort((a, b) => a.at - b.at).splice(0, rec.items.length - 60);
      rec.updated = Date.now();
      all[vid] = rec;
      const ids = Object.keys(all);
      if (ids.length > 100) ids.sort((a, b) => (all[a].updated || 0) - (all[b].updated || 0)).slice(0, ids.length - 100).forEach((k) => delete all[k]);
      await chrome.storage.local.set({ [MARKS_KEY]: all });
      return { id: item.id };
    }
    if (d.op === "remove") {
      rec.items = rec.items.filter((x) => x.id !== d.id);
      rec.updated = Date.now();
      all[vid] = rec;
      await chrome.storage.local.set({ [MARKS_KEY]: all });
      return { ok: true };
    }
    return null;
  }
  function relayMarks(d, fr) {
    const reply = (event, data) => toFrame(fr || frame, { type: "ask-event", id: d.id, event, data });
    marksOp(d).then((r) => { dlog(`marks ${d.op} -> ${JSON.stringify(r).slice(0, 120)}`); reply("done", r); }, (err) => { dlog(`marks ${d.op} failed: ${err && err.message}`); reply("error", {}); });
  }

  // 재생바 위의 표시: 질문(파랑)과 북마크(노랑). 플레이어의 재생 막대(.vc-pctrl-time-tracker) 안에 얹어서 막대의 너비를 그대로 따른다. 누르면 그 장면으로.
  // ---- 챕터 (유튜브와 같은 방식): 재생바가 챕터 경계에서 나뉘고, 컨트롤 줄에 지금 챕터 이름이 보이며(누르면 챕터 패널), 재생바에 올리면 그 자리의 챕터 이름이 뜬다 ----
  let chapterList = [], chaptersFor = null, chaptersRetryAt = 0;
  const chapterAt = (t) => { let k = -1; chapterList.forEach((ch, i) => { if (ch.t <= t + 0.5) k = i; }); return k; };
  function loadChapters() {
    const vid = host.videoId();
    if (!vid || !VIDEO_ID_RE.test(vid) || chaptersFor === vid || role !== "student" || !mainStarted || Date.now() < chaptersRetryAt) return;
    chaptersFor = vid;
    try {
      chrome.runtime.sendMessage({ type: "api", path: `/lecture/${vid}/chapters`, method: "GET" }, (res) => {
        if (chrome.runtime.lastError || !res || !res.ok || !res.data) { chaptersFor = null; chaptersRetryAt = Date.now() + (res && res.status === 404 ? 120000 : 30000); return; }       // 실패하면 쉬었다 다시 (1초마다 서버를 두드리지 않는다)
        chapterList = (res.data.chapters || []).filter((ch) => Number.isFinite(ch.t));
        ticksKey = "";
      });
    } catch (e) { chaptersFor = null; chaptersRetryAt = Date.now() + 30000; }
  }
  function ensureChapterUi() {
    const bar = document.querySelector(".vc-pctrl-container");
    let b = document.querySelector(".snowmate-chapter");
    if (role !== "student" || !mainStarted || !bar || !chapterList.length) { if (b) b.remove(); return; }
    if (b && b.parentElement !== bar) { b.remove(); b = null; }
    if (!b) {
      b = document.createElement("button");
      b.type = "button"; b.className = "snowmate-chapter"; b.title = "챕터 · 검색"; b.setAttribute("aria-label", "챕터와 검색"); b.setAttribute("aria-haspopup", "dialog");
      b.addEventListener("click", () => toggleTools("search"));
      bar.appendChild(b);
    }
    const k = chapterAt(host.seconds());
    const text = k >= 0 ? chapterList[k].title : "";
    if (b.dataset.text !== text) {
      b.dataset.text = text;
      const label = document.createElement("span"); label.textContent = text;
      b.replaceChildren(SMI("search", 14), label, SMI("right", 13));                                         // 돋보기 + 챕터 이름: 눌러서 챕터를 고르거나 검색한다 (입구는 이 단추 하나)
    }
    const isOn = toolsOpen() && !!toolsMsg && toolsMsg.mode === "search"; b.classList.toggle("on", isOn); b.setAttribute("aria-expanded", String(isOn));
    b.hidden = !text;
    const total = bar.querySelector(".vc-pctrl-total-duration");                          // 시간 표시 바로 오른쪽에서 시작한다
    if (total && total.getBoundingClientRect().width) b.style.left = `${Math.round(total.getBoundingClientRect().right - bar.getBoundingClientRect().left + 10)}px`;
    const roomKey = `${bar.clientWidth}|${b.style.left}|${bar.querySelectorAll("button").length}`;
    if (b.dataset.roomKey !== roomKey) {                                                  // 컨트롤 줄의 폭이나 단추 수가 바뀔 때만 다시 잰다 (1초마다 모든 요소의 자리를 재면 페이지가 무거워진다)
      b.dataset.roomKey = roomKey;
      const br = bar.getBoundingClientRect(), rowTop = br.top + 8, rowBottom = rowTop + 27;      // 챕터 단추와 같은 줄(top 8px, 높이 27px)에 실제로 놓인 플레이어 단추만 센다
      const ctrls = [...bar.querySelectorAll("*")].filter((e) => !b.contains(e) && !e.closest(".vc-pctrl-time-tracker") && !String(e.className.baseVal ?? e.className).includes("snowmate")).map((e) => e.getBoundingClientRect())
        .filter((r) => r.width > 4 && r.width < br.width * 0.5 && r.top < rowBottom && r.bottom > rowTop).map((r) => ({ left: r.left - br.left }));
      b.dataset.room = String(L.chapterRoom(bar.clientWidth, parseFloat(b.style.left) || 200, ctrls));      // 배속·전체 화면 등 오른쪽 첫 단추 앞까지: 좁으면 이름을 한두 글자만 보이지 않고 숨긴다
    }
    const room = Number(b.dataset.room) || 0;
    b.style.maxWidth = `${room}px`;
    if (room < 90) b.hidden = true;
    const wrap = bar.querySelector(".vc-pctrl-wrapper");
    if (wrap && !wrap.dataset.smTip) {
      wrap.dataset.smTip = "1";
      const tip = document.createElement("div"); tip.className = "snowmate-segtip"; tip.hidden = true; (document.getElementById("viewer-root") || document.body).appendChild(tip);
      wrap.addEventListener("mousemove", (e) => {
        const r = wrap.getBoundingClientRect(), dur = Math.max(0, ...host.videos().map((v) => v.duration || 0));
        const track = bar.querySelector(".vc-pctrl-time-tracker"), tr = track && track.getBoundingClientRect();
        const onTrack = !tr || (e.clientY >= tr.top - 10 && e.clientY <= tr.bottom + 4);      // 재생 막대 위에서만: 아래 단추 줄(배속·전체 화면)을 지날 때는 띄우지 않는다
        if (!chapterList.length || !dur || !r.width || !onTrack || popupsOpen) { tip.hidden = true; return; }
        const i = chapterAt(((e.clientX - r.left) / r.width) * dur);
        if (i < 0) { tip.hidden = true; return; }
        tip.textContent = chapterList[i].title; tip.hidden = false;
        tip.style.left = `${Math.min(Math.max(8, e.clientX - tip.offsetWidth / 2), window.innerWidth - tip.offsetWidth - 8)}px`;
        tip.style.bottom = `${window.innerHeight - r.top + 26}px`;
      });
      wrap.addEventListener("mouseleave", () => { tip.hidden = true; });
    }
  }
  // 플레이어가 컨트롤 줄 위로 여는 팝업(배속 목록 등). 재생 위치 원처럼 막대에 걸친 작은 요소는 빼고, 막대 위쪽에 완전히 떠 있는 것만 센다
  function playerPopups() {
    const bar = document.querySelector(".vc-pctrl-container");
    if (!bar) return [];
    const top = bar.getBoundingClientRect().top;
    return [...bar.querySelectorAll("*")].filter((e) => !String(e.className.baseVal ?? e.className).includes("snowmate")).map((e) => e.getBoundingClientRect())
      .filter((r) => r.width > 4 && r.height > 20 && r.bottom <= top + 2);
  }
  // 팝업이 열려 손잡이와 겹치면 손잡이가 비켜 주고(배속 목록의 위쪽을 가렸다), 챕터 말풍선도 닫는다. 팝업이 닫히면 돌아온다
  let popupsOpen = false;                                                            // 마지막으로 잰 팝업 상태 (컨트롤 줄이 바뀔 때만 다시 잰다)
  function yieldToPlayer() {
    const pops = playerPopups();
    popupsOpen = pops.length > 0;
    const hb = document.querySelector(".snowmate-btn");
    if (hb) {
      const r = hb.getBoundingClientRect();
      hb.classList.toggle("yield", pops.some((p) => p.left < r.right && r.left < p.right && p.top < r.bottom && r.top < p.bottom));
    }
    if (pops.length) { const tip = document.querySelector(".snowmate-segtip"); if (tip) tip.hidden = true; }
  }
  function watchPlayerPopups() {
    const bar = document.querySelector(".vc-pctrl-container");
    if (!bar || bar.dataset.smYield) return;
    bar.dataset.smYield = "1";
    let queued = false;
    new MutationObserver((ms) => { if (!queued && ms.some((m) => m.target.closest && !m.target.closest(".vc-pctrl-time-tracker, .vc-pctrl-play-time-text-area, .snowmate-chapter")))  { queued = true; requestAnimationFrame(() => { queued = false; yieldToPlayer(); }); } })      // 재생 위치·시간 글자처럼 늘 바뀌는 곳은 무시한다
      .observe(bar, { attributes: true, attributeFilter: ["style", "class"], subtree: true, childList: true });
    yieldToPlayer();
  }
  let ticksKey = "";
  function drawTicks(force) {
    const track = document.querySelector(".vc-pctrl-time-tracker");
    const vid = host.videoId();
    if (!track || !vid || role !== "student") { const old = document.querySelector(".snowmate-marks"); if (old) old.remove(); ticksKey = ""; return; }
    const durs = host.videos().map((v) => v.duration).filter((x) => Number.isFinite(x) && x > 0);
    const dur = durs.length ? Math.max(...durs) : 0;
    const key = JSON.stringify([dur, chapterList.map((ch) => ch.t)]);                  // 재생바에는 챕터 구분선만 놓는다: 질문·북마크 점은 두지 않는다 (재생 위치 원과 헷갈림). 내 기록은 학습 기록에서 본다
    let layer = track.querySelector(".snowmate-marks");
    if (!force && layer && key === ticksKey) return;
    ticksKey = key;
    if (!layer) { layer = document.createElement("div"); layer.className = "snowmate-marks"; track.appendChild(layer); }
    const segs = dur ? chapterList.filter((ch) => ch.t > 1 && ch.t < dur - 1).map((ch) => { const s = document.createElement("i"); s.className = "snowmate-seg"; s.style.left = `${(ch.t / dur) * 100}%`; return s; }) : [];
    layer.replaceChildren(...segs);
  }

  window.addEventListener("resize", () => { const b = document.querySelector(".snowmate-btn"); if (b) placeButton(b); applySize(); applyToolsSize(); });

  window.addEventListener("message", (e) => {
    const fr = [frame, tools].find((f) => f && f.contentWindow && e.source === f.contentWindow);
    if (!fr || e.origin !== fr.dataset.origin || !e.data || e.data.sm !== 1) return;
    const d = e.data;
    if (d.type === "close-tools") { if (fr === tools) closeTools(true); return; }
    if (d.type === "recap-open") { if (fr === tools && recap) { markReviewed(); closeTools(false); sheetReq = { view: "recap", id: Date.now(), data: recap }; openPanel(); } return; }      // 시작 제안의 「지난 강의 돌아보기」
    if (d.type === "panel-drag") { if (fr === frame && Number.isFinite(d.x) && Number.isFinite(d.y)) { const r = frame.getBoundingClientRect(); startPanelDrag(r.left + d.x, r.top + d.y); } return; }
    if (d.type === "panel-drag-end") { if (fr === frame && endPanelDrag) endPanelDrag(); return; }
    if (d.type === "panel-reset") { if (fr === frame) resetPanel(); return; }
    if (d.type === "tools-drag-end") { if (fr === tools && endToolsDrag) endToolsDrag(); return; }
    if (d.type === "tools-reset") { if (fr === tools) { toolsRect = null; try { localStorage.removeItem("snowmate-tools-rect"); } catch (e) { /* 무시 */ } applyToolsSize(); } return; }
    if (d.type === "tools-drag") { if (fr === tools && Number.isFinite(d.x) && Number.isFinite(d.y)) startToolsDrag(tools.getBoundingClientRect().left + d.x, tools.getBoundingClientRect().top + d.y); return; }
    if (d.type === "tools-layout") { if (fr === tools && ["full", "corner", "side"].includes(d.layout)) { setToolsLayout(d.layout); applyToolsSize(); } return; }
    if (d.type === "dlog") dlog(`panel: ${d.msg}`);
    else if (d.type === "ask") relayAsk(d);
    else if (d.type === "ask-cancel") cancelAsk(d.id);
    else if (d.type === "warm" && typeof d.q === "string" && typeof d.videoId === "string") { try { chrome.runtime.sendMessage({ type: "ask-warm", videoId: d.videoId, question: d.q }); } catch (e) {} }
    else if (d.type === "qna") relayQna(d);
    else if (d.type === "api") relayApi(d, fr);
    else if (d.type === "marks") relayMarks(d, fr);
    else if (d.type === "slide") relaySlide(d);
    else if (d.type === "slide-view" && Number.isInteger(d.page) && d.page >= 1 && typeof d.videoId === "string") openViewer(d.videoId, d.page);
    else if (d.type === "sup-mark" && Number.isInteger(d.id) && d.id >= 1) { try { chrome.runtime.sendMessage({ type: "supplement-mark", id: d.id, on: !!d.on }); } catch (e) {} }          // 보충 자료 북마크 (ADR-0047)
    else if (d.type === "sup-pdf" && Number.isInteger(d.id) && d.id >= 1) { try { chrome.runtime.sendMessage({ type: "open-pdf", id: d.id }); } catch (e) {} }
    else if (d.type === "close") closePanel();
    else if (d.type === "seek" && Number.isFinite(d.sec)) {
      seekTo(d.sec);
    }
  });

  // ---- 교수님 설명이 준비된 영상인지 (질문창 첫 화면의 마스코트가 쓴다) ----
  // 시연 중에는 임시 진행(simulated)을 실제 준비처럼 보이지 않게, 개발 모드가 아니면 임시 준비에서는 인사하지 않는다.
  const askLecture = () => new Promise((resolve) => {
    const id = host.videoId();
    if (!id || !alive()) return resolve(null);
    try {
      chrome.runtime.sendMessage({ type: "api", path: `/lecture/${id}/status`, method: "GET" }, (res) => resolve(chrome.runtime.lastError || !res || !res.ok ? null : res.data));
    } catch (e) { resolve(null); }
  });
  const isReady = (s) => !!(s && s.state === "ready" && (!s.simulated || devOn));
  const hasMaterial = (s) => !!(s && ((s.speech || 0) > 0 || (s.slides || 0) > 0 || (s.shared_slides || 0) > 0));                  // 교수님 설명이 없어도 교재가 있으면 단원 정리는 쓸 수 있다
  let lectureReady = false, helloAsked = false;

  async function checkLecture() {                                  // 준비 여부만 알아 둔다: 질문창 첫 화면이 쓴다. 영상 위에 안내를 띄우지 않는다 (준비된 영상은 강좌 목록의 체크 아이콘으로 알린다)
    if (helloAsked || role !== "student" || !mainStarted) return;
    helloAsked = true;
    lectureReady = isReady(await askLecture());
  }

  // 개발 중에는 확장 파일이 바뀌면 확장과 이 페이지를 자동으로 새로고침한다 (서버가 SNOWMATE_DEV=1일 때만 켜지고, 아니면 아무것도 하지 않는다).
  // 서버가 꺼져 있으면 점점 드물게 묻는다(2초 → 최대 30초): 모든 영상 페이지가 꺼진 서버를 2초마다 두드리지 않게.
  let devVersion = null, devDelay = 2000;
  const devPoll = () => {
    if (!alive()) return;
    try {
      chrome.runtime.sendMessage({ type: "dev-version" }, (res) => {
        if (chrome.runtime.lastError || !res) { devDelay = Math.min(devDelay * 2, 30000); setTimeout(devPoll, devDelay); return; }          // 서버가 꺼져 있다
        if (!res.dev) return;                                          // 개발 모드가 아니면(제출용 서버) 더 묻지 않는다
        devOn = true; devDelay = 2000;
        if (devVersion === null) devVersion = res.v;
        else if (res.v !== devVersion) {
          chrome.runtime.sendMessage({ type: "dev-reload" });          // 확장을 다시 불러오고
          setTimeout(() => location.reload(), 1000);                    // 새 코드가 들어오도록 페이지도 새로고침한다
          return;
        }
        setTimeout(devPoll, devDelay);
      });
    } catch (e) { /* 확장이 이미 다시 불러와졌다면 이 스크립트는 끝낸다 */ }
  };
  setTimeout(devPoll, devDelay);

  // ---- 영상이 끝나면 단원 정리, 다른 화면에서 눌러 온 이동 ----
  const isMain = (v) => host.videos().includes(v);
  let endedAt = 0;
  document.addEventListener("ended", (e) => {                       // 다 보았다: 단원 정리를 제안한다
    if (!isMain(e.target) || role !== "student" || Date.now() - endedAt < 60000) return;
    const go = () => { endedAt = Date.now(); openTools("end"); };                      // 영상이 끝난 화면: 「단원 정리」
    if (lectureReady) go();
    else askLecture().then((st) => { if (hasMaterial(st)) go(); });                                  // 대본이 없는 영상도 교재가 모였으면 보여 준다
  }, true);

  let seekTried = false;
  async function maybePendingSeek() {                                // 강좌 화면의 「내 학습 기록」에서 눌러 온 장면으로 이동한다
    if (seekTried || !mainStarted) return;
    seekTried = true;
    const v = (await chrome.storage.local.get("snowmatePendingSeek")).snowmatePendingSeek;
    if (!v) return;
    await chrome.storage.local.remove("snowmatePendingSeek");
    if (v.videoId === host.videoId() && Date.now() - v.at < 2 * 60 * 1000 && Number.isFinite(v.t)) { hintArmed = false; closeStart(); setTimeout(() => seekTo(v.t), 800); }       // 특정 장면을 보러 온 것이라 시작 제안은 띄우지 않는다
  }

  // ---- 지난 강의 돌아보기 (ADR-0042): 영상 맨 앞(HINT_START_SEC 안)에서 끝의 단원 정리 제안과 같은 모양(오른쪽 아래 마스코트 + 말풍선 + 단추)으로 제안한다 ----
  // 바로 앞 강의에서 여러 학생이 많이 물어본 주제. 단추를 누르면 질문창을 열고 그 위에 시트로 주제별 질문을 보인다(누르면 그 질문을 묻는다).
  // 영상을 멈추지 않고, START_LINGER_SEC를 지나면 저절로 닫는다. 앞부분으로 되돌아가면 다시 뜬다. 서버는 저장된 집계만 쓴다(모델 호출 없음).
  const HINT_START_SEC = 15, START_LINGER_SEC = 30;                         // 서버 답이 늦게 와도(첫 15초 안) 제안한다
  let recap = null, recapAsked = false, recapDelay = 8000, hintArmed = true, ownSups = [];
  const startOpen = () => toolsOpen() && toolsMsg && toolsMsg.mode === "start";
  function closeStart() { if (startOpen()) closeTools(false); }
  function showRecap() {
    if (!recap || recap.done || panelOpen() || toolsOpen()) return;                   // 이 강의에서 복습을 열었거나 닫았으면 다시 띄우지 않는다 (놓친 학생은 강좌 홈 목록의 표시로)
    openTools("start", recap.supplements && recap.supplements.length ? "sup" : null);          // 보충 자료가 올라온 지난 강의면 인사 대신 그 소식으로
  }
  const REVIEWED = "snowmateReviewed";
  function markReviewed() {
    if (!recap || recap.done) return;
    recap.done = true;
    const vid = host.videoId();
    chrome.storage.local.get(REVIEWED).then((v) => {
      const m = v[REVIEWED] || {};
      m[vid] = Date.now();
      Object.keys(m).sort((a, b) => m[a] - m[b]).slice(0, Math.max(0, Object.keys(m).length - 300)).forEach((k) => delete m[k]);          // 이 브라우저에 강의 300개까지만
      return chrome.storage.local.set({ [REVIEWED]: m });
    }).catch(() => {});
  }
  function checkRecap() {                                                           // 영상의 앞부분에 들어올 때마다 한 번 띄운다 (재생 중 1초마다 + 이동할 때)
    const v = host.videos().find((x) => x.currentTime >= 0) || null, t = v ? v.currentTime : host.seconds();
    if (t < HINT_START_SEC) { if (hintArmed) { hintArmed = false; showRecap(); } }
    else { hintArmed = true; if (t > START_LINGER_SEC) closeStart(); }
  }
  function loadRecap() {
    if (recapAsked || role !== "student" || !mainStarted) return;
    recapAsked = true;
    const vid = host.videoId();
    if (!vid || !VIDEO_ID_RE.test(vid)) return;
    chrome.runtime.sendMessage({ type: "api", path: `/lecture/${vid}/recap`, method: "GET" }, (res) => {
      if (chrome.runtime.lastError || !res || !res.ok) {                                // 서버가 꺼져 있었거나 실패했다: 점점 드물게 다시 묻는다 (8초 → 최대 5분)
        if (res && res.status === 404) return;
        setTimeout(() => { recapAsked = false; }, recapDelay); recapDelay = Math.min(recapDelay * 2, 300000); return;
      }
      const items = (res.data && res.data.items) || [], sups = (res.data && res.data.supplements) || [], own = (res.data && res.data.own) || [];
      if (own.length) {                                                               // 이 강의에 올린 보충 자료: 질문창 FAQ 옆 아이콘 (질문창 안에는 지금 보는 강의 것만)
        ownSups = own.slice(0, 1);
        if (lastOpen) lastOpen.own = ownSups;
        if (panelOpen()) toPanel({ type: "own", own: ownSups });
      }
      if (!items.length && !sups.length) return;
      chrome.storage.local.get(["snowmateSupMarks", REVIEWED, "snowmateSupSeen"]).then((v) => {          // 이미 북마크한 보충 자료는 시트에서 켜진 채로 보인다
        const marked = new Set(v.snowmateSupMarks || []), seen = new Set(v.snowmateSupSeen || []);
        const done = !!(v[REVIEWED] || {})[vid] && sups.every((x) => seen.has(x.id));          // 복습을 열었거나 닫았어도, 그 뒤에 올라온 보충 자료를 아직 안 열었으면 한 번 더 띄운다
        recap = { from: res.data.from, items: items.slice(0, 3), supplements: sups.slice(0, 3).map((x) => ({ ...x, marked: marked.has(x.id) })), done };
        checkRecap();
      }).catch(() => {});
    });
  }

  // ---- 많이 다시 본 구간 (R17): 되감기와 일시정지가 어느 구간에 몰렸는지 익명으로 센다 ----
  // 누가 봤는지는 보내지 않는다: 영상 id와 30초 구간별 횟수만. 질문창을 열려고 멈춘 것, 질문창에서 누른 이동은 세지 않는다.
  const WATCH_BIN = 30, watchBuf = new Map();
  let prevT = 0, seekFrom = 0;                           // prevT: 재생 중 마지막으로 본 위치, seekFrom: 이동을 시작하기 직전의 위치 (이동 중에 오는 timeupdate는 이미 도착 지점이라 prevT로는 되감기를 알 수 없다)
  const countWatch = (t, kind) => { const k = `${Math.floor(t / WATCH_BIN)}|${kind}`; watchBuf.set(k, (watchBuf.get(k) || 0) + 1); };
  document.addEventListener("timeupdate", (e) => { if (isMain(e.target) && !e.target.seeking) prevT = e.target.currentTime; }, true);
  document.addEventListener("seeking", (e) => { if (isMain(e.target)) seekFrom = prevT; }, true);
  document.addEventListener("seeked", (e) => {
    if (!isMain(e.target) || role !== "student") return;
    const t = e.target.currentTime;
    if (Date.now() > ownSeekUntil && t < seekFrom - 3 && t < e.target.duration - 2) countWatch(t, "rewind");       // 3초 넘게 되감았다
    prevT = t;
    if (e.target.duration - t > 15) endedAt = Math.min(endedAt, Date.now() - 60000);                              // 끝에서 멀리 돌아가면 다음에 끝날 때 요약을 다시 보여 준다
  }, true);
  document.addEventListener("pause", (e) => {
    if (!isMain(e.target) || role !== "student" || e.target.ended || Date.now() < ignorePauseUntil) return;
    if (panelOpen() || toolsOpen()) return;
    if (e.target.duration - e.target.currentTime < 1) return;
    countWatch(e.target.currentTime, "pause");
  }, true);
  function flushWatch() {
    if (!watchBuf.size || !alive()) return;
    const vid = host.videoId();
    if (!vid || !VIDEO_ID_RE.test(vid)) { watchBuf.clear(); return; }
    const items = [...watchBuf].slice(0, 40).map(([k, n]) => { const [bin, kind] = k.split("|"); return { t: Number(bin) * WATCH_BIN, kind, n: Math.min(n, 50) }; });
    watchBuf.clear();
    try { chrome.runtime.sendMessage({ type: "watch", payload: { video_id: vid, items } }); } catch (e) { /* 보내지 못하면 이번 몫은 버린다 */ }
  }
  setInterval(flushWatch, 30000);
  window.addEventListener("pagehide", flushWatch);

  ensureButton();
  new MutationObserver(ensureButton).observe(document.documentElement, { childList: true, subtree: false });
  const ensureTimer = setInterval(() => {
    if (!alive()) { clearInterval(ensureTimer); return; }
    ensureButton();
    checkLecture();
    drawTicks(false);
    maybePendingSeek();
    loadRecap();
    if (recap) checkRecap();
    loadChapters();
    ensureChapterUi();
    watchPlayerPopups();                                         // 팝업 확인은 컨트롤 줄이 바뀔 때만 (MutationObserver)
    if (frame && frame.classList.contains("open")) { ensureFrame(); ensureGrips(); applySize(); toFrame(frame, { type: "time", sec: host.seconds() }); }      // 새 질문은 지금 시점으로 묻는다 (근거 칩으로 이동하거나 재생한 뒤)
    if (toolsOpen()) { ensureTools(); applyToolsSize(); toFrame(tools, { type: "time", sec: host.seconds() }); }
  }, 1000);
})();
