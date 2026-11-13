// SNOW:MATE: 영상 위 ? 버튼 → 질문 → 근거 있는 답.
// SNOWBOARD 강의 영상은 cmaker.sookmyung.ac.kr/em/<영상ID> 문서 안(iframe)에서 재생되어서, 이 스크립트를 그 문서에 직접 넣는다.
// 호스트마다 영상과 재생 시점을 얻는 방법이 다르므로 어댑터로 분리해 두었다 (ADR-0001).
(() => {
  const snowboard = {
    videoId: () => (location.pathname.match(/\/em\/([^/?#]+)/) || [])[1],
    // 영상은 main.mp4(메인)와 sub.mp4(보조) 두 개가 같은 시간축으로 재생된다. 메인이 있으면 그것을 쓴다.
    video: () => {
      const vs = [...document.querySelectorAll("video")].filter((v) => /media_files\/(main|sub)\.mp4/.test(v.currentSrc || ""));
      return vs.find((v) => /main\.mp4/.test(v.currentSrc)) || vs[0] || null;
    },
  };
  const host = snowboard;

  const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };

  let panel, bodyEl, inputEl, timeEl, askedAt = 0;

  function ensureButton() {
    if (!document.body || document.querySelector(".snowmate-btn")) return;
    const b = el("button", "snowmate-btn", "?");
    b.title = "SNOW:MATE에게 질문하기";
    b.addEventListener("click", (e) => { e.stopPropagation(); openPanel(); });
    document.body.appendChild(b);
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
    const v = host.video();
    if (v) v.pause();
    askedAt = v ? v.currentTime : 0;
    if (!panel) buildPanel();
    panel.style.display = "flex";
    timeEl.textContent = v ? `${fmt(askedAt)} 부근` : "영상 재생 전";
    inputEl.focus();
  }

  function say(cls, node) {
    const m = el("div", `snowmate-msg ${cls}`);
    typeof node === "string" ? (m.textContent = node) : m.appendChild(node);
    bodyEl.appendChild(m);
    bodyEl.scrollTop = bodyEl.scrollHeight;
    return m;
  }

  // 답변 속 [S1] 표시를 근거 버튼으로 바꾼다. 서버가 준 글은 textContent로만 넣는다.
  function answerNode(data) {
    const wrap = el("div");
    const byId = Object.fromEntries((data.sources || []).map((s) => [s.id, s]));
    data.answer.split(/(\[S\d+\])/).forEach((part) => {
      const m = part.match(/^\[S(\d+)\]$/);
      if (m && byId[m[1]]) wrap.appendChild(chip(byId[m[1]]));
      else if (!m) wrap.appendChild(document.createTextNode(part));
    });
    if (data.sources && data.sources.length) {
      const list = el("div", "snowmate-sources");
      data.sources.forEach((s) => {
        const row = el("div", "snowmate-source");
        row.append(chip(s), document.createTextNode(` ${s.text}`));
        list.appendChild(row);
      });
      wrap.appendChild(list);
    }
    return wrap;
  }

  // 교수님 설명(speech)은 그 시점으로 이동하는 버튼, 강의자료(slide)는 쪽수 표시.
  function chip(s) {
    if (s.kind === "slide") return el("span", "snowmate-chip snowmate-chip-slide", `📄 ${s.label}`);
    const c = el("button", "snowmate-chip", `▶ ${s.label}`);
    c.type = "button";
    c.addEventListener("click", () => seekTo(s.start));
    return c;
  }

  function seekTo(sec) {
    const v = host.video();
    if (!v) return;
    v.currentTime = sec;
    v.play();
    // 이 플레이어는 앞으로 건너뛰기가 제한될 수 있어서(seekLimited), 이동이 안 되면 알려 준다.
    setTimeout(() => {
      if (Math.abs(v.currentTime - sec) > 5) say("bot err", "이 영상은 그 시점으로 바로 이동할 수 없어요. 직접 이동해 주세요.");
    }, 800);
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
    const id = host.videoId();
    if (!q || !id) return;
    inputEl.value = "";
    say("me", q);
    const thinking = say("bot", "찾는 중…");
    chrome.runtime.sendMessage({ type: "ask", payload: { video_id: id, t: askedAt, question: q } }, (res) => {
      thinking.remove();
      if (!res || !res.ok) return say("bot err", ERRORS[res ? res.status : 0] || `오류가 났어요. ${(res && res.error) || ""}`);
      say("bot", res.data.insufficient ? draftNode(res.data) : answerNode(res.data));
    });
  }

  ensureButton();
  new MutationObserver(ensureButton).observe(document.documentElement, { childList: true, subtree: false });
})();
