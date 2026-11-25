// 강좌 화면(course/view.php)의 학생용 「내 학습 기록」(R13 질문·북마크 모아보기): 영상을 보다 북마크한 곳과 저장한 답을 강좌의 영상별로 모아 보고, 시험 전에 한 번에 복습한다.
// 기록은 이 브라우저(chrome.storage.local)에만 있다. 항목을 누르면 그 영상을 열고 그 장면으로 이동한다(content.js가 영상이 시작되면 옮겨 준다).
// 왼쪽 메뉴에 항목을 더하는 방법은 교수자의 「학생 이해 피드백」과 같다(snowboard.js의 SnowmateMenu).
(() => {
  if (window !== window.top || window.__snowmateMylog) return;
  window.__snowmateMylog = true;
  const ID = "snowmate-mylog-entry", LABEL = "내 학습 기록", HASH = "snowmate-log";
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
    if (location.hash === `#${HASH}`) { try { history.replaceState(history.state, "", location.pathname + location.search); } catch (e) { /* 무시 */ } }
  }

  function open() {
    const area = content();
    if (!area || (host && host.isConnected)) return;
    hidden = [...area.children].map((c) => [c, c.style.display]);
    hidden.forEach(([c]) => { c.style.display = "none"; });
    host = el("div"); host.id = "snowmate-mylog";
    host.style.cssText = "display:block;padding:0 8px";
    const shadow = host.attachShadow({ mode: "open" });
    const link = el("link"); link.rel = "stylesheet"; link.href = chrome.runtime.getURL("dashboard.css");
    const style = el("style");
    style.textContent = `
      .seg { display: inline-flex; padding: 3px; border-radius: 10px; background: var(--surface-2, #eef1f5); }
      .seg button { height: 28px; padding: 0 14px; border: 0; border-radius: 8px; background: transparent; color: var(--text-2); font-size: 13px; font-weight: 600; cursor: pointer; transition: background-color .12s, color .12s; }
      .seg button b { margin-left: 5px; font-weight: 600; color: var(--text-3); }
      .seg button.on { background: var(--surface, #fff); color: var(--primary); box-shadow: 0 1px 3px rgba(20, 35, 60, .14); }
      .seg button.on b { color: var(--primary); }
      .ml-grid { display: flex; gap: 12px; align-items: flex-start; }                                          /* 패들렛처럼: 앞의 카드부터 열마다 하나씩 채우고, 그 밑으로 가장 짧은 열에 이어 붙는다 */
      .ml-col { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; gap: 12px; }
      .ml-row { position: relative; display: flex; align-items: flex-start; gap: 14px; padding: 12px 6px; border-top: 1px solid var(--border); font-size: 14px; line-height: 1.5; cursor: pointer; }
      .ml-row:first-of-type { border-top: 0; }
      .ml-row:hover { background: var(--surface-2); }
      .ml-row:focus-visible, .ml-chip:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }
      .ml-title { display: inline-flex; align-items: center; gap: 8px; padding: 0; border: 0; background: transparent; color: var(--text); font-size: 15px; font-weight: 700; line-height: 1.4; cursor: pointer; text-align: left; }
      .ml-title svg { flex: none; color: var(--text-3); }
      .ml-title:hover span { text-decoration: underline; }
      .ml-title:hover svg { color: var(--primary); }
      .card-head { display: flex; align-items: center; gap: 10px; }
      .ml-none { padding: 14px 4px 6px; color: var(--text-3); font-size: 13px; }
      .ml-time-text, .ml-count { flex: none; width: 56px; text-align: right; color: var(--text-3); font-size: 12.5px; font-variant-numeric: tabular-nums; white-space: nowrap; }     /* 시각과 개수는 알약 없이 글자로, 같은 폭의 오른쪽 열에 맞춘다 */
      .ml-time-text { display: inline-flex; align-items: center; justify-content: center; width: 56px; height: 22px; margin-top: 1px; border-radius: 999px; background: var(--surface-2); color: var(--text-2); font-weight: 600; }          /* 시각만 회색 알약 */
      .ml-count { margin-right: 6px; }                                                                         /* 행의 안쪽 여백과 같게: 개수와 시각의 오른쪽 끝이 한 줄 */
      .ml-icon { flex: none; display: inline-flex; margin-top: 3px; color: var(--text-3); }
      .ml-body { flex: 1; min-width: 0; }
      .ml-q { font-weight: 600; }
      .ml-a { margin-top: 1px; font-size: 13px; color: var(--text-2); display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
      .ml-tag { flex: none; align-self: flex-start; margin-top: 3px; padding: 0 8px; border-radius: 999px; background: var(--surface-2); color: var(--text-3); font-size: 11.5px; font-weight: 600; }
      .ml-row > .ml-del { position: absolute; right: -20px; top: 13px; }
      .ml-del { flex: none; display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px; padding: 0; border: 0; border-radius: 6px; background: transparent; color: var(--text-3); cursor: pointer; opacity: 0; transition: opacity .12s, background-color .12s; }
      .ml-row:hover .ml-del, .ml-chip:hover .ml-del, .ml-del:focus-visible { opacity: 1; }
      .ml-del:hover { background: var(--surface-2); color: var(--text); }
      .ml-chips { display: flex; flex-wrap: wrap; gap: 8px; padding: 10px 2px 6px; }
      .ml-chip { display: inline-flex; align-items: center; gap: 2px; padding: 3px 4px 3px 12px; border-radius: 999px; background: rgba(11, 99, 217, .09); color: #0a4fb0; font-size: 13px; font-weight: 600; cursor: pointer; }
      .ml-chip:hover { background: rgba(11, 99, 217, .15); }
      .ml-chip .ml-del { width: 18px; height: 18px; opacity: .5; color: #0a4fb0; }
      .ml-row.open { background: var(--surface-2); }
      .ml-row.q .ml-a { display: block; -webkit-line-clamp: unset; white-space: pre-wrap; overflow: visible; }
      .ml-row .ml-a.full { display: block; -webkit-line-clamp: unset; white-space: pre-wrap; overflow: visible; }
      .ml-detail { margin-top: 8px; padding-top: 8px; border-top: 1px solid var(--border); font-size: 13px; line-height: 1.6; color: var(--text); cursor: auto; }
      .ml-detail h3 { margin: 10px 0 3px; font-size: 12.5px; font-weight: 700; color: var(--primary); }
      .ml-detail h3:first-child { margin-top: 0; }
      .ml-detail ul { margin: 0; padding-left: 18px; }
      .ml-detail li { margin: 1px 0; }
      .ml-detail .gist { margin: 0 0 6px; font-weight: 600; }
      .ml-detail ol { margin: 0; padding: 0; list-style: none; }
      .ml-detail ol li { display: flex; gap: 8px; margin: 3px 0; }
      .ml-detail ol li.right { color: #0a7a3d; font-weight: 600; }
      .ml-detail ol li b { flex: none; width: 16px; }
      .ml-detail .note { display: block; font-weight: 400; color: var(--text-2); font-size: 12.5px; }
      .ml-empty { display: flex; flex-direction: column; align-items: center; gap: 8px; padding: 18px 8px; text-align: center; color: var(--text-3); }
      .ml-empty img { width: 60px; height: auto; }
      .ml-title.static { cursor: default; }
      .ml-row.sup { cursor: default; align-items: center; }
      .ml-row.sup:hover { background: transparent; }
      .ml-row.sup .ml-icon { margin-top: 0; }
      .ml-acts { flex: none; display: flex; gap: 2px; }
      .ml-act { display: inline-flex; align-items: center; justify-content: center; width: 28px; height: 28px; padding: 0; border: 0; border-radius: 8px; background: transparent; color: var(--text-3); cursor: pointer; transition: background-color .12s, color .12s; }
      .ml-act:hover { background: var(--surface-2); color: var(--text); }
      .ml-act:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }
      .ml-act.on { color: var(--primary); }
      .ml-act.on svg { fill: currentColor; }`;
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
    try { history.replaceState(history.state, "", `${location.pathname}${location.search}#${HASH}`); } catch (e) { /* 무시 */ }
    tab = null; sel = "all";
    render(body, seg, pick);
  }

  let tab = null, sel = "all", seeding = null;                              // tab: "q" 질문 / "s" 요약, sel: 강의(영상 번호) 또는 "all"
  const KINDS = [["q", "질문", "message"], ["s", "요약", "list"], ["p", "보충 자료", "file"]];           // p: 교수자가 올린 보충 자료 (북마크한 것 + 이 강좌 전체, ADR-0047)
  const courseId = () => { const id = new URLSearchParams(location.search).get("id"); return /^\d+$/.test(id || "") ? id : null; };
  const inTab = (m, k) => (k === "q" ? m.kind === "q" : m.kind === "b" && m.src === k);
  // 북마크한 단원 정리의 전체 내용 (저장할 때 같이 넣어 둔 것). 옛 북마크는 내용이 없어 제목만 있다.
  const api = (path) => new Promise((resolve) => { try { chrome.runtime.sendMessage({ type: "api", path, method: "GET" }, (r) => resolve(chrome.runtime.lastError || !r || !r.ok ? null : r.data)); } catch (e) { resolve(null); } });
  // 내용 없이 저장된 옛 북마크는 서버에 이미 만들어 둔 단원 정리에서 읽어 채운다 (새로 만들지 않아 크레딧이 들지 않는다)
  async function loadDetail(g, kind, x) {
    const D = window.SnowmateDetail;
    const [s, c] = await Promise.all([api(`/lecture/${g.vid}/summary`), api(`/lecture/${g.vid}/chapters`)]);
    return s ? D.summaryDetail(s, (c && c.chapters) || []) : null;
  }
  function detailOf(kind, x, g) {
    const box = el("div", "ml-detail");
    box.addEventListener("click", (e) => e.stopPropagation());
    if (!x.detail) {
      box.appendChild(el("p", "ml-none", "불러오는 중"));
      loadDetail(g, kind, x).then(async (d) => {
        if (!d) { box.replaceChildren(el("p", "ml-none", "내용을 불러오지 못했어요.")); return; }
        x.detail = d; fill(box, kind, d);
        try { const cur = (await chrome.storage.local.get("snowmateMarks")).snowmateMarks || {}; const it = ((cur[g.vid] || {}).items || []).find((m) => m.id === x.id); if (it) { it.detail = d; await chrome.storage.local.set({ snowmateMarks: cur }); } } catch (e) { /* 저장하지 못해도 이번 화면에는 보인다 */ }
      });
      return box;
    }
    fill(box, kind, x.detail); return box;
  }
  function fill(box, kind, d) {
    box.replaceChildren();
    if (d.gist) box.appendChild(el("p", "gist", d.gist));
    (d.sections || []).forEach((sec) => {
      if (sec.h) box.appendChild(el("h3", null, sec.h));
      const ul = el("ul"); (sec.items || []).forEach((t) => ul.appendChild(el("li", null, t))); box.appendChild(ul);
    });
    if ((d.terms || []).length) { box.appendChild(el("h3", null, "용어")); const ul = el("ul"); d.terms.forEach((t) => ul.appendChild(el("li", null, t))); box.appendChild(ul); }
  }
  // 보충 자료: 북마크한 것을 위에, 그 아래 이 강좌에 올라온 나머지를 주차 순으로. 행마다 북마크와 PDF 받기
  function supCards(list, marks, redraw) {
    const wrap = el("div", "ml-grid"), col = el("div", "ml-col");
    wrap.appendChild(col);
    if (!list.length) {
      const empty = el("p", "ml-empty"), em = el("img"); em.src = chrome.runtime.getURL("img/mascot-look.png"); em.alt = "";
      empty.append(em, "올라온 보충 자료가 없어요"); return empty;
    }
    const act = (icon, label, fn) => { const b = el("button", "ml-act"); b.type = "button"; b.title = label; b.setAttribute("aria-label", label); b.appendChild(SMI(icon, 15)); b.addEventListener("click", fn); return b; };
    const row = (x) => {
      const r = el("div", "ml-row sup"), icon = el("span", "ml-icon"), b = el("div", "ml-body"), acts = el("div", "ml-acts");
      icon.appendChild(SMI("file", 15));
      b.appendChild(el("div", "ml-q", x.title));
      const on = marks.has(x.id);
      const mark = act("bookmark", "북마크", async () => {
        try { await chrome.runtime.sendMessage({ type: "supplement-mark", id: x.id, on: !on }); } catch (e) { /* 무시 */ }
        redraw();
      });
      mark.classList.toggle("on", on); mark.setAttribute("aria-pressed", String(on));
      acts.append(mark, act("download", "PDF 받기", () => { try { chrome.runtime.sendMessage({ type: "open-pdf", id: x.id }); } catch (e) { /* 무시 */ } }));
      r.append(icon, b, el("span", "ml-tag", x.week != null ? `${x.week}주차` : ""), acts);
      return r;
    };
    const card = (name, items) => {
      const c = el("section", "card"), head = el("div", "card-head");
      head.append(el("div", "ml-title static", name), el("span", "grow"), el("span", "ml-count", `${items.length}개`));
      c.appendChild(head);
      items.forEach((x) => c.appendChild(row(x)));
      return c;
    };
    const byWeek = (a, b) => (a.week ?? 99) - (b.week ?? 99) || a.id - b.id;
    const saved = list.filter((x) => marks.has(x.id)).sort(byWeek), rest = list.filter((x) => !marks.has(x.id)).sort(byWeek);          // 같은 자료를 두 번 보이지 않는다
    if (saved.length) col.appendChild(card("북마크", saved));
    if (rest.length) col.appendChild(card("이 강좌 보충 자료", rest));
    return wrap;
  }
  async function render(body, seg, pick) {
    if (!seeding && window.SnowmateDemoMarks) {                                            // 예시 채우기는 한 번만, 처음 열 때 잠깐(1.5초)만 기다린다: 서버가 느려도 내 기록은 바로 보이고, 채워지면 화면을 다시 그린다
      seeding = window.SnowmateDemoMarks.ensure().then(() => { if (host && host.isConnected) render(body, seg, pick); }).catch(() => {});
      await Promise.race([seeding, new Promise((r) => setTimeout(r, 1500))]);
    }
    const store = await chrome.storage.local.get(["snowmateMarks", "snowmateSupMarks"]);
    const all = store.snowmateMarks || {}, supMarks = new Set(store.snowmateSupMarks || []);
    const cid = courseId(), supRes = cid ? await api(`/supplements/course?course=${cid}`) : null;
    const sups = ((supRes && supRes.items) || []).filter((x) => Number.isInteger(x.id));
    const vids = courseVideos();
    const groups = Object.entries(vids).map(([vid, v]) => ({ vid, ...v, items: ((all[vid] || {}).items || []).filter((x) => x.kind === "q" || x.src === "s").sort((a, b) => a.t - b.t) })).filter((g) => g.items.length);          // 옛 퀴즈 북마크(src "z")는 보이지 않는다
    if (sel !== "all" && !groups.some((g) => g.vid === sel)) sel = "all";
    pick.replaceChildren(...[{ vid: "all", title: "전체 강의" }, ...groups].map((g) => { const o = el("option", null, g.title); o.value = g.vid; o.selected = g.vid === sel; return o; }));
    pick.onchange = () => { sel = pick.value; render(body, seg, pick); };
    const scoped = sel === "all" ? groups : groups.filter((g) => g.vid === sel);
    const supScoped = sel === "all" ? sups : sups.filter((x) => x.video_id === sel);
    const count = (k) => (k === "p" ? supScoped.length : scoped.reduce((n, g) => n + g.items.filter((m) => inTab(m, k)).length, 0));
    if (!tab) tab = (KINDS.find(([k]) => count(k)) || KINDS[0])[0];
    seg.replaceChildren(...KINDS.map(([k, label]) => {
      const b = el("button", k === tab ? "on" : "", label); b.type = "button"; b.setAttribute("role", "tab"); b.setAttribute("aria-selected", String(k === tab));
      b.appendChild(el("b", null, String(count(k))));
      b.addEventListener("click", () => { tab = k; render(body, seg, pick); });
      return b;
    }));
    const kind = tab, mine = scoped.map((g) => ({ ...g, items: g.items.filter((m) => inTab(m, kind)) })).filter((g) => g.items.length);
    if (kind === "p") { body.replaceChildren(supCards(supScoped, supMarks, () => render(body, seg, pick))); return; }
    const open = async (g, t) => {
      const url = new URL(`/mod/xncommons/viewer.php?id=${encodeURIComponent(g.cmid)}`, location.href).href;
      const w = window.open(url, "_blank");                                  // 누른 바로 그 순간에 연다(팝업 차단을 피한다). 이동할 장면은 새 탭이 영상을 시작하기 전에 맡겨 둔다
      await chrome.storage.local.set({ snowmatePendingSeek: { videoId: g.vid, t: t || 0, at: Date.now() } });
      if (!w) location.href = url;                 // 강좌 화면에서처럼 새 창으로 연다: SNOWBOARD 영상 화면의 X 단추는 창을 닫는(self.close) 방식이라 같은 탭에서 열면 눌러도 안 닫힌다. 학습 기록은 원래 탭에 그대로 남는다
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
    const grid = el("div", "ml-grid"), cards = [];
    const shown = mine.length ? mine : (sel === "all" ? [] : scoped.map((g) => ({ ...g, items: [] })));
    if (!shown.length) {
      const empty = el("p", "ml-empty"), em = el("img"); em.src = chrome.runtime.getURL("img/mascot-look.png"); em.alt = "";
      empty.append(em, "저장한 것이 아직 없어요"); body.replaceChildren(empty); return;
    }
    shown.forEach((g) => {
      const card = el("section", "card");
      const head = el("div", "card-head");
      const title = el("button", "ml-title"); title.type = "button"; title.title = "영상 보기"; title.append(el("span", null, g.title), SMI("play", 11)); title.addEventListener("click", () => open(g, 0));   // 강의 이름이 영상으로 가는 링크
      head.append(title, el("span", "grow"), el("span", "ml-count", `${g.items.length}개`));
      card.appendChild(head);
      if (!g.items.length) card.appendChild(el("p", "ml-none", kind === "q" ? "저장한 질문이 없어요" : "북마크한 단원 정리가 없어요"));
      g.items.forEach((x) => {
        const row = el("div", kind === "q" ? "ml-row q" : "ml-row"); row.tabIndex = 0; row.setAttribute("role", "button"); row.setAttribute("aria-expanded", "false");
        const icon = el("span", "ml-icon"); icon.appendChild(SMI(kind === "q" ? "message" : "list", 15));
        const bodyEl = el("div", "ml-body");
        bodyEl.appendChild(el("div", "ml-q", x.text || (kind === "s" ? "단원 정리" : "")));
        const ans = x.answer ? el("div", "ml-a", x.answer) : null;
        if (ans) bodyEl.appendChild(ans);
        let detail = null;
        row.append(icon, bodyEl);
        if (kind === "q") row.appendChild(el("span", "ml-time-text", fmt(x.t)));                                  // 눌러서 그 장면으로 가는 항목이라 시각을 오른쪽 열에 (카드 머리의 개수와 같은 줄)
        row.appendChild(delBtn(g, x));                                                                           // 지우기는 행 오른쪽 바깥 여백에 (자리를 차지하지 않는다)
        const toggle = () => {
          const on = row.classList.toggle("open"); row.setAttribute("aria-expanded", String(on));
          if (ans) ans.classList.toggle("full", on);
          if (detail) { detail.remove(); detail = null; }
          if (on && kind !== "q") { detail = detailOf(kind, x, g); bodyEl.appendChild(detail); }
        };
        row.addEventListener("click", kind === "q" ? () => open(g, x.t) : toggle); press(row);                    // 질문은 그 장면으로, 단원 정리는 그 자리에서 펼친다
        card.appendChild(row);
      });
      cards.push(card);
    });
    body.replaceChildren(grid);
    // 열 수는 폭으로 정하고(열마다 420px 이상, 최대 3), 카드는 순서대로 가장 짧은 열에 놓는다: 처음 3개는 한 줄로 나란히, 그 다음부터 아래로 쌓인다. 폭이 바뀌어 열 수가 달라지면 다시 놓는다
    let cols = 0;
    const place = () => {
      const n = Math.max(1, Math.min(3, Math.floor((grid.clientWidth + 12) / 432)));
      if (n === cols) return;
      cols = n; grid.replaceChildren(...Array.from({ length: n }, () => el("div", "ml-col")));
      const lanes = [...grid.children];
      cards.forEach((c) => { let best = lanes[0]; lanes.forEach((l) => { if (l.offsetHeight < best.offsetHeight) best = l; }); best.appendChild(c); });
    };
    place();
    if (window.ResizeObserver) new ResizeObserver(place).observe(grid);
  }

  const apply = ({ role }) => {
    if (!alive()) return;
    if (role === "student") { window.SnowmateMenu && window.SnowmateMenu.add(ID, LABEL, open, 1); if (location.hash === `#${HASH}` && !host) open(); }
    else { if (window.SnowmateMenu) window.SnowmateMenu.remove(ID); close(); }
  };
  let timer = 0;
  const keep = () => { clearTimeout(timer); timer = setTimeout(() => SnowmateRole.get().then((v) => { if (v.role === "student" && !document.getElementById(ID)) apply(v); }), 400); };
  SnowmateRole.get().then(apply);
  SnowmateRole.onChange(apply);
  new MutationObserver(keep).observe(document.body, { childList: true, subtree: true });
})();
