// 질문창 화면. 확장 프로그램의 별도 프레임 안에서 돌기 때문에, 플레이어의 단축키 처리기가 여기의 키 입력을 가로챌 수 없다.
// 재생 시점과 영상 제어는 부모 페이지의 content.js가 맡고, 여기서는 postMessage로 주고받는다.
(() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  // 이 화면은 서버나 확장 API를 직접 부르지 않고 부모 페이지(content.js)와 postMessage로만 주고받는다.
  // 그래서 확장 주소에서 불러와도, 개발 중 개발 서버 주소에서 불러와도 똑같이 동작한다 (후자는 브라우저 도구로 화면을 확인하기 위한 것).
  const toParent = (msg) => window.parent.postMessage({ sm: 1, ...msg }, "*");
  const dlog = (msg) => toParent({ type: "dlog", msg: String(msg) });
  const pending = new Map();                           // 질문 번호 → 서버 이벤트 처리기
  let seq = 0;
  dlog(`panel loaded origin=${location.origin.slice(0, 24)} inFrame=${window.parent !== window}`);

  let askedAt = 0, videoId = null;
  const body = $("body"), input = $("input");
  let empty = $("empty");

  window.addEventListener("message", (e) => {
    if (e.source !== window.parent || !e.data || e.data.sm !== 1) return;
    dlog(`panel got ${e.data.type}`);
    if (e.data.type === "open") {
      askedAt = e.data.askedAt; videoId = e.data.videoId;
      input.focus();
    } else if (e.data.type === "notice") say("bot err", e.data.text);
    else if (e.data.type === "ask-event" && pending.has(e.data.id)) pending.get(e.data.id)(e.data.event, e.data.data);
  });

  $("close").addEventListener("click", () => toParent({ type: "close" }));

  $("form").addEventListener("submit", (e) => { e.preventDefault(); submit(); });
  // 긴 질문을 쓸 수 있게 입력칸이 늘어난다. Enter는 전송, Shift+Enter는 줄바꿈 (한글 입력 중의 Enter는 글자 확정이라 무시한다).
  const grow = () => { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 120)}px`; input.style.overflowY = input.scrollHeight > 120 ? "auto" : "hidden"; };
  input.addEventListener("input", grow);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); submit(); }
  });

  // 대화: 내 말은 오른쪽 말풍선, 조교(마스코트 프로필)의 말은 왼쪽 프로필과 함께. 이어지는 조교의 말에는 프로필을 한 번만 보인다.
  // 못 찾았거나 오류일 때는 프로필이 슬픈 얼굴로 바뀐다.
  function say(cls, node, mood) {
    if (empty) { empty.remove(); empty = null; }
    const mine = cls.includes("me"), row = el("div", `row ${mine ? "me" : "bot"}`);
    if (!mine) {
      const last = body.lastElementChild;
      if (last && last.classList.contains("bot")) row.classList.add("cont");
      const av = el("img", "avatar"); av.src = `img/${mood === "sad" || cls.includes("err") ? "mascot-sad" : "mascot"}.png`; av.alt = "";
      row.appendChild(av);
    }
    const m = el("div", `msg ${cls}`);
    typeof node === "string" ? (m.textContent = node) : m.appendChild(node);
    row.appendChild(m);
    body.appendChild(row);
    m.remove = () => row.remove();
    const toEnd = () => { body.scrollTop = body.scrollHeight; };
    toEnd();
    requestAnimationFrame(toEnd);               // 글꼴과 접힌 목록이 자리를 잡은 뒤 한 번 더 (아래쪽이 입력창에 가려지지 않게)
    return m;
  }

  function typing() { const t = el("div", "typing"); t.append(el("i"), el("i"), el("i")); return t; }

  // 근거 쪽(강의자료)을 누르면 그 쪽의 화면을 대화에 올린다 (조교가 교재를 캡처해서 보여 주는 느낌). 같은 쪽을 다시 누르면 올라온 것으로 이동한다.
  const slideShown = {};
  function showSlide(page) {
    if (slideShown[page] && slideShown[page].isConnected) { slideShown[page].scrollIntoView({ block: "nearest", behavior: "smooth" }); return; }
    const fig = el("figure", "slide"), holder = el("div", "slide-load", "강의자료를 불러오는 중");
    fig.append(holder, el("figcaption", null, `강의자료 ${page}쪽`));
    slideShown[page] = say("bot", fig);
    const id = ++seq;
    pending.set(id, (event, data) => {
      pending.delete(id);
      if (event !== "done" || !data || !data.url) { holder.textContent = "이 쪽의 화면을 불러오지 못했어요."; return; }
      const img = el("img"); img.alt = `강의자료 ${page}쪽`;
      img.addEventListener("load", () => { body.scrollTop = body.scrollHeight; });
      img.src = data.url;
      holder.replaceWith(img);
    });
    toParent({ type: "slide", id, videoId, page });
  }

  // 답을 읽기 좋게: 인용 표시([S1])는 본문에서 빼고, 문장마다 줄을 나누고, 첫 문장(핵심 답)만 굵게 보인다.
  // 어디서 나왔는지는 답 아래 한 줄(근거: 8쪽, 14쪽)로 모으고, 원문 발췌는 펼쳐서 본다. 서버가 준 글은 textContent로만 넣는다.
  function answerNode(data) {
    const wrap = el("div"), text = el("div", "text");
    const sentences = data.answer.replace(/\[S\d+\]/g, "").replace(/ {2,}/g, " ").trim().split(/(?<=[.!?])\s+/).filter(Boolean);
    sentences.forEach((t, i) => text.appendChild(el("p", i === 0 ? "lead" : "line", t)));
    wrap.appendChild(text);
    const cited = new Set([...data.answer.matchAll(/\[S(\d+)\]/g)].map((m) => Number(m[1])));
    const used = (data.sources || []).filter((s) => cited.has(s.id));
    const sources = used.length ? used : data.sources || [];
    if (sources.length) {
      const det = el("details", "sources");
      const sum = el("summary", "sources-sum");
      sum.append(el("span", "sources-label", "근거"));
      const seen = new Set();
      sources.forEach((s) => { if (!seen.has(s.label)) { seen.add(s.label); sum.appendChild(chip(s)); } });
      det.appendChild(sum);
      sources.forEach((s) => det.appendChild(el("div", "source", s.text)));
      wrap.appendChild(det);
    }
    return wrap;
  }

  // 교수님 설명(speech)은 그 시점으로 이동하는 버튼, 강의자료(slide)는 쪽수 표시.
  function chip(s) {
    if (s.kind === "slide") {
      const c = el("button", "chip chip-slide", s.label);
      c.type = "button"; c.title = "이 쪽 화면 보기";
      c.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); showSlide(s.page); });      // 펼치기 요약 안에 있어서 접힘이 바뀌지 않게 막는다
      return c;
    }
    const c = el("button", "chip", `▶ ${s.label}`);
    c.type = "button";
    c.addEventListener("click", () => toParent({ type: "seek", sec: s.start }));
    return c;
  }

  // 답을 못 찾았을 때: 교수님께 보낼 질문 초안. 학생이 고친 뒤 [교수님께 전달]을 눌렀을 때만 전달된다 (익명).
  function draftNode(data) {
    const wrap = el("div");
    wrap.appendChild(el("div", "text", data.answer));
    const ta = el("textarea", "draft");
    ta.value = data.draft;
    const note = el("div", "draft-note", "고쳐서 보낼 수 있어요. 이름과 학번은 저장하지 않고 익명으로 전달돼요.");
    const row = el("div", "draft-actions");
    const send = el("button", "action primary", "교수님께 전달");
    send.type = "button";
    send.addEventListener("click", () => {
      const text = ta.value.trim();
      if (!text) return;
      send.disabled = true;
      send.textContent = "전달 중…";
      const id = ++seq;
      pending.set(id, (event, d) => {
        pending.delete(id);
        if (event === "done") { send.textContent = "전달했어요"; ta.readOnly = true; note.textContent = "교수님께 익명으로 전달했어요."; }
        else { send.disabled = false; send.textContent = "교수님께 전달"; note.textContent = FORWARD_ERRORS[d.status] || "전달하지 못했어요. 잠시 뒤에 다시 눌러 주세요."; note.classList.add("err"); }
      });
      toParent({ type: "forward", id, payload: { video_id: videoId, t: askedAt, text } });
    });
    const copy = el("button", "action", "복사");
    copy.type = "button";
    copy.addEventListener("click", () => navigator.clipboard.writeText(ta.value).then(() => (copy.textContent = "복사했어요")).catch(() => { ta.select(); }));
    row.append(send, copy);
    wrap.append(ta, note, row);
    return wrap;
  }

  const FORWARD_ERRORS = { 0: "서버에 연결하지 못했어요.", 503: "개인정보를 가리지 못해서 전달하지 못했어요. 복사해서 직접 보내 주세요." };

  const ERRORS = {
    0: "서버에 연결하지 못했어요. 서버가 켜져 있는지 확인해 주세요.",
    404: "이 영상의 강의 내용이 아직 준비되지 않았어요.",
    429: "질문이 너무 많아요. 잠시 뒤에 다시 해 주세요.",
  };

  // 답이 만들어지는 동안 도착하는 글자를 바로 보여 주고, 끝나면 근거 칩이 달린 최종 모습으로 바꾼다.
  // 미리 보이는 글에서는 [S1] 같은 인용 표시를 숨긴다 (끝에서 칩으로 바뀐다).
  const preview = (t) => t.replace(/\[S\d+\]/g, "").replace(/\[S?\d*$/, "").replace(/ {2,}/g, " ");

  // 꼬리 질문: 직전 답을 바탕으로 다시 묻는다. 서버는 대화를 저장하지 않으므로 직전 질문·답(최대 2턴)을 우리가 보낸다.
  // 한 줄에 세 가지(더 쉽게, 예시로, 한 단계씩)와 다시 생성 아이콘만 둔다. 근거 다시 찾기는 접어 둔 근거와, 앞 개념은 효과가 약해서 뺐다 (facts F38).
  const FOLLOWUPS = [["easier", "더 쉽게"], ["example", "예시로"], ["steps", "한 단계씩"]];
  const REGEN_ICON = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/></svg>';
  let history = [];

  function followupRow(question, currentMode) {
    const row = el("div", "followups");
    FOLLOWUPS.forEach(([mode, label]) => {
      const b = el("button", "follow", label);
      b.type = "button";
      b.addEventListener("click", () => { row.remove(); send(question, mode, label); });
      row.appendChild(b);
    });
    // 다시 생성: 이 답을 지우고 같은 방식으로 새로 받는다 (새 질문으로 세지 않고 말풍선도 늘리지 않는다)
    const regen = el("button", "follow-icon");
    regen.type = "button";
    regen.title = "다시 생성";
    regen.setAttribute("aria-label", "다시 생성");
    regen.innerHTML = REGEN_ICON;
    regen.addEventListener("click", () => {
      const bubble = row.closest(".msg");
      if (bubble) bubble.remove();
      if (!currentMode) history = history.filter((h, i) => !(i === history.length - 1 && h.q === question));
      send(question, currentMode, null);
    });
    row.appendChild(regen);
    return row;
  }

  function submit() {
    const q = input.value.trim();
    if (!q || !videoId) return;
    input.value = "";
    grow();
    send(q, null, q);
  }

  function send(q, mode, shown) {
    document.querySelectorAll(".followups").forEach((r) => r.remove());      // 버튼은 가장 최근 답 아래에만 둔다
    if (shown) say("me", shown);
    const bubble = say("bot", typing());
    let textEl = null, acc = "", finished = false;
    dlog(`panel ask videoId=${videoId} t=${askedAt}`);
    const id = ++seq;
    const fail = (status, error) => { finished = true; pending.delete(id); bubble.remove(); say("bot err", ERRORS[status] || `오류가 났어요. ${error || ""}`); };
    pending.set(id, (event, data) => {
      if (event === "delta") {
        acc += data.t;
        if (!textEl) { bubble.replaceChildren(); textEl = el("div", "text"); bubble.appendChild(textEl); }
        textEl.textContent = preview(acc);
        body.scrollTop = body.scrollHeight;
      } else if (event === "done") {
        finished = true;
        bubble.remove();
        pending.delete(id);
        if (data.insufficient) say("bot", draftNode(data), "sad");
        else {
          const node = answerNode(data);
          if (!mode) history = [...history, { q, a: data.answer.replace(/\[S\d+\]/g, "").trim() }].slice(-2);
          node.appendChild(followupRow(q, mode));
          say("bot", node);
        }
      } else if (event === "error") {
        fail(data.status, data.error);
      }
    });
    toParent({ type: "ask", id, payload: { video_id: videoId, t: askedAt, question: q, mode, history } });
  }
})();
