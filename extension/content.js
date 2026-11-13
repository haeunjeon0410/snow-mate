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

  // 확장을 다시 불러오면 이미 열려 있던 페이지의 옛 스크립트는 확장과 끊긴 채 타이머만 계속 돈다("Extension context invalidated").
  // 그래서 확장이 살아 있는지 확인하고, 끊겼으면 타이머를 멈춘다.
  const alive = () => { try { return !!chrome.runtime.id; } catch (e) { return false; } };
  let devOn = false;                                     // 서버가 개발 모드일 때만 로그를 보낸다
  const dlog = (msg) => { if (devOn && alive()) { try { chrome.runtime.sendMessage({ type: "dev-log", src: "content", msg: String(msg) }); } catch (e) { /* 무시 */ } } };

  const EXT_ORIGIN = new URL(chrome.runtime.getURL("")).origin;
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
    try { frame.contentWindow.postMessage({ sm: 1, ...msg }, EXT_ORIGIN); dlog(`toPanel sent ${msg.type}`); } catch (e) { dlog(`toPanel threw ${e.message}`); }
  };
  let lastOpen = null;                                   // 질문창에 알려 줄 질문 시점과 영상 ID
  const sendOpen = () => { if (lastOpen) { toPanel({ type: "open", ...lastOpen }); syncPanelState(); } };
  const syncPanelState = () => toPanel({ type: "state", wide: !!(frame && frame.classList.contains("wide")), min: !!(frame && frame.classList.contains("min")) });

  // 버튼은 끌어서 옮길 수 있다(슬라이드나 플레이어 버튼을 가릴 때). 질문창은 고정이다. 위치는 이 브라우저에만 기억한다.
  // 영상 맨 앞의 학교 인트로(별도 영상)에서는 질문할 일이 없어서 숨기고, 본 영상(main.mp4)이 재생을 시작하면 바로 보인다 (facts F32).
  // 질문창이 열려 있을 때도 숨긴다.
  let mainStarted = false;
  let btnPos = null;                                     // {right, bottom} 화면 가장자리에서의 거리
  try { btnPos = JSON.parse(localStorage.getItem("snowmate-btn") || "null"); } catch (e) { /* 기억 못 해도 된다 */ }
  const placeButton = (b) => {
    if (!btnPos) return;
    const r = Math.min(Math.max(btnPos.right, 4), window.innerWidth - 48), t = Math.min(Math.max(btnPos.bottom, 4), window.innerHeight - 48);
    b.style.right = `${r}px`; b.style.bottom = `${t}px`;
  };
  function makeDraggable(b) {
    let start = null, moved = false;
    b.addEventListener("pointerdown", (e) => {
      const rect = b.getBoundingClientRect();
      start = { x: e.clientX, y: e.clientY, right: window.innerWidth - rect.right, bottom: window.innerHeight - rect.bottom };
      moved = false;
      b.setPointerCapture(e.pointerId);
    });
    b.addEventListener("pointermove", (e) => {
      if (!start) return;
      const dx = e.clientX - start.x, dy = e.clientY - start.y;
      if (!moved && Math.hypot(dx, dy) < 5) return;       // 살짝 눌렀을 때는 클릭으로 본다
      moved = true;
      b.classList.add("dragging");
      btnPos = { right: start.right - dx, bottom: start.bottom - dy };
      placeButton(b);
    });
    b.addEventListener("pointerup", () => {
      if (!start) return;
      start = null;
      b.classList.remove("dragging");
      if (moved) { try { localStorage.setItem("snowmate-btn", JSON.stringify(btnPos)); } catch (e) { /* 무시 */ } }
      else openPanel();
    });
  }

  function ensureButton() {
    if (!document.body) return;
    const old = document.querySelector(".snowmate-btn");
    if (old && old.parentElement !== mountPoint()) { old.remove(); }
    let b = document.querySelector(".snowmate-btn");
    if (!b) {
      b = document.createElement("button");
      b.className = "snowmate-btn";
      b.type = "button";
      b.textContent = "?";
      b.title = "SNOW:MATE에게 질문하기 (끌어서 옮길 수 있어요)";
      placeButton(b);
      makeDraggable(b);
      mountPoint().appendChild(b);
    }
    const open = !!(frame && frame.classList.contains("open"));
    if (!mainStarted && host.videos().some((v) => v.currentTime > 0.1)) mainStarted = true;
    b.classList.toggle("hidden", open || !mainStarted);
  }

  function ensureFrame() {
    if (frame && frame.isConnected && frame.parentElement === mountPoint()) return;
    const was = frame ? ["open", "wide", "min"].filter((c) => frame.classList.contains(c)) : [];
    if (frame) frame.remove();
    frame = document.createElement("iframe");
    frame.className = ["snowmate-frame", ...was].join(" ");
    frame.src = chrome.runtime.getURL("panel.html");
    frame.title = "SNOW:MATE";
    const f = frame;
    dlog(`frame created src=${frame.src.replace(/^chrome-extension:\/\/[a-z]+/, "ext:")} top=${window === window.top}`);
    f.addEventListener("load", () => { f.dataset.ready = "1"; dlog(`frame load event, open=${f.classList.contains("open")}`); if (f.classList.contains("open")) sendOpen(); });
    mountPoint().appendChild(frame);
  }

  function openPanel() {
    if (host.playing()) { host.toggle(); pausedByUs = true; }   // 플레이어의 멈춤 버튼을 눌러 화면과 영상이 같이 멈춘다
    const askedAt = host.seconds();
    ensureFrame();
    frame.classList.add("open");
    frame.classList.remove("min");
    lastOpen = { askedAt, videoId: host.videoId() };
    ensureButton();
    sendOpen();                                          // 프레임이 아직 올라오는 중이면 load에서 다시 보낸다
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

  window.addEventListener("resize", () => { const b = document.querySelector(".snowmate-btn"); if (b) placeButton(b); });

  window.addEventListener("message", (e) => {
    if (!frame || e.source !== frame.contentWindow || e.origin !== EXT_ORIGIN || !e.data || e.data.sm !== 1) return;
    const d = e.data;
    if (d.type === "close") {
      frame.classList.remove("open");
      ensureButton();
      if (pausedByUs && !host.playing()) host.toggle();   // 보던 중에 눌렀다면 이어서 재생
      pausedByUs = false;
    } else if (d.type === "seek" && Number.isFinite(d.sec)) {
      seekTo(d.sec);
    } else if (d.type === "minimize") {
      frame.classList.toggle("min");
      syncPanelState();
    } else if (d.type === "wide") {                       // 길고 자세한 질문과 답을 위해 조금 키운다
      frame.classList.remove("min");
      frame.classList.toggle("wide", d.on === undefined ? !frame.classList.contains("wide") : !!d.on);
      syncPanelState();
    }
  });

  // 개발 중에는 확장 파일이 바뀌면 확장과 이 페이지를 자동으로 새로고침한다 (서버가 SNOWMATE_DEV=1일 때만 켜지고, 아니면 아무것도 하지 않는다).
  let devVersion = null;
  const devTimer = setInterval(() => {
    if (!alive()) { clearInterval(devTimer); return; }
    try {
      chrome.runtime.sendMessage({ type: "dev-version" }, (res) => {
        if (chrome.runtime.lastError || !res || !res.dev) return;
        devOn = true;
        if (devVersion === null) { devVersion = res.v; return; }
        if (res.v !== devVersion) {
          clearInterval(devTimer);
          chrome.runtime.sendMessage({ type: "dev-reload" });      // 확장을 다시 불러오고
          setTimeout(() => location.reload(), 1000);                // 새 코드가 들어오도록 페이지도 새로고침한다
        }
      });
    } catch (e) { clearInterval(devTimer); }                      // 확장이 이미 다시 불러와졌다면 이 스크립트는 끝낸다
  }, 2000);

  ensureButton();
  new MutationObserver(ensureButton).observe(document.documentElement, { childList: true, subtree: false });
  const ensureTimer = setInterval(() => {
    if (!alive()) { clearInterval(ensureTimer); return; }
    ensureButton();
    if (frame && frame.classList.contains("open")) ensureFrame();
  }, 1000);
})();
