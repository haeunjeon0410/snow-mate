// SNOW:MATE: 영상 위 ? 버튼 → 질문 → 근거 있는 답.
// 호스트마다 영상과 재생 시점을 얻는 방법이 달라서 어댑터로 분리했다 (ADR-0001). 지금은 YouTube 하나.
(() => {
  const adapters = [
    {
      name: "youtube",
      match: () => location.hostname.endsWith("youtube.com") && location.pathname === "/watch",
      videoId: () => new URLSearchParams(location.search).get("v"),
      video: () => document.querySelector("video.html5-main-video") || document.querySelector("video"),
      mount: () => document.querySelector("#movie_player"),
    },
  ];
  const host = () => adapters.find((a) => a.match());

  const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };

  let panel, bodyEl, inputEl, timeEl, askedAt = 0;

  function ensureButton() {
    const h = host();
    if (!h) return;
    const mount = h.mount();
    if (!mount || mount.querySelector(".snowmate-btn")) return;
    const b = el("button", "snowmate-btn", "?");
    b.title = "SNOW:MATE에게 질문하기";
    b.addEventListener("click", (e) => { e.stopPropagation(); openPanel(); });
    mount.appendChild(b);
  }

  function buildPanel() {
    panel = el("div", "snowmate-panel");
    const head = el("div", "snowmate-head");
    head.appendChild(el("b", "", "SNOW:MATE"));
    timeEl = el("span", "snowmate-time");
    const close = el("button", "snowmate-close", "×");
    close.addEventListener("click", () => (panel.style.display = "none"));
    head.append(timeEl, close);
    bodyEl = el("div", "snowmate-body");
    const form = el("form", "snowmate-form");
    inputEl = el("input", "snowmate-input");
    inputEl.placeholder = "막힌 부분을 물어보세요";
    inputEl.maxLength = 500;
    const send = el("button", "snowmate-send", "보내기");
    send.type = "submit";
    form.append(inputEl, send);
    form.addEventListener("submit", (e) => { e.preventDefault(); submit(); });
    panel.append(head, bodyEl, form);
    document.body.appendChild(panel);
  }

  function openPanel() {
    const h = host();
    const v = h && h.video();
    if (!v) return;
    v.pause();
    askedAt = v.currentTime;
    if (!panel) buildPanel();
    panel.style.display = "flex";
    timeEl.textContent = `${fmt(askedAt)} 부근`;
    inputEl.focus();
  }

  function say(cls, node) {
    const m = el("div", `snowmate-msg ${cls}`);
    typeof node === "string" ? (m.textContent = node) : m.appendChild(node);
    bodyEl.appendChild(m);
    bodyEl.scrollTop = bodyEl.scrollHeight;
    return m;
  }

  // 답변 속 [S1] 표시를 눌러 이동할 수 있는 시점 버튼으로 바꾼다. 서버가 준 글은 textContent로만 넣는다.
  function answerNode(data) {
    const wrap = el("div");
    const byId = Object.fromEntries((data.sources || []).map((s) => [s.id, s]));
    data.answer.split(/(\[S\d+\])/).forEach((part) => {
      const m = part.match(/^\[S(\d+)\]$/);
      if (m && byId[m[1]]) wrap.appendChild(seekChip(byId[m[1]]));
      else if (!m) wrap.appendChild(document.createTextNode(part));
    });
    if (data.sources && data.sources.length) {
      const list = el("div", "snowmate-sources");
      data.sources.forEach((s) => {
        const row = el("div", "snowmate-source");
        row.append(seekChip(s), document.createTextNode(` ${s.text}`));
        list.appendChild(row);
      });
      wrap.appendChild(list);
    }
    return wrap;
  }

  function seekChip(s) {
    const c = el("button", "snowmate-chip", `▶ ${s.label}`);
    c.type = "button";
    c.addEventListener("click", () => {
      const v = host().video();
      if (v) { v.currentTime = s.start; v.play(); }
    });
    return c;
  }

  function draftNode(data) {
    const wrap = el("div");
    wrap.appendChild(document.createTextNode(data.answer));
    const ta = el("textarea", "snowmate-draft");
    ta.value = data.draft;
    const copy = el("button", "snowmate-send", "질문 복사");
    copy.type = "button";
    copy.addEventListener("click", () => navigator.clipboard.writeText(ta.value).then(() => (copy.textContent = "복사됨")));
    wrap.append(ta, copy);
    return wrap;
  }

  const ERRORS = {
    0: "서버에 연결하지 못했어요. 서버가 켜져 있는지 확인해 주세요.",
    404: "이 영상의 강의 내용이 아직 준비되지 않았어요.",
  };

  function submit() {
    const q = inputEl.value.trim();
    const h = host();
    if (!q || !h) return;
    inputEl.value = "";
    say("me", q);
    const thinking = say("bot", "찾는 중…");
    chrome.runtime.sendMessage(
      { type: "ask", payload: { video_id: h.videoId(), t: askedAt, question: q } },
      (res) => {
        thinking.remove();
        if (!res || !res.ok) return say("bot err", ERRORS[res ? res.status : 0] || `오류가 났어요. ${res && res.error || ""}`);
        say("bot", res.data.insufficient ? draftNode(res.data) : answerNode(res.data));
      }
    );
  }

  setInterval(ensureButton, 1000); // YouTube는 페이지를 새로고침하지 않고 영상을 바꾼다
  ensureButton();
})();
