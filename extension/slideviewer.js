// 강의자료 크게 보기 (강좌 페이지용). 질문창의 쪽 화면을 누르면 페이지 위에 크게 띄우고 PDF 뷰어처럼 이전·다음 쪽으로 넘긴다 (단추, 방향키, Esc).
// 영상 위의 것(content.js openViewer)과 같은 모양·조작이다. 그쪽은 플레이어의 전체화면 요소 안에 붙이고 플레이어 단축키와 얽혀 있어 그대로 두고, 강좌 페이지에서 쓰는 것만 여기 둔다.
// 쪽 화면은 background가 서버에서 받아 data 주소로 돌려준다 (페이지는 서버를 직접 부르지 않는다).
window.SnowmateSlideViewer = (() => {
  const cache = new Map(), CACHE_MAX = 12, ID = /^[A-Za-z0-9_-]{1,64}$/;
  const ask = (msg) => new Promise((resolve) => { try { chrome.runtime.sendMessage(msg, (res) => resolve(chrome.runtime.lastError ? null : res)); } catch (e) { resolve(null); } });
  const getSlide = async (videoId, page) => {
    const k = `${videoId}/${page}`;
    if (cache.has(k)) { const u = cache.get(k); cache.delete(k); cache.set(k, u); return u; }            // 쓴 것은 맨 뒤로
    const res = await ask({ type: "slide", videoId, page });
    const u = res && res.ok ? res.url : null;
    if (u) { cache.set(k, u); while (cache.size > CACHE_MAX) cache.delete(cache.keys().next().value); }          // 쪽 이미지는 크므로 최근 것만 둔다
    return u;
  };
  let viewer = null, asker = null;                                                // asker: 강좌 홈 질문창이 등록한다 (자료 보며 묻기, C). (on) => 질문창 폭(px)
  function close() {
    if (!viewer) return;
    document.removeEventListener("keydown", viewer.onKey, true);
    if (viewer.asking && asker) asker(false);
    viewer.root.remove(); viewer = null;
  }
  async function open(videoId, page) {
    if (!ID.test(String(videoId)) || !Number.isInteger(page) || page < 1) return;
    close();
    if (/^sup-.+-\d+$/.test(videoId)) chrome.runtime.sendMessage({ type: "supplement-view", id: Number(videoId.split("-").pop()) }).catch(() => {});          // 보충 자료를 연 학생 수 (이름 없이)
    const make = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
    const root = make("div", "snowmate-viewer"); root.setAttribute("role", "dialog"); root.setAttribute("aria-label", "강의자료");
    const bar = make("div", "sv-bar"), title = make("span", "sv-title"), x = make("button", "sv-close"); x.type = "button"; x.setAttribute("aria-label", "닫기"); x.append(SMI("x", 18));
    const supId = /^sup-.+-(\d+)$/.exec(videoId);
    if (supId) {                                                                    // 보충 자료: 북마크와 PDF 받기 (ADR-0047)
      const id = Number(supId[1]), acts = make("div", "sv-acts");
      const act = (icon, label, fn) => { const b = make("button", "sv-close"); b.type = "button"; b.title = label; b.setAttribute("aria-label", label); b.append(SMI(icon, 16)); b.addEventListener("click", fn); return b; };
      const mark = act("bookmark", "북마크", () => { const on = !mark.classList.contains("on"); mark.classList.toggle("on", on); mark.setAttribute("aria-pressed", String(on)); mark.classList.remove("pop"); if (on) { void mark.offsetWidth; mark.classList.add("pop"); } chrome.runtime.sendMessage({ type: "supplement-mark", id, on }).catch(() => {}); });
      chrome.storage.local.get("snowmateSupMarks").then((v) => { const on = (v.snowmateSupMarks || []).includes(id); mark.classList.toggle("on", on); mark.setAttribute("aria-pressed", String(on)); }).catch(() => {});
      acts.append(mark, act("download", "PDF 받기", () => chrome.runtime.sendMessage({ type: "open-pdf", id }).catch(() => {})), x);
      bar.append(title, acts);
    } else bar.append(title, x);
    const stage = make("div", "sv-stage"), prev = make("button", "sv-nav"), next = make("button", "sv-nav"), img = make("img", "sv-img");
    prev.append(SMI("left", 26)); next.append(SMI("right", 26));
    prev.type = next.type = "button"; prev.setAttribute("aria-label", "이전 쪽"); next.setAttribute("aria-label", "다음 쪽"); img.alt = "";
    stage.append(prev, img, next);
    if (asker) {                                                                    // 자료 보며 묻기 (C, 11/26): 마스코트를 누르면 크게 보기가 비키고 강좌 홈 질문창이 옆에 열린다
      const ask = make("button", "sv-ask"), face = make("img");
      ask.type = "button"; ask.title = "이 쪽에 대해 묻기"; ask.setAttribute("aria-label", "이 쪽에 대해 묻기");
      face.src = chrome.runtime.getURL("img/mascot-snow.png"); face.alt = "";
      ask.appendChild(face);
      ask.addEventListener("click", (e) => {
        e.stopPropagation();
        if (!viewer || viewer.root !== root || !asker) return;
        viewer.asking = true;
        const b = asker(true);
        root.classList.add("beside");
        if (b) place(b.left, b.right);
      });
      stage.appendChild(ask);
    }
    root.append(bar, stage);
    let total = 0, cur = page, token = 0, counted = false, name = null;           // name: 그 강의 이름 (강좌 홈의 답은 여러 강의의 자료를 인용한다)
    const show = async (p) => {
      const mine = ++token;
      cur = Math.min(Math.max(1, p), total || p);
      if (viewer && viewer.root === root) viewer.page = cur;
      const what = name || (supId ? "보충 자료" : "강의자료");
      title.textContent = total ? `${what} ${cur} / ${total}쪽` : `${what} ${cur}쪽`;
      prev.disabled = cur <= 1; next.disabled = !!total && cur >= total;
      img.classList.add("loading");
      const url = await getSlide(videoId, cur);
      if (!viewer || viewer.root !== root || mine !== token) return;
      if (!url && counted && !total && cur > 1) { total = cur - 1; show(total); return; }          // 쪽수를 모를 때 없는 쪽에 닿으면 그 앞 쪽이 마지막이다
      if (url) { img.src = url; img.classList.remove("loading"); } else { img.removeAttribute("src"); title.textContent += " (화면을 불러오지 못했어요)"; }
      if (!prev.disabled) getSlide(videoId, cur - 1);                // 이웃 쪽을 미리 받아 둔다
      if (!next.disabled) getSlide(videoId, cur + 1);
    };
    const go = (d) => { if ((d < 0 && !prev.disabled) || (d > 0 && !next.disabled)) show(cur + d); };
    const onKey = (e) => {
      if (e.key === "Escape") close();
      else if (e.key === "ArrowLeft" || e.key === "PageUp") go(-1);
      else if (e.key === "ArrowRight" || e.key === "PageDown") go(1);
      else return;
      e.preventDefault(); e.stopPropagation();
    };
    prev.addEventListener("click", () => go(-1)); next.addEventListener("click", () => go(1)); x.addEventListener("click", close);
    root.addEventListener("click", (e) => { if (e.target === root || e.target === stage) close(); });
    document.addEventListener("keydown", onKey, true);
    viewer = { root, onKey, doc: videoId, page: cur, asking: false };
    document.body.appendChild(root);
    root.tabIndex = -1; root.focus({ preventScroll: true });          // 질문창(iframe)에서 눌렀으므로 키보드 초점을 이쪽으로 가져와야 방향키·Esc가 듣는다
    show(page);
    const res = await ask({ type: "slide-count", videoId });
    total = res && res.ok ? res.pages : 0; counted = true; name = res && res.ok && !supId ? res.title || null : null;
    if (viewer && viewer.root === root) show(cur);
  }
  // 크게 보기 옆에서 물을 때: 질문창이 있는 쪽을 비운다 (질문창을 옮기거나 크기를 바꾸면 coursechat.js가 다시 부른다)
  function place(left, right) {
    if (!viewer || !viewer.asking) return;
    const vw = window.innerWidth, st = viewer.root.style;
    if ((left + right) / 2 >= vw / 2) { st.left = ""; st.right = `${Math.max(0, Math.round(vw - left + 12))}px`; }
    else { st.right = ""; st.left = `${Math.round(right + 12)}px`; }
  }
  return { open, close, isOpen: () => !!viewer, setAsker: (fn) => { asker = typeof fn === "function" ? fn : null; },
           context: () => (viewer && viewer.asking ? { doc: viewer.doc, page: viewer.page } : null),
           place: (l, r) => place(l, r),
           unbeside: () => { if (viewer && viewer.asking) { viewer.asking = false; viewer.root.classList.remove("beside"); viewer.root.style.right = ""; viewer.root.style.left = ""; } } };
})();
