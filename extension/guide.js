// 시연자 도우미 (툴바의 「시연 도우미」, 기본 꺼짐): 시연하는 사람만 알아보게 돕는다. 대본은 guide-script.js.
// - 질문창·검색창이 열려 있으면 F2: 그 입력칸에 그 자리의 다음 질문 템플릿을 한 글자씩 쳐 넣는다 (키보드가 플레이어에 남아 있어도). Shift+F2: 지우고 이전 템플릿.
//   Tab은 브라우저가 초점을 옮기는 키라서 쓰지 않는다. F2는 크롬에 기본 동작이 없고 F9(역할 전환) 옆이다.
// - 다음에 누를 곳 모서리에 작은 점 하나. 누르면(질문이면 보내면) 다음 단계로.
// - Ctrl을 누르고 있는 동안만 구석에 「단계/전체 · 할 일」 한 줄. 누른 채 ←/→로 단계를 옮긴다.
// 강좌 화면, 영상 플레이어(모든 프레임), 질문창(panel.html), 학습 도구(tools.html)에서 같은 파일이 돈다. 단계는 chrome.storage.local에 두어 페이지가 바뀌어도 이어진다.
// 켜져 있지 않으면 아무것도 그리지 않고 키도 가로채지 않는다. 학생·교수자 화면의 동작은 바꾸지 않는다.
(() => {
  if (window.__snowmateGuide) return;
  window.__snowmateGuide = true;
  const store = (() => { try { return chrome.storage.local; } catch (e) { return null; } })();
  if (!store) return;                                                 // 개발 서버에서 띄운 질문창 등 확장 API가 없는 곳
  const KEY = "snowmateGuide", TYPE_MS = 45;
  let override = null;                                                 // 시험에서 대본을 바꿔 끼울 때만 (snowmateGuideScript). 보통은 guide-script.js
  const script = () => override || window.SnowmateGuideScript || { steps: [], templates: {} };
  let state = { on: false, step: 0, tpl: {} };
  let ctx = null;                                                      // 이 화면의 템플릿 자리: 질문창·학습 도구는 부모가 보낸 영상 번호(강좌 홈은 course-<번호>)
  const isPanel = /\/panel\.html$/.test(location.pathname), isTools = /\/tools\.html$/.test(location.pathname);

  const read = () => store.get([KEY, "snowmateGuideScript"]).then((v) => { state = { on: false, step: 0, tpl: {}, ...(v[KEY] || {}) }; override = v.snowmateGuideScript || null; });
  const write = (patch) => store.get(KEY).then((v) => store.set({ [KEY]: { on: false, step: 0, tpl: {}, ...(v[KEY] || {}), ...patch } }));
  const steps = () => script().steps || [];
  const cur = () => steps()[state.step] || null;
  const go = (from, to) => store.get(KEY).then((v) => {              // 다른 화면이 먼저 넘겼으면 두 번 넘기지 않는다
    const s = { on: false, step: 0, tpl: {}, ...(v[KEY] || {}) };
    if (from != null && s.step !== from) return;
    s.step = Math.max(0, Math.min(steps().length - 1, to));
    return store.set({ [KEY]: s });
  });

  // ---- 그 자리 찾기: 문서와 열린 shadow root 안까지 ----
  function roots() {
    const out = [document], w = document.createTreeWalker(document, NodeFilter.SHOW_ELEMENT);
    for (let n = w.nextNode(); n; n = w.nextNode()) if (n.shadowRoot) out.push(n.shadowRoot);
    for (let i = 1; i < out.length; i++) {                            // shadow 안의 shadow
      const w2 = document.createTreeWalker(out[i], NodeFilter.SHOW_ELEMENT);
      for (let n = w2.nextNode(); n; n = w2.nextNode()) if (n.shadowRoot && !out.includes(n.shadowRoot)) out.push(n.shadowRoot);
    }
    return out;
  }
  const matches = (e, at) => { try { return e.matches(at.sel) && (!at.text || (e.textContent || "").includes(at.text)); } catch (err) { return false; } };
  function target(at) {
    if (!at) return null;
    let hit = null;
    for (const r of roots()) {
      let list;
      try { list = r.querySelectorAll(at.sel); } catch (err) { return null; }
      list.forEach((e) => {
        if (!matches(e, at)) return;
        const b = e.getBoundingClientRect();
        if (b.width > 0 && b.height > 0 && b.bottom > 0 && b.top < innerHeight && b.right > 0 && b.left < innerWidth) hit = e;          // 보이는 것 중 마지막 (가장 최근 답의 단추)
      });
    }
    return hit;
  }

  // ---- 작은 점 ----
  let dot = null;
  function place() {
    const s = cur(), e = state.on && s ? target(s.at) : null;
    if (!e) { if (dot) dot.style.display = "none"; return; }
    if (!dot || !dot.isConnected) {
      dot = document.createElement("div");
      dot.setAttribute("aria-hidden", "true"); dot.dataset.snowmateGuide = "dot";
      dot.style.cssText = "position:fixed;width:5px;height:5px;border-radius:50%;background:#e5484d;opacity:.55;pointer-events:none;z-index:2147483647;";
      (document.body || document.documentElement).appendChild(dot);
    }
    const b = e.getBoundingClientRect();
    dot.style.left = `${Math.round(b.right - 4)}px`; dot.style.top = `${Math.round(b.top - 1)}px`; dot.style.display = "block";
  }
  setInterval(() => { if (state.on || (dot && dot.style.display !== "none")) place(); }, 400);

  // ---- 누르면 다음 단계 ----
  document.addEventListener("click", (ev) => {
    const s = cur();
    if (!state.on || !s || !s.at) return;
    const path = ev.composedPath ? ev.composedPath() : [ev.target];
    if (path.some((n) => n instanceof Element && matches(n, s.at))) go(state.step, state.step + 1);
  }, true);
  document.addEventListener("change", (ev) => {                       // 고르는 칸(강의 선택)은 고른 뒤에 넘긴다
    const s = cur();
    if (state.on && s && s.at && ev.target instanceof Element && ev.target.tagName === "SELECT" && matches(ev.target, s.at)) go(state.step, state.step + 1);
  }, true);

  // ---- Ctrl을 누르고 있는 동안만 보이는 할 일 ----
  let card = null, holdTimer = 0, holding = false;
  function showCard() {
    const s = cur();
    if (!s) return;
    if (!card || !card.isConnected) {
      card = document.createElement("div");
      card.setAttribute("aria-hidden", "true"); card.dataset.snowmateGuide = "card";
      card.style.cssText = "position:fixed;left:8px;bottom:8px;max-width:min(420px,90vw);padding:4px 8px;border-radius:6px;background:rgba(20,20,24,.78);color:#fff;font:12px/1.4 Pretendard,system-ui,sans-serif;pointer-events:none;z-index:2147483647;";
      (document.body || document.documentElement).appendChild(card);
    }
    const next = ctx && (script().templates || {})[ctx] ? (script().templates[ctx][(state.tpl || {})[ctx] || 0] || "") : "";
    card.textContent = `${state.step + 1}/${steps().length} ${s.who} · ${s.say}${next ? `  F2 ${next}` : ""}`;
    card.style.display = "block";
  }
  const hideCard = () => { holding = false; clearTimeout(holdTimer); if (card) card.style.display = "none"; };
  document.addEventListener("keydown", (ev) => {
    if (!state.on) return;
    if (ev.key === "Control" && !ev.repeat) { holding = false; clearTimeout(holdTimer); holdTimer = setTimeout(() => { holding = true; showCard(); }, 200); return; }
    if (ev.ctrlKey && holding && (ev.key === "ArrowRight" || ev.key === "ArrowLeft")) {
      ev.preventDefault(); ev.stopPropagation();
      go(null, state.step + (ev.key === "ArrowRight" ? 1 : -1));
      return;
    }
    if (ev.ctrlKey && ev.key !== "Control") { clearTimeout(holdTimer); if (!holding) hideCard(); }          // Ctrl+C 같은 단축키는 띄우지 않는다
    if (ev.key === "F9") { const s = cur(); if (s && s.on === "F9") go(state.step, state.step + 1); }
  }, true);
  document.addEventListener("keyup", (ev) => { if (ev.key === "Control") hideCard(); }, true);
  window.addEventListener("blur", hideCard);

  // ---- 질문 템플릿 (질문창·검색칸) ----
  let typing = 0;
  const field = (e) => e instanceof HTMLElement && ((isPanel && e.id === "input") || (isTools && e.classList.contains("searchin")));
  const visibleField = () => {
    const e = isPanel ? document.getElementById("input") : document.querySelector(".searchin");
    return e && !e.disabled && e.getClientRects().length ? e : null;
  };
  const slot = (e) => (ctx ? (isTools ? `search:${ctx}` : ctx) : null);
  function typeInto(input, text) {
    clearInterval(typing);
    input.value = "";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    let i = 0;
    typing = setInterval(() => {
      if (document.activeElement && document.activeElement !== input && document.activeElement !== document.body) { clearInterval(typing); return; }          // 다른 칸으로 옮기면 멈춘다
      i += 1;
      input.value = text.slice(0, i);
      input.dispatchEvent(new Event("input", { bubbles: true }));
      if (i >= text.length) clearInterval(typing);
    }, TYPE_MS);
  }
  function tab(input, shift) {                                         // 그 칸에 다음(Shift면 이전) 템플릿. 넣었으면(또는 이 자리의 템플릿을 다 썼으면) true
    const key = input && slot(input), list = key && (script().templates || {})[key];
    if (!list || !list.length) return false;
    const at = (state.tpl || {})[key] || 0;
    if (!shift && input.value.trim()) return false;                    // 이미 쓴 글은 덮지 않는다
    const k = shift ? Math.max(0, at - 2) : at;                        // Shift+F2: 방금 넣은 것의 앞
    if (k < list.length) {
      input.focus();
      typeInto(input, list[k]);
      write({ tpl: { ...(state.tpl || {}), [key]: k + 1 } });
    }
    return true;
  }
  document.addEventListener("keydown", (ev) => {
    if (!state.on || ev.key !== "F2" || ev.ctrlKey || ev.altKey) return;
    if (isPanel || isTools) {
      ev.preventDefault(); ev.stopPropagation();
      tab(field(ev.target) ? ev.target : visibleField(), ev.shiftKey);          // 근거 단추 등 다른 곳에 있어도 그 창의 입력칸으로
      return;
    }
    // 질문창·검색창을 띄운 쪽(플레이어·강좌 화면): 키보드가 바깥(플레이어 단추)에 남아 있어도 F2는 열린 창의 템플릿으로
    const f = document.querySelector("iframe.snowmate-frame.open:not(.closing), iframe.snowmate-tools.open:not(.corner), .snowmate-home-card.open iframe.snowmate-home-frame");
    if (!f || !f.contentWindow || f.dataset.ready !== "1") return;
    ev.preventDefault(); ev.stopPropagation();
    try { f.contentWindow.focus(); f.contentWindow.postMessage({ sm: 1, type: "guide-fill", shift: ev.shiftKey }, f.dataset.origin || "*"); } catch (e) { /* 무시 */ }
  }, true);
  if (isPanel || isTools) {
    window.addEventListener("message", (e) => {
      if (e.source !== window.parent || !e.data || e.data.sm !== 1) return;
      if (e.data.type === "open" && typeof e.data.videoId === "string") ctx = e.data.videoId;
      if (e.data.type === "guide-fill" && state.on) tab(visibleField(), !!e.data.shift);
    });
  }
  if (isPanel) {                                                       // 질문을 보내면 「보내기」 단계를 넘긴다
    const sent = () => { const s = cur(), inp = document.getElementById("input"); if (state.on && s && s.on === "send" && inp && inp.value.trim()) go(state.step, state.step + 1); };
    document.addEventListener("keydown", (ev) => { if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing && ev.keyCode !== 229 && field(ev.target)) sent(); }, true);
    document.addEventListener("click", (ev) => { if (ev.target instanceof Element && ev.target.closest(".send")) sent(); }, true);
  }

  read().then(place);
  chrome.storage.onChanged.addListener((ch, area) => {
    if (area !== "local") return;
    if (ch.snowmateGuideScript) override = ch.snowmateGuideScript.newValue || null;
    if (!ch[KEY]) return;
    state = { on: false, step: 0, tpl: {}, ...(ch[KEY].newValue || {}) };
    if (!state.on) hideCard(); else if (holding) showCard();
    place();
  });
})();
