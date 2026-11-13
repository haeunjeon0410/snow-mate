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

  // 플레이어의 전체화면은 #viewer-root 요소 하나만 전체화면으로 만든다. body에 붙이면 전체화면에서 버튼과 질문창이 사라지므로
  // 전체화면 요소 안에 붙인다. 플레이어가 화면을 다시 그려 우리 요소를 지울 수 있어서 1초마다 확인한다.
  const mountPoint = () => document.getElementById("viewer-root") || document.body;

  const toPanel = (msg) => frame && frame.contentWindow && frame.contentWindow.postMessage({ sm: 1, ...msg }, EXT_ORIGIN);

  function ensureButton() {
    if (!document.body) return;
    const old = document.querySelector(".snowmate-btn");
    if (old && old.parentElement === mountPoint()) return;
    if (old) old.remove();
    const b = document.createElement("button");
    b.className = "snowmate-btn";
    b.type = "button";
    b.textContent = "?";
    b.title = "SNOW:MATE에게 질문하기";
    b.addEventListener("click", (e) => { e.stopPropagation(); openPanel(); });
    mountPoint().appendChild(b);
  }

  function ensureFrame() {
    if (frame && frame.isConnected && frame.parentElement === mountPoint()) return;
    const wasOpen = frame && frame.classList.contains("open");
    if (frame) frame.remove();
    frame = document.createElement("iframe");
    frame.className = "snowmate-frame" + (wasOpen ? " open" : "");
    frame.src = chrome.runtime.getURL("panel.html");
    frame.title = "SNOW:MATE";
    mountPoint().appendChild(frame);
  }

  // 질문할 때 중요한 건 슬라이드이고 교수님 얼굴은 가장 덜 중요하다. 그래서 질문창을 교수님 칸에 맞춰 얹어 슬라이드를 가리지 않는다.
  // 영상 크기는 건드리지 않으므로 전체화면에서도 같은 모양이다. 교수님 칸을 못 찾으면 오른쪽에 붙인다.
  function place() {
    const col = document.querySelector(".vc-vplay-right-video-container");
    const r = col && col.getBoundingClientRect();
    const fits = r && r.width >= 300 && r.right <= window.innerWidth + 1;
    frame.style.width = fits ? `${Math.min(r.width, 440)}px` : "360px";
    frame.style.right = fits ? `${Math.max(0, window.innerWidth - r.right)}px` : "16px";
  }

  function openPanel() {
    if (host.playing()) { host.toggle(); pausedByUs = true; }   // 플레이어의 멈춤 버튼을 눌러 화면과 영상이 같이 멈춘다
    const askedAt = host.seconds();
    ensureFrame();
    place();
    frame.classList.add("open");
    // 프레임이 처음 열릴 때는 불러오는 중일 수 있어서 로드가 끝난 뒤에도 한 번 더 보낸다
    const send = () => toPanel({ type: "open", askedAt, videoId: host.videoId() });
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
    if (e.data.type === "close") {
      frame.classList.remove("open");
      if (pausedByUs && !host.playing()) host.toggle();   // 보던 중에 눌렀다면 이어서 재생
      pausedByUs = false;
    }
    else if (e.data.type === "seek" && Number.isFinite(e.data.sec)) seekTo(e.data.sec);
  });

  ensureButton();
  new MutationObserver(ensureButton).observe(document.documentElement, { childList: true, subtree: false });
  setInterval(() => { ensureButton(); if (frame && frame.classList.contains("open")) { ensureFrame(); place(); } }, 1000);
})();
