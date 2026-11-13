// 질문창 화면. 확장 프로그램의 별도 프레임 안에서 돌기 때문에, 플레이어의 단축키 처리기가 여기의 키 입력을 가로챌 수 없다.
// 재생 시점과 영상 제어는 부모 페이지의 content.js가 맡고, 여기서는 postMessage로 주고받는다.
(() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  const toParent = (msg) => window.parent.postMessage({ sm: 1, ...msg }, "*");

  let askedAt = 0, videoId = null;
  const body = $("body"), input = $("input"), sub = $("sub");
  let empty = $("empty");

  window.addEventListener("message", (e) => {
    if (e.source !== window.parent || !e.data || e.data.sm !== 1) return;
    if (e.data.type === "open") {
      askedAt = e.data.askedAt; videoId = e.data.videoId;
      sub.textContent = `${fmt(askedAt)} 부근에서 질문`;
      input.focus();
    } else if (e.data.type === "state") {
      $("wide").textContent = e.data.wide ? "⤡" : "⤢";
      $("wide").title = e.data.wide ? "작게" : "펼치기";
      $("min").textContent = e.data.min ? "+" : "–";
      $("min").title = e.data.min ? "펼치기" : "접기";
    } else if (e.data.type === "notice") say("bot err", e.data.text);
  });

  $("close").addEventListener("click", () => toParent({ type: "close" }));
  $("min").addEventListener("click", () => toParent({ type: "minimize" }));
  $("wide").addEventListener("click", () => toParent({ type: "wide" }));

  // 머리글을 잡아 끌면 부모 페이지의 프레임을 옮긴다. 배치(슬라이드, 교수님 얼굴)는 강의마다 다르고 바뀔 수 있어서 위치는 학생이 정한다.
  // 프레임이 움직여도 화면 전체 좌표(screenX/Y)는 변하지 않으므로 그 차이를 보낸다.
  const head = document.querySelector(".head");
  let last = null;
  head.addEventListener("pointerdown", (e) => { if (e.target.closest("button")) return; head.setPointerCapture(e.pointerId); last = { x: e.screenX, y: e.screenY }; });
  head.addEventListener("pointermove", (e) => {
    if (!last) return;
    toParent({ type: "drag", dx: e.screenX - last.x, dy: e.screenY - last.y });
    last = { x: e.screenX, y: e.screenY };
  });
  ["pointerup", "pointercancel"].forEach((t) => head.addEventListener(t, () => { if (last) toParent({ type: "dragend" }); last = null; }));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") toParent({ type: "close" }); });
  $("form").addEventListener("submit", (e) => { e.preventDefault(); submit(); });
  // 긴 질문을 쓸 수 있게 입력칸이 늘어난다. Enter는 전송, Shift+Enter는 줄바꿈 (한글 입력 중의 Enter는 글자 확정이라 무시한다).
  const grow = () => { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 120)}px`; input.style.overflowY = input.scrollHeight > 120 ? "auto" : "hidden"; };
  input.addEventListener("input", grow);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); submit(); }
  });

  function say(cls, node) {
    if (empty) { empty.remove(); empty = null; }
    const m = el("div", `msg ${cls}`);
    typeof node === "string" ? (m.textContent = node) : m.appendChild(node);
    body.appendChild(m);
    body.scrollTop = body.scrollHeight;
    return m;
  }

  function typing() { const t = el("div", "typing"); t.append(el("i"), el("i"), el("i")); return t; }

  // 답변 속 [S1] 표시를 근거 버튼으로 바꾼다. 서버가 준 글은 textContent로만 넣는다.
  function answerNode(data) {
    const wrap = el("div"), text = el("div", "text");
    const byId = Object.fromEntries((data.sources || []).map((s) => [s.id, s]));
    data.answer.split(/(\[S\d+\])/).forEach((part) => {
      const m = part.match(/^\[S(\d+)\]$/);
      if (m && byId[m[1]]) text.appendChild(chip(byId[m[1]]));
      else if (!m) text.appendChild(document.createTextNode(part));
    });
    wrap.appendChild(text);
    if (data.answer.length > 140 || (data.sources || []).length > 2) {
      const more = el("button", "action more", "펼쳐서 보기");
      more.type = "button";
      more.addEventListener("click", () => toParent({ type: "wide", on: true }));
      wrap.appendChild(more);
    }
    if (data.sources && data.sources.length) {
      const list = el("div", "sources");
      list.appendChild(el("div", "sources-label", "근거"));
      data.sources.forEach((s) => {
        const row = el("div", "source");
        row.append(chip(s), el("span", "source-text", s.text));
        list.appendChild(row);
      });
      wrap.appendChild(list);
    }
    return wrap;
  }

  // 교수님 설명(speech)은 그 시점으로 이동하는 버튼, 강의자료(slide)는 쪽수 표시.
  function chip(s) {
    if (s.kind === "slide") return el("span", "chip chip-slide", s.label);
    const c = el("button", "chip", `▶ ${s.label}`);
    c.type = "button";
    c.addEventListener("click", () => toParent({ type: "seek", sec: s.start }));
    return c;
  }

  function draftNode(data) {
    const wrap = el("div");
    wrap.appendChild(el("div", "text", data.answer));
    const ta = el("textarea", "draft");
    ta.value = data.draft;
    const copy = el("button", "action", "질문 복사하기");
    copy.type = "button";
    copy.addEventListener("click", () => navigator.clipboard.writeText(ta.value).then(() => (copy.textContent = "복사됐어요")).catch(() => { ta.select(); }));
    wrap.append(ta, copy);
    return wrap;
  }

  const ERRORS = {
    0: "서버에 연결하지 못했어요. 서버가 켜져 있는지 확인해 주세요.",
    404: "이 영상의 강의 내용이 아직 준비되지 않았어요.",
  };

  function submit() {
    const q = input.value.trim();
    if (!q || !videoId) return;
    input.value = "";
    grow();
    say("me", q);
    const thinking = say("bot", typing());
    chrome.runtime.sendMessage({ type: "ask", payload: { video_id: videoId, t: askedAt, question: q } }, (res) => {
      thinking.remove();
      if (!res || !res.ok) return say("bot err", ERRORS[res ? res.status : 0] || `오류가 났어요. ${(res && res.error) || ""}`);
      say("bot", res.data.insufficient ? draftNode(res.data) : answerNode(res.data));
    });
  }
})();
