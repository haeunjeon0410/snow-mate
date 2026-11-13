// SNOW:MATE: 영상 위 ? 버튼 → 질문 → 근거 있는 답.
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

  const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };

  let panel, bodyEl, inputEl, subEl, emptyEl, askedAt = 0;

  function ensureButton() {
    if (!document.body || document.querySelector(".snowmate-btn")) return;
    const b = el("button", "snowmate-btn", "?");
    b.type = "button";
    b.title = "SNOW:MATE에게 질문하기";
    b.addEventListener("click", (e) => { e.stopPropagation(); openPanel(); });
    document.body.appendChild(b);
  }

  function buildPanel() {
    panel = el("div", "snowmate-panel");
    const head = el("div", "snowmate-head");
    const titles = el("div", "snowmate-titles");
    titles.appendChild(el("div", "snowmate-title", "SNOW:MATE"));
    subEl = el("div", "snowmate-sub");
    titles.appendChild(subEl);
    const close = el("button", "snowmate-close", "×");
    close.type = "button";
    close.title = "닫기";
    close.addEventListener("click", closePanel);
    head.append(titles, close);

    bodyEl = el("div", "snowmate-body");
    emptyEl = el("div", "snowmate-empty");
    emptyEl.append(el("div", "snowmate-empty-title", "막힌 부분을 물어보세요"), el("div", "snowmate-empty-text", "지금 보던 위치와 강의자료를 근거로 답해요."));
    bodyEl.appendChild(emptyEl);

    const form = el("form", "snowmate-form");
    inputEl = el("input", "snowmate-input");
    inputEl.placeholder = "질문을 입력하세요";
    inputEl.maxLength = 500;
    const send = el("button", "snowmate-send");
    send.type = "submit";
    send.title = "보내기";
    send.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M3 11.5 20 4l-6.5 16-2.8-6.2L3 11.5z" fill="currentColor"/></svg>';
    form.append(inputEl, send);
    form.addEventListener("submit", (e) => { e.preventDefault(); submit(); });
    panel.addEventListener("keydown", (e) => { if (e.key === "Escape") closePanel(); });
    panel.append(head, bodyEl, form);
    document.body.appendChild(panel);
  }

  function openPanel() {
    if (host.playing()) host.toggle();              // 플레이어의 멈춤 버튼을 눌러 화면과 영상이 같이 멈춘다
    askedAt = host.seconds();
    if (!panel) buildPanel();
    panel.classList.add("open");
    subEl.textContent = `${fmt(askedAt)} 부근에서 질문`;
    inputEl.focus();
  }

  function closePanel() { panel.classList.remove("open"); }

  function say(cls, node) {
    if (emptyEl) { emptyEl.remove(); emptyEl = null; }
    const m = el("div", `snowmate-msg ${cls}`);
    typeof node === "string" ? (m.textContent = node) : m.appendChild(node);
    bodyEl.appendChild(m);
    bodyEl.scrollTop = bodyEl.scrollHeight;
    return m;
  }

  function typing() {
    const t = el("div", "snowmate-typing");
    t.append(el("i"), el("i"), el("i"));
    return t;
  }

  // 답변 속 [S1] 표시를 근거 버튼으로 바꾼다. 서버가 준 글은 textContent로만 넣는다.
  function answerNode(data) {
    const wrap = el("div");
    const text = el("div", "snowmate-text");
    const byId = Object.fromEntries((data.sources || []).map((s) => [s.id, s]));
    data.answer.split(/(\[S\d+\])/).forEach((part) => {
      const m = part.match(/^\[S(\d+)\]$/);
      if (m && byId[m[1]]) text.appendChild(chip(byId[m[1]]));
      else if (!m) text.appendChild(document.createTextNode(part));
    });
    wrap.appendChild(text);
    if (data.sources && data.sources.length) {
      const list = el("div", "snowmate-sources");
      list.appendChild(el("div", "snowmate-sources-label", "근거"));
      data.sources.forEach((s) => {
        const row = el("div", "snowmate-source");
        row.append(chip(s), el("span", "snowmate-source-text", s.text));
        list.appendChild(row);
      });
      wrap.appendChild(list);
    }
    return wrap;
  }

  // 교수님 설명(speech)은 그 시점으로 이동하는 버튼, 강의자료(slide)는 쪽수 표시.
  function chip(s) {
    if (s.kind === "slide") return el("span", "snowmate-chip snowmate-chip-slide", `${s.label}`);
    const c = el("button", "snowmate-chip", `▶ ${s.label}`);
    c.type = "button";
    c.addEventListener("click", () => seekTo(s.start));
    return c;
  }

  function seekTo(sec) {
    host.seek(sec);
    if (!host.playing()) host.toggle();
    // 이 플레이어는 건너뛰기가 제한될 수 있어서, 이동이 안 되면 알려 준다.
    setTimeout(() => {
      if (Math.abs(host.seconds() - sec) > 5) say("bot err", "이 영상은 그 시점으로 바로 이동할 수 없어요. 직접 이동해 주세요.");
    }, 900);
  }

  function draftNode(data) {
    const wrap = el("div");
    wrap.appendChild(el("div", "snowmate-text", data.answer));
    const ta = el("textarea", "snowmate-draft");
    ta.value = data.draft;
    const copy = el("button", "snowmate-action", "질문 복사하기");
    copy.type = "button";
    copy.addEventListener("click", () => navigator.clipboard.writeText(ta.value).then(() => (copy.textContent = "복사됐어요")));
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
    const thinking = say("bot", typing());
    chrome.runtime.sendMessage({ type: "ask", payload: { video_id: id, t: askedAt, question: q } }, (res) => {
      thinking.remove();
      if (!res || !res.ok) return say("bot err", ERRORS[res ? res.status : 0] || `오류가 났어요. ${(res && res.error) || ""}`);
      say("bot", res.data.insufficient ? draftNode(res.data) : answerNode(res.data));
    });
  }

  ensureButton();
  new MutationObserver(ensureButton).observe(document.documentElement, { childList: true, subtree: false });
})();
