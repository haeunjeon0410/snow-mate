// 강좌 화면(course/view.php)의 학생용 「내 학습 기록」(R13 질문·북마크 모아보기): 영상을 보다 북마크한 곳과 저장한 답을 강좌의 영상별로 모아 보고, 시험 전에 한 번에 복습한다.
// 기록은 이 브라우저(chrome.storage.local)에만 있다. 항목을 누르면 그 영상을 열고 그 장면으로 이동한다(content.js가 영상이 시작되면 옮겨 준다).
// 왼쪽 메뉴에 항목을 더하는 방법은 교수자의 「학생 이해 피드백」과 같다(snowboard.js의 SnowmateMenu).
(() => {
  if (window !== window.top || window.__snowmateMylog) return;
  window.__snowmateMylog = true;
  const ID = "snowmate-mylog-entry", LABEL = "내 학습 기록";
  const alive = () => { try { return !!chrome.runtime.id; } catch (e) { return false; } };
  const pad = (n) => String(n).padStart(2, "0");
  const fmt = (sec) => { const s = Math.round(sec), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`; };
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

  // 이 강좌 화면의 영상: 영상 번호 → {title, cmid}. 영상 번호는 videoid.js가 기억해 둔 것만 쓴다(여기서 보기 페이지를 새로 열지 않는다).
  function courseVideos() {
    const out = {};
    document.querySelectorAll("li[id^=module-].modtype_xncommons").forEach((li) => {
      const a = li.querySelector("a.aalink"), n = li.querySelector(".instancename");
      const cmid = a && new URL(a.getAttribute("href"), location.href).searchParams.get("id");
      const vid = cmid && window.SnowmateVideoId && window.SnowmateVideoId.cached(cmid);
      if (!vid) return;
      const title = n ? [...n.childNodes].filter((x) => x.nodeType === 3).map((x) => x.nodeValue).join("").trim() : "";
      out[vid] = { title: title || "영상", cmid };
    });
    return out;
  }

  let host = null, hidden = [];
  const content = () => document.getElementById("page-content") || document.getElementById("region-main") || document.querySelector("[role=main]");

  function close() {
    if (host) host.remove();
    host = null;
    hidden.forEach(([c, d]) => { c.style.display = d; });
    hidden = [];
  }

  function open() {
    const area = content();
    if (!area || (host && host.isConnected)) return;
    hidden = [...area.children].map((c) => [c, c.style.display]);
    hidden.forEach(([c]) => { c.style.display = "none"; });
    host = el("div"); host.id = "snowmate-mylog";
    host.style.cssText = "display:block;max-width:1000px;margin:0 auto;padding:0 4px";
    const shadow = host.attachShadow({ mode: "open" });
    const link = el("link"); link.rel = "stylesheet"; link.href = chrome.runtime.getURL("dashboard.css");
    const style = el("style");
    style.textContent = `
      .seg { display: inline-flex; padding: 3px; border-radius: 10px; background: var(--surface-2, #eef1f5); }
      .seg button { height: 28px; padding: 0 14px; border: 0; border-radius: 8px; background: transparent; color: var(--text-2); font: 600 13px inherit; cursor: pointer; transition: background-color .12s, color .12s; }
      .seg button b { margin-left: 5px; font-weight: 600; color: var(--text-3); }
      .seg button.on { background: var(--surface, #fff); color: var(--primary); box-shadow: 0 1px 3px rgba(20, 35, 60, .14); }
      .seg button.on b { color: var(--primary); }
      .ml-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); gap: 12px; align-items: start; }
      .ml-row { display: flex; align-items: flex-start; gap: 14px; padding: 11px 6px; border-top: 1px solid var(--border); font-size: 14px; line-height: 1.5; cursor: pointer; }
      .ml-row:first-of-type { border-top: 0; }
      .ml-row:hover { background: var(--surface-2); }
      .ml-row:focus-visible, .ml-chip:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }
      .ml-go { display: inline-flex; align-items: center; gap: 5px; height: 26px; padding: 0 10px; border: 0; border-radius: 999px; background: var(--surface-2); color: var(--text-2); font-size: 12px; font-weight: 600; cursor: pointer; }
      .ml-go svg { fill: currentColor; } .ml-go:hover { background: var(--tint-2, #e3edfb); color: var(--primary); }
      .card-head { display: flex; align-items: center; gap: 10px; }
      .ml-none { padding: 14px 4px 6px; color: var(--text-3); font-size: 13px; }
      .ml-icon { flex: none; display: inline-flex; margin-top: 3px; color: var(--text-3); }
      .ml-body { flex: 1; min-width: 0; }
      .ml-q { font-weight: 600; }
      .ml-a { margin-top: 1px; font-size: 13px; color: var(--text-2); display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
      .ml-tag { flex: none; align-self: flex-start; margin-top: 3px; padding: 0 8px; border-radius: 999px; background: var(--surface-2); color: var(--text-3); font-size: 11.5px; font-weight: 600; }
      .ml-time { flex: none; width: 62px; justify-content: center; margin-top: 1px; }
      .ml-del { flex: none; display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px; padding: 0; border: 0; border-radius: 6px; background: transparent; color: var(--text-3); cursor: pointer; opacity: 0; transition: opacity .12s, background-color .12s; }
      .ml-row:hover .ml-del, .ml-chip:hover .ml-del, .ml-del:focus-visible { opacity: 1; }
      .ml-del:hover { background: var(--surface-2); color: var(--text); }
      .ml-chips { display: flex; flex-wrap: wrap; gap: 8px; padding: 10px 2px 6px; }
      .ml-chip { display: inline-flex; align-items: center; gap: 2px; padding: 3px 4px 3px 12px; border-radius: 999px; background: rgba(11, 99, 217, .09); color: #0a4fb0; font-size: 13px; font-weight: 600; cursor: pointer; }
      .ml-chip:hover { background: rgba(11, 99, 217, .15); }
      .ml-chip .ml-del { width: 18px; height: 18px; opacity: .5; color: #0a4fb0; }
      .ml-empty { display: flex; flex-direction: column; align-items: center; gap: 8px; padding: 18px 8px; text-align: center; color: var(--text-3); }
      .ml-empty img { width: 60px; height: auto; }`;
    const back = el("button", "snowmate-back"); back.type = "button"; back.append(SMI("arrow-left", 15), "강의 화면으로"); back.addEventListener("click", close);
    const root = el("div", "dash-root"), dash = el("div", "dash");
    root.appendChild(dash);
    const top = el("header", "top");
    const mascot = el("img"); mascot.src = chrome.runtime.getURL("img/mascot.png"); mascot.alt = ""; mascot.width = 44; mascot.height = 40;
    const seg = el("div", "seg"); seg.setAttribute("role", "tablist");
    const pick = el("select", "select"); pick.setAttribute("aria-label", "강의 선택");                  // 강의가 많아져도 하나씩 골라 볼 수 있다
    top.append(mascot, el("div", "h1", LABEL), el("span", "grow"), pick, seg);
    const body = el("div", "body");
    dash.append(top, body);
    shadow.append(link, style, back, root);
    area.prepend(host);
    host.scrollIntoView({ block: "start" });
    tab = null; sel = "all";
    render(body, seg, pick);
  }

  let tab = null, sel = "all";                              // tab: "q" 질문 / "s" 요약 / "z" 퀴즈, sel: 강의(영상 번호) 또는 "all"
  const KINDS = [["q", "질문", "message"], ["s", "요약", "list"], ["z", "퀴즈", "check"]];
  const inTab = (m, k) => (k === "q" ? m.kind === "q" : m.kind === "b" && m.src === k);
  async function render(body, seg, pick) {
    const all = (await chrome.storage.local.get("snowmateMarks")).snowmateMarks || {};
    const vids = courseVideos();
    const groups = Object.entries(vids).map(([vid, v]) => ({ vid, ...v, items: ((all[vid] || {}).items || []).filter((x) => x.kind === "q" || x.src).sort((a, b) => a.t - b.t) })).filter((g) => g.items.length);
    if (sel !== "all" && !groups.some((g) => g.vid === sel)) sel = "all";
    const every = Object.entries(vids).map(([vid, v]) => ({ vid, ...v }));                     // 기록이 없는 강의도 고를 수 있다
    pick.replaceChildren(...[{ vid: "all", title: "전체 강의" }, ...every].map((g) => { const o = el("option", null, g.title); o.value = g.vid; o.selected = g.vid === sel; return o; }));
    pick.onchange = () => { sel = pick.value; render(body, seg, pick); };
    const scoped = sel === "all" ? groups : groups.filter((g) => g.vid === sel);
    const count = (k) => scoped.reduce((n, g) => n + g.items.filter((m) => inTab(m, k)).length, 0);
    if (!tab) tab = (KINDS.find(([k]) => count(k)) || KINDS[0])[0];
    seg.replaceChildren(...KINDS.map(([k, label]) => {
      const b = el("button", k === tab ? "on" : "", label); b.type = "button"; b.setAttribute("role", "tab"); b.setAttribute("aria-selected", String(k === tab));
      b.appendChild(el("b", null, String(count(k))));
      b.addEventListener("click", () => { tab = k; render(body, seg, pick); });
      return b;
    }));
    const kind = tab, mine = scoped.map((g) => ({ ...g, items: g.items.filter((m) => inTab(m, kind)) })).filter((g) => g.items.length);
    const open = async (g, t) => {
      await chrome.storage.local.set({ snowmatePendingSeek: { videoId: g.vid, t: t || 0, at: Date.now() } });
      location.href = new URL(`/mod/xncommons/viewer.php?id=${encodeURIComponent(g.cmid)}`, location.href).href;
    };
    const delBtn = (g, m) => {
      const del = el("button", "ml-del"); del.type = "button"; del.title = "삭제"; del.setAttribute("aria-label", "삭제"); del.appendChild(SMI("x", 12));
      del.addEventListener("click", async (e) => {
        e.stopPropagation();
        const cur = (await chrome.storage.local.get("snowmateMarks")).snowmateMarks || {};
        if (cur[g.vid] && cur[g.vid].items) cur[g.vid].items = cur[g.vid].items.filter((x) => x.id !== m.id);
        await chrome.storage.local.set({ snowmateMarks: cur });
        render(body, seg, pick);
      });
      return del;
    };
    const press = (node) => node.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === node) { e.preventDefault(); node.click(); } });
    const grid = el("div", "ml-grid");
    const shown = sel === "all" ? (mine.length ? mine : []) : (mine.length ? mine : [{ ...every.find((g) => g.vid === sel), items: [] }].filter((g) => g.vid));
    if (!shown.length) {
      const empty = el("p", "ml-empty"), em = el("img"); em.src = chrome.runtime.getURL("img/mascot-look.png"); em.alt = "";
      empty.append(em, "저장한 것이 아직 없어요"); body.replaceChildren(empty); return;
    }
    shown.forEach((g) => {
      const card = el("section", "card");
      const head = el("div", "card-head");
      const go = el("button", "ml-go"); go.type = "button"; go.append(SMI("play", 11), "영상 보기"); go.addEventListener("click", () => open(g, 0));            // 강의 바로가기
      head.append(el("h2", "h2", g.title), el("span", "grow"), el("span", "chart-unit", `${g.items.length}개`), go);
      card.appendChild(head);
      if (!g.items.length) card.appendChild(el("p", "ml-none", kind === "q" ? "저장한 질문이 없어요" : kind === "s" ? "북마크한 단원 정리가 없어요" : "북마크한 문제가 없어요"));
      g.items.forEach((x) => {
        const row = el("div", "ml-row"); row.tabIndex = 0; row.setAttribute("role", "button");
        const icon = el("span", "ml-icon"); icon.appendChild(SMI(kind === "q" ? "message" : kind === "s" ? "list" : "check", 15));
        const bodyEl = el("div", "ml-body");
        bodyEl.appendChild(el("div", "ml-q", x.text || (kind === "s" ? "단원 정리" : "")));
        if (x.answer) bodyEl.appendChild(el("div", "ml-a", kind === "z" ? `정답 · ${x.answer}` : x.answer));
        row.append(icon, bodyEl);
        if (kind === "q") { const chip = el("span", "chip ml-time", fmt(x.t)); chip.prepend(SMI("play", 11)); row.appendChild(chip); }
        row.append(delBtn(g, x));
        row.addEventListener("click", () => open(g, kind === "q" ? x.t : 0)); press(row);
        card.appendChild(row);
      });
      grid.appendChild(card);
    });
    body.replaceChildren(grid);
  }

  const apply = ({ role }) => {
    if (!alive()) return;
    if (role === "student") window.SnowmateMenu && window.SnowmateMenu.add(ID, LABEL, open, 1);
    else { if (window.SnowmateMenu) window.SnowmateMenu.remove(ID); close(); }
  };
  let timer = 0;
  const keep = () => { clearTimeout(timer); timer = setTimeout(() => SnowmateRole.get().then((v) => { if (v.role === "student" && !document.getElementById(ID)) apply(v); }), 400); };
  SnowmateRole.get().then(apply);
  SnowmateRole.onChange(apply);
  new MutationObserver(keep).observe(document.body, { childList: true, subtree: true });
})();
