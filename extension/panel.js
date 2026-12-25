// 질문창 화면. 확장 프로그램의 별도 프레임 안에서 돌기 때문에, 플레이어의 단축키 처리기가 여기의 키 입력을 가로챌 수 없다.
// 재생 시점과 영상 제어는 부모 페이지의 content.js가 맡고, 여기서는 postMessage로 주고받는다.
(() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  // 이 화면은 서버나 확장 API를 직접 부르지 않고 부모 페이지(content.js)와 postMessage로만 주고받는다.
  // 그래서 확장 주소에서 불러와도, 개발 중 개발 서버 주소에서 불러와도 똑같이 동작한다 (후자는 브라우저 도구로 화면을 확인하기 위한 것).
  const PARENT = (location.ancestorOrigins && location.ancestorOrigins[0]) || "*";          // 부모(영상 플레이어) 주소에만 보낸다: 다른 주소의 프레임이 질문을 엿듣지 못하게. 개발용 단독 화면은 부모가 자기 자신이다
  const toParent = (msg) => window.parent.postMessage({ sm: 1, ...msg }, PARENT);
  const dlog = (msg) => toParent({ type: "dlog", msg: String(msg) });
  const pending = new Map();                           // 질문 번호 → 서버 이벤트 처리기
  let seq = 0;
  dlog(`panel loaded origin=${location.origin.slice(0, 24)} inFrame=${window.parent !== window}`);

  let askedAt = 0, videoId = null, liveAt = null;
  let home = null;                                     // 강좌 홈에서 연 질문창이면 {id, title, videos: 열 수 있는 영상 번호들} (spec 14). 영상 시점과 복습 아이콘이 없다
  const body = $("body"), input = $("input");
  let empty = $("empty");

  // 강좌 홈의 첫 화면: 강의 안의 첫 화면(마스코트와 한 줄)에 자주 묻는 것 세 가지를 작은 단추로 더한다 (누르면 그 질문을 보낸다). 공지사항·강의계획서를 근거로 답하는 질문들이다.
  const STARTERS = [["시험 일정", "시험 일정이 어떻게 되나요?"], ["평가 기준", "성적 평가 기준이 어떻게 되나요?"], ["최근 공지", "최근 공지사항을 알려 주세요"]];
  function setHome(course) {
    if (!course || home) return;
    home = { id: String(course.id), title: String(course.title || ""), videos: new Set(Array.isArray(course.videos) ? course.videos.map(String) : []) };
    document.body.classList.add("home");
    $("sup").hidden = true;
    if (!empty) return;
    empty.querySelector(".empty-title").textContent = "이 강좌에 대해 물어보세요";
    const row = el("div", "starters");
    STARTERS.forEach(([label, q]) => { const b = el("button", "starter", label); b.type = "button"; b.addEventListener("click", () => send(q, null, q)); row.appendChild(b); });
    empty.appendChild(row);
    watchSize();
  }
  // 강좌 홈의 질문창은 마스코트의 말풍선이라 내용만큼만 크다(강좌 화면을 가리지 않게, 하은 님 11/25): 필요한 높이를 부모에게 알리면 부모가 그만큼 키운다(상한은 부모의 CSS).
  let sizeRaf = 0;
  function reportSize() {
    if (!home || sizeRaf) return;
    sizeRaf = requestAnimationFrame(() => {
      sizeRaf = 0;
      const last = body.lastElementChild;
      const pad = (e, side) => parseFloat(getComputedStyle(e)[side]) || 0;
      const content = last ? last.offsetTop + last.offsetHeight - body.offsetTop + pad(last, "marginBottom") + pad(body, "paddingBottom") : 0;      // 대화의 마지막 요소 아래(여백까지). 어림값(+12)을 쓰면 2px 모자라 빈 창에 스크롤바가 생겼다
      toParent({ type: "size", h: Math.ceil(body.offsetTop + content + $("form").offsetHeight) });
    });
  }
  function watchSize() {
    new MutationObserver(reportSize).observe(body, { childList: true, subtree: true, characterData: true });
    body.addEventListener("load", reportSize, true);                  // 쪽 화면 그림이 올라온 뒤
    body.addEventListener("toggle", reportSize, true);                // 근거를 펼치고 접을 때
    input.addEventListener("input", reportSize);
    // 글꼴(Pretendard)이 늦게 오면 처음에는 대체 글꼴로 재서 단추 줄이 두 줄로 감긴 높이를 알리고 그대로 남았다(빈 창 252 → 286px, 전체 E2E 11/25). 글꼴이 오면 다시 잰다.
    if (document.fonts) { document.fonts.ready.then(reportSize); document.fonts.addEventListener("loadingdone", reportSize); }
    if (window.ResizeObserver && empty) new ResizeObserver(reportSize).observe(empty);
    reportSize();
  }

  // 교수님 설명이 준비된 영상이면 첫 화면의 마스코트가 기뻐한다. 전용 그림이 없으면 기본 마스코트를 그대로 쓴다.
  function setReady(on) {
    if (!on || !empty || empty.classList.contains("ready")) return;
    const m = empty.querySelector(".empty-mascot");
    empty.classList.add("ready");
    if (m) { m.addEventListener("error", () => { m.src = "img/mascot.png"; }, { once: true }); m.src = "img/mascot-done.png"; }
  }

  window.addEventListener("message", (e) => {
    if (e.source !== window.parent || (PARENT !== "*" && e.origin !== PARENT) || !e.data || e.data.sm !== 1) return;
    dlog(`panel got ${e.data.type}`);
    if (e.data.type === "open") {
      askedAt = e.data.askedAt; videoId = e.data.videoId; liveAt = null;
      setHome(e.data.course);
      if (home && e.data.course && Array.isArray(e.data.course.videos)) home.videos = new Set(e.data.course.videos.map(String));
      setReady(!!e.data.lectureReady);
      setOwn(e.data.own);
      if (e.data.recap) setRecap(e.data.recap);
      const sh = e.data.sheet;
      if (sh && sh.view === "recap" && sh.id !== sheetShown) { sheetShown = sh.id; openRecap(sh.data); }        // 돌아보기 말풍선을 눌러 열었다 (같은 요청은 한 번만)
      if (sheet.hidden) input.focus();
    } else if (e.data.type === "time" && Number.isFinite(e.data.sec)) liveAt = e.data.sec;
    else if (e.data.type === "own") setOwn(e.data.own);
    else if (e.data.type === "recap") setRecap(e.data.data);
    else if (e.data.type === "esc") onEsc();
    else if (e.data.type === "notice") say("bot err", e.data.text);
    else if (e.data.type === "toast" && typeof e.data.text === "string") api.toast(e.data.text);
    else if (e.data.type === "ask-event" && pending.has(e.data.id)) pending.get(e.data.id)(e.data.event, e.data.data);
  });

  $("close").appendChild(SMI("x", 18));
  $("close").addEventListener("click", () => toParent({ type: "close" }));
  // 복습 아이콘 (11/27): 이 강의에 올린 보충 자료, 지난 강의 보충 자료, 지난 강의에서 많이 나온 질문을 한 시트에. 보충 자료가 없어도 많이 나온 질문이 있으면 보인다 (FAQ는 많이 나온 질문과 겹쳐 뺐다)
  let ownSup = null, lastRecap = null;
  $("sup").appendChild(SMI("file", 16));
  $("sup").addEventListener("click", () => (!sheet.hidden && $("sup").classList.contains("on") ? closeSheet() : openReview()));
  const hasRecap = () => !!lastRecap && ((lastRecap.items || []).length > 0 || (lastRecap.supplements || []).length > 0);
  const syncSup = () => { $("sup").hidden = !!home || !(ownSup || hasRecap()); };
  function setOwn(list) {
    ownSup = Array.isArray(list) && list[0] && list[0].slide_id ? list[0] : null;
    syncSup();
  }
  function setRecap(data) { lastRecap = data && typeof data === "object" ? data : null; syncSup(); }
  const markSheet = (on) => $("sup").classList.toggle("on", on);                                                            // 한 번 연 복습 시트: 주제를 눌러 질문한 뒤에도 머리글 「복습」으로 다시 연다 (돌아갈 길이 없던 것)
  const onEsc = () => { if (!sheet.hidden) closeSheet(); else toParent({ type: "close" }); };          // Esc: 시트가 열려 있으면 대화로, 아니면 질문창을 닫는다 (초점이 플레이어에 있을 때는 부모가 "esc"로 넘겨 준다)
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") onEsc(); });

  // ---- 질문창 위에 얹는 시트: 복습. 머리글 아래를 덮고, 뒤로 가기·Esc로 대화로 돌아간다 (따로 옆 패널을 띄우지 않는다) ----
  const sheet = $("sheet"), sheetBody = $("sheetBody"), sheetTitle = $("sheetTitle");
  function closeSheet() { sheet.hidden = true; markSheet(false); input.focus(); }
  $("sheetBack").appendChild(SMI("arrow-left", 16));
  $("sheetBack").addEventListener("click", closeSheet);

  // 지난 강의 돌아보기 (ADR-0042): 바로 앞 강의에서 많이 물어본 주제와 그 질문. 누르면 대화로 돌아가 그 질문을 묻는다.
  let sheetShown = 0;
  function supCard(s) {                                                // 교수자가 올린 보충 자료 (ADR-0043): 그 과목 강의자료와 같은 틀의 PDF. 첫 쪽을 보이고 누르면 강의자료 크게 보기로 넘겨 본다
    const box = el("div", "sp-card"), holder = el("button", "sp-thumb"), row = el("div", "sp-acts");          // 제목은 첫 쪽 그림에 이미 있다: 그림 아래에 다시 쓰지 않고 아이콘만 모서리에
    holder.type = "button"; holder.title = "크게 보기"; holder.setAttribute("aria-label", `${s.title} 크게 보기`);
    holder.addEventListener("click", () => toParent({ type: "slide-view", videoId: s.slide_id, page: 1 }));
    const tool = (icon, title, onclick) => { const b = el("button", "sp-act"); b.type = "button"; b.title = title; b.setAttribute("aria-label", title); b.appendChild(SMI(icon, 15)); b.addEventListener("click", onclick); return b; };
    if (Number.isInteger(s.id)) {                                                  // 북마크(「내 학습 기록」에 모인다)와 PDF 받기 (ADR-0047)
      const mark = tool("bookmark", "북마크", () => {
        const on = !mark.classList.contains("on");
        mark.classList.toggle("on", on); mark.setAttribute("aria-pressed", String(on));
        s.marked = on;                                                               // 시트를 닫았다 다시 열어도 켠 그대로 (카드는 열 때마다 이 값으로 다시 그린다)
        toParent({ type: "sup-mark", id: s.id, on });
        api.toast(on ? "북마크했어요" : "북마크를 풀었어요");
      });
      mark.classList.toggle("on", !!s.marked); mark.setAttribute("aria-pressed", String(!!s.marked));
      row.append(mark, tool("download", "PDF 받기", () => toParent({ type: "sup-pdf", id: s.id })));
    }
    box.append(holder, row);
    if (s.slide_id && s.pages) {
      const id = ++seq;
      pending.set(id, (event, data) => {
        pending.delete(id);
        if (event !== "done" || !data || !data.url) return;
        const img = el("img"); img.alt = ""; img.src = data.url; holder.appendChild(img);
      });
      toParent({ type: "slide", id, videoId: s.slide_id, page: 1 });
    }
    return box;
  }
  function openRecap(data) { setRecap(data); openReview(true); }                    // 영상 시작 말풍선에서 열었다
  function openReview(fromHint) {                                       // fromHint: 영상 시작의 「지난 강의 보충 자료가 올라왔어요」를 눌러 왔다
    const r = lastRecap || {}, sups = r.supplements || [], items = r.items || [];
    if (!ownSup && !sups.length && !items.length) return;
    sheet.hidden = false; markSheet(true);
    const from = (r.from && r.from.label) || "지난 강의";
    sheetTitle.textContent = "복습";
    const nodes = [];
    // 보충 자료는 한 장씩 (12/15): 이 강의 것과 지난 강의 것이 세로로 쌓여 있으면 어느 것을 보러 왔는지 헷갈린다. 여럿이면 ‹ ›로 넘긴다. 말풍선을 눌러 왔으면 지난 강의 것부터
    const mine = ownSup ? [["이 강의 보충 자료", ownSup]] : [], past = sups.map((x) => [`${from} 보충 자료`, x]);
    const decks = fromHint ? [...past, ...mine] : [...mine, ...past];
    if (decks.length) {
      const name = el("span", "rc-sub"), head = el("div", "rc-head"), cards = decks.map(([, x]) => supCard(x));
      let at = 0;
      const show = () => { name.textContent = decks[at][0]; cards.forEach((c, i) => { c.hidden = i !== at; }); if (count) count.textContent = `${at + 1} / ${decks.length}`; };
      let count = null;
      head.appendChild(name);
      if (decks.length > 1) {
        const nav = el("div", "rc-nav"), go = (icon, label, d) => { const k = el("button", "rc-go"); k.type = "button"; k.title = label; k.setAttribute("aria-label", label); k.appendChild(SMI(icon, 14)); k.addEventListener("click", () => { at = (at + d + decks.length) % decks.length; show(); }); return k; };
        count = el("span", "rc-count");
        nav.append(go("left", "이전 보충 자료", -1), count, go("right", "다음 보충 자료", 1));
        head.appendChild(nav);
      }
      show();
      nodes.push(head, ...cards);
    }
    if (items.length) nodes.push(el("div", "rc-sub", `${from} 많이 나온 질문`));
    items.forEach((it, i) => {
      const box = el("div", "fq"), q = el("button", "fq-q"), txt = el("span", "fq-text");
      q.type = "button";
      txt.append(el("span", "rc-label", it.label), el("span", "rc-q", it.q));
      q.append(el("span", "fq-n", String(i + 1)), txt, SMI("right", 14));
      q.addEventListener("click", () => { if (busy) { api.toast("답을 받는 중이에요"); return; } closeSheet(); send(it.q, null, it.q); });          // 답을 받는 중이면 시트를 닫지 않는다 (닫히기만 하고 질문은 버려지던 것)
      box.appendChild(q);                                                  // 질문 밑에 잇던 보충 자료 항목은 뺐다 (12/15): 위 카드와 같은 글이 두 번 보였고, 답이 그 자리에 나오는 것처럼 읽혔다
      nodes.push(box);
    });
    sheetBody.replaceChildren(...nodes);
    sheetBody.scrollTop = 0;
  }

  $("form").addEventListener("submit", (e) => { e.preventDefault(); submit(); });
  if (window.SnowmateDemoFill) window.SnowmateDemoFill.attach(input, "ask", () => videoId);          // 시연 모드: 빈 칸 우클릭으로 준비한 질문 (demofill.js)
  // 긴 질문을 쓸 수 있게 입력칸이 늘어난다. Enter는 전송, Shift+Enter는 줄바꿈 (한글 입력 중의 Enter는 글자 확정이라 무시한다).
  const grow = () => { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 120)}px`; input.style.overflowY = input.scrollHeight > 120 ? "auto" : "hidden"; };
  input.addEventListener("input", grow);
  let warmTimer = 0, warmed = "";                       // 입력을 잠깐 멈추면 서버가 질문 임베딩을 미리 만들어 둔다 (보낼 때 첫 글자가 약 0.9초 빨라진다)
  input.addEventListener("input", () => {
    clearTimeout(warmTimer);
    warmTimer = setTimeout(() => { const q = input.value.trim(); if (q.length >= 5 && videoId && q !== warmed) { warmed = q; toParent({ type: "warm", videoId, q }); } }, 500);
  });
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
  function showSlide(page, vid = videoId) {                     // vid: 다른 주차 자료의 쪽이면 그 영상의 id
    const key = `${vid}/${page}`;
    if (slideShown[key] && slideShown[key].isConnected) { slideShown[key].scrollIntoView({ block: "nearest", behavior: "smooth" }); return; }
    const fig = el("figure", "slide"), holder = el("div", "slide-load", "강의자료를 불러오는 중");
    fig.append(holder, el("figcaption", null, `강의자료 ${page}쪽`));
    slideShown[key] = say("bot", fig);
    const id = ++seq;
    pending.set(id, (event, data) => {
      pending.delete(id);
      if (event !== "done" || !data || !data.url) { holder.textContent = "이 쪽의 화면을 불러오지 못했어요."; return; }
      const img = el("img", "zoomable"); img.alt = `강의자료 ${page}쪽`; img.title = "확대";
      img.addEventListener("click", () => toParent({ type: "slide-view", videoId: vid, page }));
      img.addEventListener("load", () => { body.scrollTop = body.scrollHeight; });
      img.src = data.url;
      holder.replaceWith(img);
    });
    toParent({ type: "slide", id, videoId: vid, page });
  }

  // 답을 읽기 좋게: 인용 표시([S1])는 본문에서 빼고, 문장마다 줄을 나누고, 첫 문장(핵심 답)만 굵게 보인다.
  // 어디서 나왔는지는 답 아래 한 줄(근거: 8쪽, 14쪽)로 모으고, 원문 발췌는 펼쳐서 본다. 서버가 준 글은 textContent로만 넣는다.
  function answerNode(data) {
    const wrap = el("div"), text = el("div", "text");
    if (data.route === "professor") {                                            // 교수님이 적어 두신 답: AI가 아니라는 것을 먼저 보인다 (R19)
      const badge = el("div", "prof-badge");
      const img = el("img"); img.src = "img/mascot-prof.png"; img.alt = ""; img.width = 20; img.height = 18;
      badge.append(img, el("b", null, "교수님 답변"));
      wrap.appendChild(badge);
    }
    const profUrl = data.route === "professor" && data.professor && data.professor.url;
    if (data.outside) {                                                         // 강의 자료에 없는 강좌 주제: 서버가 붙인 안내 문장을 머리줄로 (점선 말풍선, 근거 칩 없음)
      const head = el("div", "outside-head");
      head.append(SMI("bulb", 13), el("span", null, OUTSIDE_LEAD));
      wrap.appendChild(head);
    }
    answerBlocks(data.outside ? data.answer.replace(OUTSIDE_LEAD, "").trim() || data.answer : data.answer).forEach((n) => text.appendChild(n));
    // 강의 근거로 다 답하지 못한 질문: 강의 부분(근거 칩) 옆에 강의 밖 부분을 같은 안내 문장으로 나눠 보인다 (ADR-0066). 기초 개념 설명은 강의 밖 부분이 먼저다
    const beyond = typeof data.beyond === "string" && data.beyond.trim() && !data.outside ? el("div", "beyond") : null;
    if (beyond) {
      const head = el("div", "outside-head");
      head.append(SMI("bulb", 13), el("span", null, OUTSIDE_LEAD));
      const body = el("div", "text");
      answerBlocks(data.beyond).forEach((n) => body.appendChild(n));
      beyond.append(head, body);
      if (data.beyond_first) { beyond.classList.add("first"); wrap.appendChild(beyond); }
    }
    wrap.appendChild(text);
    const sources = citedSources(data);
    if (data.note && !sources.length) wrap.appendChild(el("div", "where-note", data.note));          // 다른 주차에서 온 답: 근거 칩(「10주차 5쪽」)이 있으면 같은 말을 두 번 하지 않는다
    if (typeof profUrl === "string" && /^https:\/\/snowboard\.sookmyung\.ac\.kr\/mod\/ubboard\/(view|article)\.php\?/.test(profUrl)) {          // 교수님 답변의 게시판 글: 근거 칩과 같은 알약으로
      const row = el("div", "prof-src");
      const where = data.professor.source === "notice" ? "공지" : "Q&A";                 // 「바로가기」는 어디로 가는지 모호했다 (피드백 4차): 교수님이 답을 단 곳의 이름으로
      const a = el("a", "chip chip-doc", where);
      a.href = profUrl; a.target = "_blank"; a.rel = "noopener noreferrer"; a.title = where === "공지" ? "공지사항의 그 글" : "Q&A 게시판의 그 글";
      a.prepend(SMI("link", 10));
      row.append(el("span", "sources-label", "근거"), a);
      wrap.appendChild(row);
    }
    if (sources.length && !factOnly(data)) {                                    // 공지·강의계획서만 인용한 답은 펼칠 발췌가 없다: 칩을 아래 한 줄에 둔다 (done 처리)
      const det = el("details", "sources");
      const sum = el("summary", "sources-sum");
      const chips = el("span", "sources-chips");          // 칩은 한 묶음: 넘친 줄이 「근거」 밑이 아니라 첫 칩에 맞는다
      sum.append(el("span", "sources-label", "근거"), chips);
      const seen = new Set();
      sources.forEach((s) => { if (!seen.has(s.label)) { seen.add(s.label); chips.appendChild(chip(s)); } });
      det.appendChild(sum);
      sources.forEach((s) => det.appendChild(el("div", "source", s.text)));
      wrap.appendChild(det);
    }
    if (beyond && !data.beyond_first) wrap.appendChild(beyond);
    return wrap;
  }

  // 교수님 설명(speech)은 그 시점으로 이동하는 버튼, 강의자료(slide)는 쪽수 표시.
  function chip(s) {
    if (s.kind === "qa") { const c = el("span", "chip chip-prof", s.label); c.title = "교수님이 Q&A 게시판에 단 답"; return c; }        // 교수님 Q&A 답변: 눌러서 갈 곳이 없다
    if (s.kind === "notice") {                                                  // 공지사항: 게시판의 그 글을 새 탭으로 연다 (원문과 작성일을 직접 확인할 수 있게)
      if (typeof s.url !== "string" || !NOTICE_URL.test(s.url)) return el("span", "chip chip-doc", s.label);
      const a = el("a", "chip chip-doc", s.label);
      a.href = s.url; a.target = "_blank"; a.rel = "noopener noreferrer"; a.title = s.title || "공지사항";
      a.prepend(SMI("link", 10));
      a.addEventListener("click", (e) => e.stopPropagation());                  // 펼치기 요약 안에 있어서 접힘이 바뀌지 않게
      return a;
    }
    if (s.kind === "syllabus") {
      const c = el("button", "chip chip-doc", s.label);
      c.type = "button"; c.title = "강의계획서 열기";
      c.prepend(SMI("file", 10));
      c.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); toParent({ type: "open-syllabus" }); });
      return c;
    }
    if (s.kind === "supplement" && typeof s.slide_id === "string") {         // 교수자가 올린 보충 자료 (「N주차 보충 자료」): 그 자료를 크게 보기로 연다 (ADR-0047)
      const c = el("button", "chip chip-doc", s.label);                         // 교수자가 올린 문서: 강의계획서와 같은 문서 칩 (쪽 칩과 구분)
      c.type = "button"; c.title = s.title || "보충 자료 보기";
      c.prepend(SMI("file", 10));
      c.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); toParent({ type: "slide-view", videoId: s.slide_id, page: 1 }); });
      return c;
    }
    if (s.kind === "slide" && s.image === false) return el("span", "chip chip-slide", s.label);        // PowerPoint에서 읽은 쪽은 보여 줄 화면이 없다
    if (s.kind === "slide") {
      const c = el("button", "chip chip-slide", s.label);
      c.type = "button"; c.title = "이 쪽 화면 보기";
      c.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); showSlide(s.page, s.video_id || videoId); });      // 펼치기 요약 안에 있어서 접힘이 바뀌지 않게 막는다
      return c;
    }
    if (home && s.video_id && home.videos.has(String(s.video_id))) {            // 강좌 홈: 그 영상을 새 탭으로 열고 그 장면으로 간다
      const c = el("button", "chip", s.label);
      c.prepend(SMI("play", 10));
      c.type = "button"; c.title = s.title || "영상 열기";
      c.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); toParent({ type: "open-video", videoId: s.video_id, sec: s.start }); });
      return c;
    }
    if (s.video_id && s.video_id !== videoId) { const c = el("span", "chip chip-other", s.label); if (!home) c.title = "다른 주차 영상이라 이동할 수 없어요"; return c; }      // 다른 주차 영상의 시점은 이 영상에서 이동할 수 없다
    const c = el("button", "chip", s.label);
    c.prepend(SMI("play", 10));
    c.type = "button";
    c.addEventListener("click", () => toParent({ type: "seek", sec: s.start }));
    return c;
  }

  // 답을 못 찾았을 때: 한 줄 안내와 단추 하나. 누르면 SNOWBOARD Q&A 게시판 글쓰기 화면이 질문이 채워진 채로 열리고, 등록은 학생이 직접 누른다.
  function draftNode(data, question) {
    const wrap = el("div");
    wrap.appendChild(el("div", "text", data.admin ? "공지사항과 강의계획서에서 찾지 못했어요." : "강의에서 근거를 찾지 못했어요."));
    wrap.appendChild(qnaButton(question, "action primary wide", "Q&A에 질문 남기기"));
    return wrap;
  }

  // Q&A 게시판 글쓰기를 질문이 채워진 채로 여는 단추 (근거 없음 안내와 강의 밖 답 아래에서 같이 쓴다)
  function qnaButton(question, cls, label) {
    const send = el("button", cls, label), at = askedAt;          // 이 답을 물은 시점 (누르는 순간의 시점이 아니다)
    send.type = "button";
    send.addEventListener("click", () => {
      send.disabled = true;
      const id = ++seq;
      pending.set(id, (event) => {
        pending.delete(id);
        if (event === "done") { send.textContent = "Q&A 창을 열었어요"; return; }
        navigator.clipboard.writeText(question).then(() => { send.textContent = "질문을 복사했어요"; },          // Q&A 주소를 아직 모를 때는 질문을 복사해 둔다
          () => { send.textContent = "Q&A 창을 열지 못했어요"; send.disabled = false; });                         // 복사도 막혔으면 복사했다고 말하지 않는다
      });
      toParent({ type: "qna", id, videoId, t: at, question });
    });
    return send;
  }

  // 다른 주차에서 다루는 내용이거나 강의와 관련 없는 질문: 안내만 하고 Q&A 단추는 두지 않는다 (교수님께 가는 질문을 의미 있는 것만 남기려고).
  function routeNode(data) {
    const wrap = el("div");
    wrap.appendChild(el("div", "text", data.answer));
    return wrap;
  }

  const ERRORS = {
    0: "서버에 연결하지 못했어요.",
    404: "이 영상의 강의 내용이 아직 준비되지 않았어요.",
    429: "잠시 뒤에 다시 시도해 주세요.",
  };

  // 답이 만들어지는 동안 도착하는 글자를 바로 보여 주고, 끝나면 근거 칩이 달린 최종 모습으로 바꾼다.
  // 미리 보이는 글에서는 [S1] 같은 인용 표시를 숨긴다 (끝에서 칩으로 바뀐다).
  const NOTICE_URL = /^https:\/\/snowboard\.sookmyung\.ac\.kr\/mod\/ubboard\/article\.php\?[A-Za-z0-9=&_%.-]{1,160}$/;      // 서버(main.py NOTICE_URL)와 같은 모양만 연다
  const REFUSAL = "강의에서 확인되지 않았어요";
  const OUTSIDE_LEAD = "강의 범위 밖 내용이에요.";      // server/ask.py OUTSIDE_LEAD와 같은 글
  const looksLikeRefusal = (t) => { const x = t.trim(); return x.length <= REFUSAL.length + 12 && (REFUSAL.startsWith(x) || x.startsWith(REFUSAL)); };
  // 끝난 답을 문단으로 나눈다: 번호(1. 2.)나 글머리(-, •)로 시작하는 줄은 목록으로, 나머지는 문장마다 한 줄. 첫 문장만 굵게.
  // 문장 끝을 「. 뒤 공백」으로만 자르면 목록 번호 「1.」에서도 잘려 번호가 앞 줄 끝에 붙었다(11/24 실제 화면). 숫자 바로 뒤의 마침표에서는 자르지 않는다.
  function answerBlocks(answer) {
    const lines = answer.replace(/\s*\[S\d+\]/g, "").replace(/ {2,}/g, " ").trim().split("\n").map((l) => l.trim());
    const out = [];
    let list = null, lead = true;
    const para = (t) => t.split(/(?<=\D[.!?])\s+/).filter(Boolean).forEach((s) => { out.push(el("p", lead ? "lead" : "line", s)); lead = false; });
    for (let i = 0; i < lines.length; i++) {
      const m = lines[i].match(/^(?:(\d{1,2})[.)]|[-•·*])\s*(.*)$/);
      if (!m) { list = null; if (lines[i]) para(lines[i]); continue; }
      let body = m[2];
      if (!body && i + 1 < lines.length && lines[i + 1] && !/^(?:\d{1,2}[.)]|[-•·*])(\s|$)/.test(lines[i + 1])) body = lines[++i];          // 번호만 있는 줄은 다음 줄이 그 항목이다
      if (!body) continue;
      const kind = m[1] ? "ol" : "ul";
      if (!list || list.tagName.toLowerCase() !== kind) {
        list = el(kind, "steps");
        if (m[1] && m[1] !== "1") list.start = Number(m[1]);
        out.push(list);
      }
      list.appendChild(el("li", null, body));
      lead = false;
    }
    return out;
  }
  // 받는 중인 글의 수식 표기(LaTeX)는 구분 기호와 흔한 명령만 걷어 낸다. 끝난 답은 서버가 글자로 옮겨 보낸다 (server/mathtext.py, ADR-0067)
  const TEX = { le: "≤", leq: "≤", ge: "≥", geq: "≥", neq: "≠", times: "×", cdot: "·", dots: "…", ldots: "…", cdots: "…", infty: "∞", to: "→", rightarrow: "→" };
  const preview = (t) => t.replace(/\\[()[\]]/g, "").replace(/\\([A-Za-z]+)/g, (m, c) => (c in TEX ? TEX[c] : c)).replace(/\\$/, "").replace(/\s*\[S\d+\]/g, "").replace(/\s*\[S?\d*$/, "").replace(/ {2,}/g, " ");

  // 꼬리 질문: 직전 답을 바탕으로 다시 묻는다. 서버는 대화를 저장하지 않으므로 직전 질문·답(최대 2턴)을 우리가 보낸다.
  // 한 줄에 세 가지(더 쉽게, 더 자세히, 예시로)와 다시 생성 아이콘만 둔다. 비슷해 보이는 "한 단계씩"은 뺐다(사용자 지시 11/17, 서버는 steps 방식을 그대로 지원). 근거 다시 찾기는 접어 둔 근거와, 앞 개념은 효과가 약해서 뺐다 (facts F38).
  const FOLLOWUPS = [["easier", "더 쉽게"], ["detail", "더 자세히"], ["example", "예시로"]];
  let history = [];
  // 꼬리 질문은 개념 설명에만 둔다: 답이 인용한 근거가 공지사항·강의계획서뿐이면(시험 날짜, 평가 비율 같은 사실) 「더 쉽게·예시로」가 맞지 않는다 (하은 님 11/25).
  // 강의자료나 교수님 설명을 하나라도 인용했으면 설명이므로 그대로 둔다.
  function citedSources(data) {                        // 답이 실제로 인용한 근거 (인용 표시가 없으면 받은 근거 전부)
    const cited = new Set([...String(data.answer || "").matchAll(/\[S(\d+)\]/g)].map((m) => Number(m[1])));
    const used = (data.sources || []).filter((s) => cited.has(s.id));
    return used.length ? used : data.sources || [];
  }
  function factOnly(data) {
    const sources = citedSources(data);
    return sources.length > 0 && sources.every((s) => s.kind === "notice" || s.kind === "syllabus");
  }
  // 그런 답은 한 줄로 끝낸다: 왼쪽에 근거 칩(누르면 원문), 오른쪽에 다시 생성. 「근거」 머리말·구분선·펼침 화살표를 두지 않는다 (원문이 칩 뒤에 있어 발췌를 펼칠 일이 없다).
  function factChips(data) {
    const seen = new Set(), out = [];
    citedSources(data).forEach((s) => { if (!seen.has(s.label)) { seen.add(s.label); out.push(chip(s)); } });
    return out;
  }

  function followupRow(question, currentMode, thread) {
    const row = el("div", "followups");
    FOLLOWUPS.forEach(([mode, label]) => {
      const b = el("button", "follow", label);
      b.type = "button";
      b.addEventListener("click", () => { row.closest(".msg").querySelectorAll(".followups").forEach((r) => r.remove()); send(question, mode, label, false, thread); });
      row.appendChild(b);
    });
    return row;
  }

  // 작은 움직임 (피드백 5차, 과하지 않게 한 번씩): 답이 오면 머리글 마스코트가 한 번 끄덕, 저장을 켜면 아이콘이 톡
  const replay = (node, cls) => { if (!node) return; node.classList.remove(cls); void node.offsetWidth; node.classList.add(cls); };
  const nod = () => replay(document.querySelector(".head-mascot"), "nod");
  const pop = (b) => replay(b, "pop");

  // 답 아래의 작은 도구 줄: 저장(내 기록)과 다시 생성, 아이콘 하나씩. 교수님이 적어 두신 답은 다시 생성하지 않는다.
  // 학생이 읽은 답 전체 (강의 밖 부분 포함, 인용 표시 없이): 다음 질문에 보내는 앞 대화와 북마크에 쓴다
  function said(data) {
    const parts = [data.answer, data.beyond ? `${OUTSIDE_LEAD} ${data.beyond}` : ""];
    return (data.beyond_first ? parts.reverse() : parts).filter(Boolean).join("\n").replace(/\s*\[S\d+\]/g, "").trim();
  }

  function answerTools(question, data, currentMode, thread) {
    const plain = said(data);
    const row = el("div", "tools"), at = askedAt;          // 이 답을 물은 시점: 뒤에 다른 질문을 한 다음 북마크·다시 생성을 눌러도 이 장면으로
    const mk = (icon, title, onclick) => { const b = el("button", "tool"); b.type = "button"; b.title = title; b.setAttribute("aria-label", title); b.appendChild(SMI(icon, 15)); b.addEventListener("click", onclick); row.appendChild(b); return b; };
    const save = mk("bookmark", "북마크", async () => {          // 다른 곳과 같은 이름·문구로 (피드백 7차 점검: 「저장」과 「북마크」가 섞여 있었다). 강좌 홈의 답은 「강좌 홈」 자리(course-<번호>)에 모인다
      if (save.dataset.id) {
        if (!(await api.marks("remove", { mark: save.dataset.id }))) { api.toast("북마크를 풀지 못했어요"); return; }
        delete save.dataset.id; save.classList.remove("on"); return;
      }
      const r = await api.marks("add", { kind: "q", t: at, text: question.slice(0, 200), answer: plain.slice(0, 1500), sources: (data.sources || []).slice(0, 6).map((s) => String(s.label || "").slice(0, 30)) });
      if (r && r.id) { save.dataset.id = r.id; save.classList.add("on"); pop(save); } else api.toast("북마크하지 못했어요");          // 됐을 때는 알림 없이 아이콘만 채운다: 알림이 바로 옆 「더 쉽게」 단추들을 덮었다 (하은 님 11/27)
    });
    // 다시 생성: 이 답을 지우고 같은 방식으로 새로 받는다 (새 질문으로 세지 않고 말풍선도 늘리지 않는다)
    if (data.route !== "professor") mk("refresh", "다시 생성", () => {
      if (busy) return;                                        // 다른 답을 받는 중이면 이 답을 지우지 않는다 (지운 뒤 보내지 못해 답이 사라졌다)
      const bubble = row.closest(".msg");
      if (bubble) bubble.remove();
      if (!currentMode) history = history.filter((h, i) => !(i === history.length - 1 && h.q === question));
      askedAt = at;
      send(question, currentMode, null, true, thread);
    });
    return row;
  }

  function submit() {
    const q = input.value.trim();
    if (!q || !videoId || busy) return;               // 답을 받는 중에는 새 질문을 보내지 않는다 (입력한 글은 그대로 둔다)
    input.value = "";
    grow();
    send(q, null, q);
  }

  let busy = false;                                    // 답이 오는 중인지
  // 대화 줄기 (A-2, 11/26): 새 질문마다 무작위 표를 만든다(사람을 가리키지 않는다). 꼬리 질문·다시 생성은 그 줄기의 표, 직접 친 글은 앞 줄기의 표(prev)를 함께 보내
  // 서버가 이어 질문이면 앞 줄기에 붙인다. 교수자 화면은 질문 하나를 한 번만 센다
  let curThread = null;
  const newThread = () => Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, "0")).join("");
  function send(q, mode, shown, regen, thread) {
    if (busy) return;
    const th = mode || regen ? (thread || curThread) : newThread(), prev = !mode && !regen && history.length ? curThread : null;
    if (!mode && !regen && liveAt !== null) askedAt = liveAt;          // 새 질문은 지금 영상 시점으로 (질문창을 연 뒤 근거 칩으로 이동하거나 재생했을 수 있다). 꼬리 질문·다시 생성은 그 답의 시점 그대로
    busy = true;
    document.querySelectorAll(".followups").forEach((r) => r.remove());      // 버튼은 가장 최근 답 아래에만 둔다
    if (shown) say("me", shown);
    if (window.SnowmateDemoFill) window.SnowmateDemoFill.sent(q);
    const bubble = say("bot", typing());
    let textEl = null, acc = "", finished = false;
    dlog(`panel ask videoId=${videoId} t=${askedAt}`);
    const id = ++seq;
    const fail = (status, error) => {
      finished = true; busy = false; pending.delete(id); bubble.remove();
      const m = say("bot err", (home && status === 404 ? "이 강좌의 자료가 아직 준비되지 않았어요." : ERRORS[status]) || (status >= 500 ? "잠시 답을 만들지 못했어요." : "오류가 생겼어요."));          // 서버·게이트웨이의 오류 글(영문, 설정 안내)은 학생에게 보이지 않는다
      if (status !== 404 && status !== 429) {            // 서버 연결이나 일시 오류는 같은 질문을 다시 보낼 수 있게 한다
        const again = el("button", "action wide", "다시 보내기");
        again.type = "button";
        again.addEventListener("click", () => { if (busy) return; m.remove(); send(q, mode, null, regen, thread); });
        m.appendChild(again);
      }
    };
    let idle = 0;
    const arm = () => { clearTimeout(idle); idle = setTimeout(() => { if (!finished) { toParent({ type: "ask-cancel", id }); fail(0); } }, 45000); };      // 45초 동안 아무 조각도 오지 않을 때만 멈춘 것으로 본다 (흘러오는 답을 총 시간으로 끊지 않는다)
    pending.set(id, (event, data) => {
      arm();
      if (event === "reset") {                          // 서버가 다른 근거로 답을 다시 쓴다: 미리 보이던 글을 지운다
        acc = ""; textEl = null; bubble.replaceChildren(typing());          // 미리 보이던 글을 지우고 다시 「입력 중」 표시로 (빈 말풍선이 몇 초 떠 있지 않게)
      } else if (event === "delta") {
        acc += data.t;
        if (looksLikeRefusal(acc)) return;                  // 「강의에서 확인되지 않았어요」는 서버가 다른 주차 자료나 다시 읽기로 바꿔 쓸 수 있어서 미리 보이지 않는다 (잠깐 보였다 사라지던 것)
        if (!textEl) { bubble.replaceChildren(); textEl = el("div", "text"); bubble.appendChild(textEl); }
        const near = body.scrollHeight - body.scrollTop - body.clientHeight < 60;          // 위로 올려 읽는 중이면 끌어내리지 않는다
        textEl.textContent = preview(acc);
        if (near) body.scrollTop = body.scrollHeight;
      } else if (event === "done") {
        finished = true; busy = false;
        bubble.remove();
        if (!data.insufficient) nod();
        pending.delete(id);
        const line = data.thread || th;
        if (!mode && !regen) curThread = line;
        if (data.insufficient) say("bot", data.route === "elsewhere" || data.route === "unrelated" || data.route === "vague" ? routeNode(data) : draftNode(data, q), "sad");
        else {
          const node = answerNode(data);
          if (!mode) history = [...history, { q, a: said(data).slice(0, 1500) }].slice(-2);          // 서버가 받는 길이까지 (넘으면 다음 질문이 모두 422)
          const foot = el("div", "foot");                                                 // 한 줄: 왼쪽 꼬리 질문, 오른쪽 저장·다시 생성
          if (data.outside) {                                                             // 강의 밖 답: 꼬리 질문 대신 끝에 교수님께 묻는 길을 한 줄로
            const ask = el("div", "outside-ask", "더 궁금한 점이 있으면 ");
            const link = qnaButton(q, "link", "Q&A 게시판에 남겨 보세요");
            link.addEventListener("click", () => { ask.firstChild.textContent = ""; });      // 누른 뒤에는 단추의 결과 문구(「Q&A 창을 열었습니다」)만 남긴다
            ask.appendChild(link);
            node.appendChild(ask);
          } else if (factOnly(data)) { foot.classList.add("fact"); factChips(data).forEach((c) => foot.appendChild(c)); }
          else if (data.route !== "professor") foot.appendChild(followupRow(q, mode, line));        // 교수님 답변에는 AI 설명 방식 바꾸기가 맞지 않는다. 공지·강의계획서만으로 답한 일정·기준도 마찬가지다
          foot.appendChild(answerTools(q, data, mode, line));
          node.appendChild(foot);
          const shownMsg = say(data.outside ? "bot outside" : "bot", node);
          const row = shownMsg.parentElement;
          if (row && row.offsetHeight > body.clientHeight) requestAnimationFrame(() => row.scrollIntoView({ block: "start" }));          // 긴 답은 첫 문장부터 보이게
        }
      } else if (event === "error") {
        fail(data.status, data.error);
      }
    });
    toParent({ type: "ask", id, payload: { video_id: videoId, t: askedAt, question: q, mode, history, regen: !!regen, ...(th ? { thread: th } : {}), ...(prev ? { prev } : {}) } });
    arm();
  }

  // 서버 호출과 기록 저장은 부모(content.js)가 대신한다 (이 화면은 서버나 확장 API를 직접 부르지 않는다).
  const api = {
    marks(op, payload) {
      return new Promise((resolve) => {
        const id = ++seq;
        pending.set(id, (event, data) => { pending.delete(id); resolve(event === "done" ? data : null); });
        toParent({ ...payload, type: "marks", id, op, videoId });          // id는 이 요청의 번호다: 지울 북마크의 번호는 mark로 보낸다 (payload의 id가 요청 번호를 덮어 답을 못 받고 5초 뒤 「풀지 못했어요」가 뜨던 것, 11/30)
        setTimeout(() => { if (pending.has(id)) { pending.delete(id); resolve(null); } }, 5000);
      });
    },
    toast(text) {
      const t = $("toast"); t.textContent = text; t.hidden = false;
      clearTimeout(t._h); t._h = setTimeout(() => { t.hidden = true; }, 1800);
    },
  };
})();
