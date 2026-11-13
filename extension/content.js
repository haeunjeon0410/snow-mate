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
    // 영상 요소는 여러 개 만들어져 있고 메인(main.mp4)과 보조(sub.mp4)가 같은 시간축으로 돈다.
    videos: () => [...document.querySelectorAll("video")].filter((v) => /media_files\/(main|sub)\.mp4/.test(v.currentSrc || "")),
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

  const EXT_ORIGIN = new URL(chrome.runtime.getURL("")).origin;
  let frame = null;
  let pausedByUs = false;                              // 우리가 멈춘 경우에만 닫을 때 다시 재생한다

  // 화면 배치(슬라이드, 교수님 얼굴)는 강의마다 다르고 바뀔 수 있어서(교수님 얼굴이 없는 강의도 있다) 위치를 추측하지 않는다.
  // 기본은 오른쪽 아래의 작은 팝업이고, 버튼과 질문창 모두 학생이 끌어서 옮기면 그 위치를 기억한다.
  // 길고 자세한 질문과 답을 위해 "펼치기"로 크고 세로로 긴 패널로 키울 수 있다.
  const saved = { btn: null, panel: null, wide: false };
  const store = {
    load: () => new Promise((resolve) => chrome.storage.local.get("snowmate", (v) => resolve((v && v.snowmate) || {}))),
    save: () => chrome.storage.local.set({ snowmate: saved }),
  };

  // 플레이어의 전체화면은 #viewer-root 요소 하나만 전체화면으로 만든다. body에 붙이면 전체화면에서 버튼과 질문창이 사라지므로
  // 전체화면 요소 안에 붙인다. 플레이어가 화면을 다시 그려 우리 요소를 지울 수 있어서 1초마다 확인한다.
  const mountPoint = () => document.getElementById("viewer-root") || document.body;
  const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), Math.max(lo, hi));

  const toPanel = (msg) => frame && frame.contentWindow && frame.contentWindow.postMessage({ sm: 1, ...msg }, EXT_ORIGIN);
  const syncPanelState = () => toPanel({ type: "state", wide: !!(frame && frame.classList.contains("wide")), min: !!(frame && frame.classList.contains("min")) });

  function placeAt(node, p) {
    if (!p) return;
    node.style.left = `${p.left}px`; node.style.top = `${p.top}px`;
    node.style.right = "auto"; node.style.bottom = "auto";
  }

  // 버튼을 끌어서 옮길 수 있게 한다. 4px 넘게 움직이면 끌기, 아니면 클릭으로 본다.
  function makeDraggableButton(b) {
    let start = null, moved = false;
    b.addEventListener("pointerdown", (e) => {
      b.setPointerCapture(e.pointerId);
      const r = b.getBoundingClientRect();
      start = { x: e.clientX, y: e.clientY, left: r.left, top: r.top };
      moved = false;
    });
    b.addEventListener("pointermove", (e) => {
      if (!start) return;
      const dx = e.clientX - start.x, dy = e.clientY - start.y;
      if (!moved && Math.hypot(dx, dy) < 4) return;
      moved = true;
      saved.btn = { left: clamp(start.left + dx, 0, window.innerWidth - 48), top: clamp(start.top + dy, 0, window.innerHeight - 48) };
      placeAt(b, saved.btn);
    });
    b.addEventListener("pointerup", () => {
      if (!start) return;
      start = null;
      if (moved) store.save(); else openPanel();
    });
    b.addEventListener("pointercancel", () => { start = null; });
  }

  function ensureButton() {
    if (!document.body) return;
    const old = document.querySelector(".snowmate-btn");
    if (old && old.parentElement === mountPoint()) return;
    if (old) old.remove();
    const b = document.createElement("button");
    b.className = "snowmate-btn";
    b.type = "button";
    b.textContent = "?";
    b.title = "SNOW:MATE에게 질문하기 (끌어서 옮길 수 있어요)";
    placeAt(b, saved.btn);
    makeDraggableButton(b);
    mountPoint().appendChild(b);
  }

  function ensureFrame() {
    if (frame && frame.isConnected && frame.parentElement === mountPoint()) return;
    const was = frame ? ["open", "wide", "min"].filter((c) => frame.classList.contains(c)) : [];
    if (frame) frame.remove();
    frame = document.createElement("iframe");
    frame.className = ["snowmate-frame", ...(was.length ? was : saved.wide ? ["wide"] : [])].join(" ");
    frame.src = chrome.runtime.getURL("panel.html");
    frame.title = "SNOW:MATE";
    mountPoint().appendChild(frame);
    placeAt(frame, saved.panel);
  }

  // 펼치거나 끌다가 화면 밖으로 나가지 않게 안으로 되돌린다.
  function keepInside() {
    if (!saved.panel || !frame) return;
    const r = frame.getBoundingClientRect();
    saved.panel = { left: clamp(r.left, 0, window.innerWidth - r.width), top: clamp(r.top, 0, window.innerHeight - r.height) };
    placeAt(frame, saved.panel);
  }

  function openPanel() {
    if (host.playing()) { host.toggle(); pausedByUs = true; }   // 플레이어의 멈춤 버튼을 눌러 화면과 영상이 같이 멈춘다
    const askedAt = host.seconds();
    ensureFrame();
    frame.classList.add("open");
    // 프레임이 처음 열릴 때는 불러오는 중일 수 있어서 로드가 끝난 뒤에도 한 번 더 보낸다
    const send = () => { toPanel({ type: "open", askedAt, videoId: host.videoId() }); syncPanelState(); };
    send();
    frame.addEventListener("load", send, { once: true });
  }

  function seekTo(sec) {
    host.seek(sec);
    pausedByUs = false;
    if (!host.playing()) host.toggle();
    // 이 플레이어는 건너뛰기가 제한될 수 있어서, 이동이 안 되면 알려 준다.
    setTimeout(() => {
      if (Math.abs(host.seconds() - sec) > 5) toPanel({ type: "notice", text: "이 영상은 그 시점으로 바로 이동할 수 없어요. 직접 이동해 주세요." });
    }, 900);
  }

  window.addEventListener("message", (e) => {
    if (!frame || e.source !== frame.contentWindow || e.origin !== EXT_ORIGIN || !e.data || e.data.sm !== 1) return;
    const d = e.data;
    if (d.type === "close") {
      frame.classList.remove("open");
      if (pausedByUs && !host.playing()) host.toggle();   // 보던 중에 눌렀다면 이어서 재생
      pausedByUs = false;
    } else if (d.type === "seek" && Number.isFinite(d.sec)) {
      seekTo(d.sec);
    } else if (d.type === "minimize") {
      frame.classList.toggle("min");
      syncPanelState();
    } else if (d.type === "wide") {
      frame.classList.remove("min");
      frame.classList.toggle("wide", d.on === undefined ? !frame.classList.contains("wide") : !!d.on);
      saved.wide = frame.classList.contains("wide");
      requestAnimationFrame(() => { keepInside(); store.save(); });
      syncPanelState();
    } else if (d.type === "drag" && Number.isFinite(d.dx) && Number.isFinite(d.dy)) {
      const r = frame.getBoundingClientRect();
      saved.panel = { left: clamp(r.left + d.dx, 0, window.innerWidth - 80), top: clamp(r.top + d.dy, 0, window.innerHeight - 48) };
      placeAt(frame, saved.panel);
    } else if (d.type === "dragend") {
      store.save();
    }
  });

  store.load().then((s) => {
    Object.assign(saved, s);
    const b = document.querySelector(".snowmate-btn");
    if (b) placeAt(b, saved.btn);                      // 저장된 위치를 이미 떠 있는 버튼에도 적용
    ensureButton();
  });
  ensureButton();
  new MutationObserver(ensureButton).observe(document.documentElement, { childList: true, subtree: false });
  setInterval(() => { ensureButton(); if (frame && frame.classList.contains("open")) ensureFrame(); }, 1000);
})();
