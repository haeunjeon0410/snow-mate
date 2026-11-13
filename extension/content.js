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

  const toPanel = (msg) => frame && frame.contentWindow && frame.contentWindow.postMessage({ sm: 1, ...msg }, EXT_ORIGIN);

  function ensureButton() {
    if (!document.body || document.querySelector(".snowmate-btn")) return;
    const b = document.createElement("button");
    b.className = "snowmate-btn";
    b.type = "button";
    b.textContent = "?";
    b.title = "SNOW:MATE에게 질문하기";
    b.addEventListener("click", (e) => { e.stopPropagation(); openPanel(); });
    document.body.appendChild(b);
  }

  function ensureFrame() {
    if (frame) return;
    frame = document.createElement("iframe");
    frame.className = "snowmate-frame";
    frame.src = chrome.runtime.getURL("panel.html");
    frame.title = "SNOW:MATE";
    document.body.appendChild(frame);
  }

  function openPanel() {
    if (host.playing()) host.toggle();                 // 플레이어의 멈춤 버튼을 눌러 화면과 영상이 같이 멈춘다
    const askedAt = host.seconds();
    ensureFrame();
    frame.classList.add("open");
    // 프레임이 처음 열릴 때는 불러오는 중일 수 있어서 로드가 끝난 뒤에도 한 번 더 보낸다
    const send = () => toPanel({ type: "open", askedAt, videoId: host.videoId() });
    send();
    frame.addEventListener("load", send, { once: true });
  }

  function seekTo(sec) {
    host.seek(sec);
    if (!host.playing()) host.toggle();
    // 이 플레이어는 건너뛰기가 제한될 수 있어서, 이동이 안 되면 알려 준다.
    setTimeout(() => {
      if (Math.abs(host.seconds() - sec) > 5) toPanel({ type: "notice", text: "이 영상은 그 시점으로 바로 이동할 수 없어요. 직접 이동해 주세요." });
    }, 900);
  }

  window.addEventListener("message", (e) => {
    if (!frame || e.source !== frame.contentWindow || e.origin !== EXT_ORIGIN || !e.data || e.data.sm !== 1) return;
    if (e.data.type === "close") frame.classList.remove("open");
    else if (e.data.type === "seek" && Number.isFinite(e.data.sec)) seekTo(e.data.sec);
  });

  ensureButton();
  new MutationObserver(ensureButton).observe(document.documentElement, { childList: true, subtree: false });
})();
