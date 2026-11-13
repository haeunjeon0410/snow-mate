// 질문창 화면. 확장 프로그램의 별도 프레임 안에서 돌기 때문에, 플레이어의 단축키 처리기가 여기의 키 입력을 가로챌 수 없다.
// 재생 시점과 영상 제어는 부모 페이지의 content.js가 맡고, 여기서는 postMessage로 주고받는다.
(() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const dlog = (msg) => { try { chrome.runtime.sendMessage({ type: "dev-log", src: "panel", msg: String(msg) }); } catch (e) { /* 무시 */ } };
  dlog(`panel loaded origin=${location.origin.slice(0, 20)} inFrame=${window.parent !== window}`);
  const toParent = (msg) => window.parent.postMessage({ sm: 1, ...msg }, "*");

  let askedAt = 0, videoId = null;
  const body = $("body"), input = $("input");
  let empty = $("empty");

  window.addEventListener("message", (e) => {
    if (e.source !== window.parent || !e.data || e.data.sm !== 1) return;
    dlog(`panel got ${e.data.type}`);
    if (e.data.type === "open") {
      askedAt = e.data.askedAt; videoId = e.data.videoId;
      input.focus();
    } else if (e.data.type === "state") {
      $("wide").textContent = e.data.wide ? "⤡" : "⤢";
      $("wide").title = e.data.wide ? "작게" : "펼치기";
    } else if (e.data.type === "notice") say("bot err", e.data.text);
  });

  $("close").addEventListener("click", () => toParent({ type: "close" }));
  $("wide").addEventListener("click", () => toParent({ type: "wide" }));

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

  // 답이 만들어지는 동안 도착하는 글자를 바로 보여 주고, 끝나면 근거 칩이 달린 최종 모습으로 바꾼다.
  // 미리 보이는 글에서는 [S1] 같은 인용 표시를 숨긴다 (끝에서 칩으로 바뀐다).
  const preview = (t) => t.replace(/\[S\d+\]/g, "").replace(/\[S?\d*$/, "").replace(/ {2,}/g, " ");

  function submit() {
    const q = input.value.trim();
    if (!q || !videoId) return;
    input.value = "";
    grow();
    say("me", q);
    const bubble = say("bot", typing());
    let textEl = null, acc = "", finished = false;
    dlog(`panel ask videoId=${videoId} t=${askedAt}`);
    const port = chrome.runtime.connect({ name: "ask-stream" });
    const fail = (status, error) => { finished = true; bubble.remove(); say("bot err", ERRORS[status] || `오류가 났어요. ${error || ""}`); port.disconnect(); };
    port.onMessage.addListener(({ event, data }) => {
      if (event === "delta") {
        acc += data.t;
        if (!textEl) { bubble.replaceChildren(); textEl = el("div", "text"); bubble.appendChild(textEl); }
        textEl.textContent = preview(acc);
        body.scrollTop = body.scrollHeight;
      } else if (event === "done") {
        finished = true;
        bubble.remove();
        say("bot", data.insufficient ? draftNode(data) : answerNode(data));
        port.disconnect();
      } else if (event === "error") {
        fail(data.status, data.error);
      }
    });
    port.onDisconnect.addListener(() => { if (!finished) fail(0, ""); });
    port.postMessage({ video_id: videoId, t: askedAt, question: q });
  }
})();
