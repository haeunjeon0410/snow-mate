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
  let viewer = null;
  function close() {
    if (!viewer) return;
    document.removeEventListener("keydown", viewer.onKey, true);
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
      const pdf = act("download", "PDF 받기", () => chrome.runtime.sendMessage({ type: "open-pdf", id }, (r) => {          // 서버가 꺼졌거나 그사이 내린 자료: 눌러도 아무 일도 없던 것
        if (chrome.runtime.lastError || !r || !r.ok) { const n = make("span", "sv-note", "PDF를 받지 못했어요"); pdf.before(n); setTimeout(() => n.remove(), 3000); }
      }));
      acts.append(mark, pdf, x);
      bar.append(title, acts);
    } else bar.append(title, x);
    const stage = make("div", "sv-stage"), prev = make("button", "sv-nav"), next = make("button", "sv-nav"), img = make("img", "sv-img");
    prev.append(SMI("left", 26)); next.append(SMI("right", 26));
    prev.type = next.type = "button"; prev.setAttribute("aria-label", "이전 쪽"); next.setAttribute("aria-label", "다음 쪽"); img.alt = "";
    const wait = make("div", "sv-wait"), paper = make("div", "sv-paper"), peek = make("img", "sv-peek");          // 첫 쪽을 받는 동안: 빈 회색 화면이면 멈춘 것처럼 보였다 (11/28)
    peek.src = chrome.runtime.getURL("img/mascot-peek.png"); peek.alt = "";
    paper.append(make("b"), ...[78, 92, 64, 86, 70].map((w, i) => { const l = make("i"); l.style.setProperty("--w", `${w}%`); l.style.animationDelay = `${i * 0.22}s`; return l; }));
    wait.append(make("div", "sv-wait-in"), make("span", "sv-wait-t", "불러오는 중"));
    wait.firstChild.append(peek, paper);
    stage.append(prev, img, next, wait);
    root.append(bar, stage);
    let total = 0, cur = page, token = 0, counted = false, name = null;           // name: 그 강의 이름 (강좌 홈의 답은 여러 강의의 자료를 인용한다)
    const show = async (p) => {
      const mine = ++token;
      cur = Math.min(Math.max(1, p), total || p);
      const what = name || (supId ? "보충 자료" : "강의자료");
      title.textContent = total ? `${what} ${cur} / ${total}쪽` : `${what} ${cur}쪽`;
      prev.disabled = cur <= 1; next.disabled = !!total && cur >= total;
      img.classList.add("loading");
      wait.hidden = !!img.getAttribute("src");                       // 이미 보던 쪽이 있으면 그 쪽을 흐리게 두고, 처음이면 기다림 화면
      const url = await getSlide(videoId, cur);
      if (!viewer || viewer.root !== root || mine !== token) return;
      if (!url && counted && !total && cur > 1) { total = cur - 1; show(total); return; }          // 쪽수를 모를 때 없는 쪽에 닿으면 그 앞 쪽이 마지막이다
      wait.hidden = true;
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
    viewer = { root, onKey };
    document.body.appendChild(root);
    root.tabIndex = -1; root.focus({ preventScroll: true });          // 질문창(iframe)에서 눌렀으므로 키보드 초점을 이쪽으로 가져와야 방향키·Esc가 듣는다
    show(page);
    const res = await ask({ type: "slide-count", videoId });
    total = res && res.ok ? res.pages : 0; counted = true; name = res && res.ok && !supId ? res.title || null : null;
    if (viewer && viewer.root === root) show(cur);
  }
  return { open, close, isOpen: () => !!viewer };
})();
