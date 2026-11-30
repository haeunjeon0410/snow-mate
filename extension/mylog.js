// 강좌 화면(course/view.php)의 학생용 「내 학습 기록」(R13 질문·북마크 모아보기): 영상을 보다 북마크한 곳과 저장한 답을 강좌의 영상별로 모아 보고, 시험 전에 한 번에 복습한다.
// 기록은 이 브라우저(chrome.storage.local)에만 있다. 항목을 누르면 그 영상을 열고 그 장면으로 이동한다(content.js가 영상이 시작되면 옮겨 준다).
// 왼쪽 메뉴에 항목을 더하는 방법은 교수자의 「학생 질문 리포트」와 같다(snowboard.js의 SnowmateMenu).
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
    host.style.cssText = "display:block;padding:0 8px;min-height:100vh";          // min-height: 교수자 리포트(snowboard.js openDashboard)와 같은 이유 (배너가 접힐 때 스크롤이 튕기지 않게)
    const shadow = host.attachShadow({ mode: "open" });
    const link = el("link"); link.rel = "stylesheet"; link.href = chrome.runtime.getURL("dashboard.css");
    const style = el("style");
    style.textContent = `
      .seg { display: inline-flex; padding: 3px; border-radius: 10px; background: var(--surface-2, #eef1f5); }
      .seg button { height: 28px; padding: 0 14px; border: 0; border-radius: 8px; background: transparent; color: var(--text-2); font-size: 13px; font-weight: 600; cursor: pointer; transition: background-color .12s, color .12s; }
      .seg button b { margin-left: 5px; font-weight: 600; color: var(--text-3); }
      .seg button.on { background: var(--surface, #fff); color: var(--primary); box-shadow: 0 1px 3px rgba(20, 35, 60, .14); }
      .seg button.on b { color: var(--primary); }
      .ml-grid { display: flex; flex-direction: column; gap: 12px; }          /* 강의마다 본문 폭 전체를 쓰는 카드 하나, 강의 순서대로 아래로 쌓는다. SNOWBOARD의 「주차별 학습 활동」처럼 (세 단은 순서가 지그재그였고 넓은 본문에서 흩어져 보였다, 하은 님 11/27) */
      .ml-row { position: relative; display: flex; align-items: flex-start; gap: 14px; padding: 12px 6px; border-top: 1px solid var(--border); font-size: 14px; line-height: 1.5; cursor: pointer; }
      .ml-row:first-of-type { border-top: 0; }
      .ml-row:hover { background: var(--surface-2); }
      .ml-row:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }
      .ml-title { display: inline-flex; align-items: center; gap: 8px; padding: 0; border: 0; background: transparent; color: var(--text); font-size: 15px; font-weight: 700; line-height: 1.4; cursor: pointer; text-align: left; }
      .ml-title svg { flex: none; color: var(--text-3); }
      .ml-title:hover span { text-decoration: underline; }
      .ml-title:hover svg { color: var(--primary); }
      .ml-title.plain { cursor: default; }
      .ml-title.plain:hover span { text-decoration: none; }
      .card-head { display: flex; align-items: center; gap: 10px; }
      .ml-none { padding: 14px 4px 6px; color: var(--text-3); font-size: 13px; }
      .ml-time-text, .ml-count { flex: none; width: 56px; text-align: right; color: var(--text-3); font-size: 12.5px; font-variant-numeric: tabular-nums; white-space: nowrap; }     /* 시각과 개수는 알약 없이 글자로, 같은 폭의 오른쪽 열에 맞춘다 */
      .ml-time-text { display: inline-flex; align-items: center; justify-content: center; width: 56px; height: 22px; margin-top: 1px; border-radius: 999px; background: var(--surface-2); color: var(--text-2); font-weight: 600; }          /* 시각만 회색 알약 */
      .ml-count { margin-right: 6px; }                                                                         /* 행의 안쪽 여백과 같게: 개수와 시각의 오른쪽 끝이 한 줄 */
      .ml-icon { flex: none; display: inline-flex; margin-top: 3px; color: var(--text-3); }
      .ml-body { flex: 0 1 820px; min-width: 0; }          /* 글은 읽기 좋은 길이까지만, 시각·받기는 오른쪽 끝에 (SNOWBOARD 목록의 제목 왼쪽·상태 오른쪽과 같게) */
      .ml-side { margin-left: auto; }
      .ml-q { font-weight: 600; }
      .ml-a { margin-top: 1px; font-size: 13px; color: var(--text-2); display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
      .ml-acts { flex: none; display: flex; align-items: center; gap: 4px; margin-left: auto; padding-left: 10px; align-self: flex-start; margin-top: -4px; }
      .ml-acts .ml-pdf, .ml-acts .ml-del, .ml-acts .ml-more { width: 30px; height: 30px; margin: 0; border-radius: 8px; opacity: .75; }
      .ml-row:hover .ml-acts .ml-pdf, .ml-row:hover .ml-acts .ml-del, .ml-row:hover .ml-acts .ml-more, .ml-acts button:focus-visible { opacity: 1; }
      .ml-acts .ml-gap { width: 30px; height: 30px; }
      .ml-side + .ml-acts { margin-left: 14px; padding-left: 0; }
      .ml-acts .ml-del.armed { width: auto; gap: 4px; padding: 0 10px 0 8px; background: rgba(214, 56, 56, .1); color: #c23434; font-size: 12.5px; font-weight: 600; opacity: 1; }
      .ml-pdf { flex: none; align-self: flex-start; display: inline-flex; align-items: center; justify-content: center; width: 26px; height: 26px; margin: -3px -4px 0 auto; padding: 0; border: 0; border-radius: 6px; background: transparent; color: var(--text-3); cursor: pointer; }
      .ml-pdf:hover { background: var(--surface-2); color: var(--text); }
      .ml-note { align-self: flex-start; margin-top: 3px; font-size: 11.5px; color: var(--danger, #c8473a); white-space: nowrap; }
      .ml-del { flex: none; display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px; padding: 0; border: 0; border-radius: 6px; background: transparent; color: var(--text-3); cursor: pointer; opacity: 0; transition: opacity .12s, background-color .12s; }
      .ml-row:hover .ml-del, .ml-del:focus-visible { opacity: 1; }
      .ml-del:hover { background: var(--surface-2); color: var(--text); }
      .ml-row.open { background: var(--surface-2); }
      .ml-row.q { gap: 10px; padding: 11px 6px; }
      .ml-side { flex: none; display: flex; flex-direction: column; align-items: center; gap: 2px; }
      .ml-row.q .ml-q { font-size: 14px; line-height: 1.5; }
      .ml-row.q .ml-a { margin-top: 2px; font-size: 13px; line-height: 1.6; color: var(--text-2); -webkit-line-clamp: 1; }          /* 답은 한 줄, SNOWBOARD 본문 크기와 진하기 */
      .ml-row.q .ml-icon { margin-top: 3px; }
      .ml-more { display: inline-flex; align-items: center; justify-content: center; width: 22px; height: 16px; margin-top: 2px; padding: 0; border: 0; border-radius: 6px; background: transparent; color: var(--text-3); cursor: pointer; }
      .ml-more:hover { background: var(--surface); color: var(--primary); }
      .ml-row.open .ml-more svg { transform: rotate(180deg); }
      .ml-wk { flex: none; font-weight: 700; }
      .ml-sub { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-2); font-size: 13px; font-weight: 500; }
      .ml-title { min-width: 0; max-width: 100%; }
      .ml-row .ml-a.full { display: block; -webkit-line-clamp: unset; white-space: pre-wrap; overflow: visible; }
      .ml-detail { margin-top: 8px; padding-top: 8px; border-top: 1px solid var(--border); font-size: 13px; line-height: 1.6; color: var(--text); cursor: auto; }
      .ml-detail h3 { margin: 12px 0 4px; font-size: 13px; font-weight: 700; color: var(--text); }
      .ml-detail ul { margin: 0; padding: 0 0 0 16px; color: var(--text-2); }
      .ml-detail ul li { margin: 2px 0; }
      .ml-cc { margin-top: 8px; padding: 2px 14px 4px; border: 1px solid var(--border); border-radius: 12px; background: var(--surface); }          /* 단원 정리 창의 챕터 카드와 같은 꼴 */
      .ml-cc:first-child { margin-top: 0; }
      .ml-cc-h { display: flex; align-items: center; gap: 8px; padding: 8px 0 6px; }
      .ml-cc-n { flex: none; width: 20px; height: 20px; border-radius: 50%; background: var(--primary); color: #fff; font-size: 11.5px; font-weight: 700; display: grid; place-items: center; }
      .ml-cc-t { flex: 1; min-width: 0; font-size: 13.5px; font-weight: 700; color: var(--text); }
      .ml-cc-time { flex: none; font-size: 12px; font-weight: 600; color: var(--primary); font-variant-numeric: tabular-nums; }
      .ml-cc-row { padding: 7px 0 8px; border-top: 1px solid var(--border); }
      .ml-cc-k { display: flex; align-items: center; gap: 5px; font-size: 13px; font-weight: 700; color: var(--primary); }
      .ml-cc-k svg { color: #e0a100; fill: #e0a100; }
      .ml-cc-v { margin-top: 2px; font-size: 13px; line-height: 1.55; color: var(--text-2); }
      .ml-cc-v strong { color: var(--text); font-weight: 700; background: linear-gradient(transparent 64%, #fff0b8 64%, #fff0b8 94%, transparent 94%); padding: 0 1px; }
      .ml-empty { display: flex; flex-direction: column; align-items: center; gap: 8px; padding: 18px 8px; text-align: center; color: var(--text-3); }
      .ml-retry { height: 28px; padding: 0 12px; border: 1px solid var(--border); border-radius: 8px; background: var(--surface); color: var(--text-2); font: inherit; font-size: 12.5px; cursor: pointer; }
      .ml-empty img { width: 60px; height: auto; }
      .spl-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 14px; }
      .spl-card { position: relative; display: flex; flex-direction: column; border: 1px solid var(--border); border-radius: 12px; background: var(--surface); overflow: hidden; transition: border-color .15s, box-shadow .15s; }
      .spl-card:hover { border-color: var(--border-2); box-shadow: 0 4px 14px rgba(20, 35, 60, .08); }
      .spl-thumb { display: block; width: 100%; aspect-ratio: 4 / 3; padding: 0; border: 0; border-bottom: 1px solid var(--border); background: var(--surface-2); cursor: zoom-in; }
      .spl-thumb img { display: block; width: 100%; height: 100%; object-fit: contain; }
      .spl-thumb:focus-visible, .spl-act:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }
      .spl-info { display: flex; align-items: flex-end; gap: 8px; padding: 9px 8px 10px 12px; }
      .spl-text { flex: 1; min-width: 0; }
      .spl-week { font-size: 11.5px; font-weight: 600; color: var(--text-3); }
      .spl-title { margin-top: 1px; font-size: 14px; font-weight: 700; line-height: 1.4; color: var(--text); display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
      .spl-acts { flex: none; display: flex; gap: 2px; margin-bottom: -2px; }
      .spl-act { display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; padding: 0; border: 0; border-radius: 8px; background: transparent; color: var(--text-3); cursor: pointer; transition: background-color .12s, color .12s; }
      .spl-act:hover { background: var(--surface-2); color: var(--text); }
      .spl-act.on { color: var(--primary); }
      .spl-act.on:hover { color: var(--primary); }
      .spl-act.on svg { fill: currentColor; }`;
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

  let tab = null, sel = "all", seeding = null;                              // tab: "q" 질문 / "s" 단원 정리, sel: 강의(영상 번호) 또는 "all"
  const KINDS = [["q", "질문", "message"], ["s", "단원 정리", "list"], ["p", "보충 자료", "file"]];           // 「단원 정리」: 다른 화면과 같은 이름 (피드백 7차 점검). p: 북마크한 보충 자료 (ADR-0047)
  const courseId = () => { const id = new URLSearchParams(location.search).get("id"); return /^\d+$/.test(id || "") ? id : null; };
  const inTab = (m, k) => (k === "q" ? m.kind === "q" : m.kind === "b" && m.src === k);
  // 북마크한 단원 정리의 전체 내용 (저장할 때 같이 넣어 둔 것). 내용이 없는 옛 북마크는 저장해 둔 요약이 있을 때만 채운다 (새로 만들지 않는다).
  const api = (path) => new Promise((resolve) => { try { chrome.runtime.sendMessage({ type: "api", path, method: "GET" }, (r) => resolve(chrome.runtime.lastError || !r || !r.ok ? null : r.data)); } catch (e) { resolve(null); } });
  // 내용 없이 저장된 옛 북마크는 서버에 이미 만들어 둔 단원 정리에서 읽어 채운다 (새로 만들지 않아 크레딧이 들지 않는다)
  async function loadDetail(g, kind, x) {
    const D = window.SnowmateDetail;
    const [s, c] = await Promise.all([api(`/lecture/${g.vid}/summary?cached=1`), api(`/lecture/${g.vid}/chapters?cached=1`)]);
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
  // 단원 정리 창과 같은 챕터 카드 (11/28 하은 님: 학습 기록도 고쳐야지): 번호 · 챕터 이름 · 시각, 개념 이름(파랑 굵게, 강조면 금색 별)과 정의 한 줄 + 강조한 줄 하나. 예시는 뺀다 (tools.js coreOf와 같은 규칙)
  const mmss = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
  const rich = (text) => { const out = el("span"); String(text).split(/\*\*(.+?)\*\*/).forEach((t, i) => { const c = t.replace(/\*\*/g, ""); if (!c) return; if (i % 2) out.appendChild(el("strong", null, c)); else out.append(c); }); return out; };
  function coreRows(items) {
    const groups = [];
    items.forEach((raw) => {
      const star = /^★/.test(raw), body = String(raw).replace(/^★\s*/, "");
      if (/^##\s*/.test(body)) { groups.push({ head: body.replace(/^##\s*/, ""), star, lines: [] }); return; }
      if (!groups.length) groups.push({ head: "", star: false, lines: [] });
      groups[groups.length - 1].lines.push({ text: body.replace(/^예\)\s*/, ""), ex: /^예\)/.test(body), star });
    });
    return groups.map((g) => {
      const plainLines = g.lines.filter((x) => !x.ex);
      const first = plainLines.find((x) => x.text.includes("**")) || plainLines[0] || g.lines[0] || null;
      const extra = plainLines.find((x) => x.star && x !== first) || null;
      return { head: g.head, star: g.star || g.lines.some((x) => x.star), keep: [first, extra].filter(Boolean) };
    }).filter((g) => g.head || g.keep.length);
  }
  function fill(box, kind, d) {
    box.replaceChildren();
    // 한 줄 요약(gist)은 펼치지 않는다: 바로 위 줄 제목이 그 한 줄 요약이라 두 번 보였다 (피드백 5차)
    let no = 0;
    (d.sections || []).forEach((sec) => {
      const rows = coreRows(sec.items || []);
      if (!rows.length) return;
      no += 1;
      const card = el("section", "ml-cc"), h = el("div", "ml-cc-h");
      h.append(el("span", "ml-cc-n", String(no)), el("span", "ml-cc-t", sec.h || "정리"));
      if (Number.isFinite(sec.t)) h.appendChild(el("span", "ml-cc-time", mmss(sec.t)));
      card.appendChild(h);
      rows.forEach((r) => {
        const row = el("div", "ml-cc-row");
        if (r.head || r.star) { const k = el("div", "ml-cc-k"); if (r.head) k.append(r.head.replace(/\*\*/g, "")); if (r.star) k.appendChild(SMI("star", 12)); row.appendChild(k); }
        r.keep.forEach((x) => { const v = el("div", "ml-cc-v"); v.appendChild(rich(x.text)); row.appendChild(v); });
        card.appendChild(row);
      });
      box.appendChild(card);
    });
    if ((d.terms || []).length) {                                              // 용어는 글머리 목록 (11/28 하은 님: 카드보다 전 모양이 낫다). 잠깐 {ko,en,def}로 저장한 북마크도 한 줄로
      box.appendChild(el("h3", null, "용어")); const ul = el("ul");
      d.terms.forEach((t) => ul.appendChild(el("li", null, typeof t === "object" && t ? `${t.ko || ""}${t.en ? ` (${t.en})` : ""} ${t.def || ""}`.trim() : String(t))));
      box.appendChild(ul);
    }
  }
  // 보충 자료: 북마크한 것의 첫 쪽 그림 카드를 주차 순으로 (교수님 자료처럼 보이는 PDF라 그림이 곧 이름표다). PDF 받기·빼기는 카드 아래 줄 오른쪽 끝 아이콘.
  // 그림을 누르면 크게 보기(slideviewer.js, 머리에 북마크·PDF 받기). 북마크가 바뀌면(여기서든 크게 보기에서든) 다시 그린다
  const thumbs = new Map();                                                // 보충 자료 번호 → 첫 쪽 그림 (data 주소). 다시 그릴 때 또 받지 않는다
  const supFail = () => {
    const empty = el("p", "ml-empty"), em = el("img"); em.src = chrome.runtime.getURL("img/mascot-sad.png"); em.alt = "";
    const again = el("button", "ml-retry", "다시 시도"); again.type = "button"; again.addEventListener("click", () => { if (redrawLog) redrawLog(true); });
    empty.append(em, "보충 자료를 불러오지 못했어요", again); return empty;
  };
  function supCards(list) {
    if (!list.length) {
      const empty = el("p", "ml-empty"), em = el("img"); em.src = chrome.runtime.getURL("img/mascot-look.png"); em.alt = "";
      empty.append(em, "북마크한 보충 자료가 없어요"); return empty;
    }
    const wrap = el("div", "spl");
    const act = (icon, label, fn) => { const b = el("button", "spl-act"); b.type = "button"; b.title = label; b.setAttribute("aria-label", label); b.appendChild(SMI(icon, 15)); b.addEventListener("click", fn); return b; };
    const grid = el("div", "spl-grid");
    const byWeek = (a, b) => (a.week ?? 99) - (b.week ?? 99) || a.id - b.id;
    [...list].sort(byWeek).forEach((x) => {
      const sid = `sup-${x.video_id}-${x.id}`, card = el("div", "spl-card"), thumb = el("button", "spl-thumb"), acts = el("div", "spl-acts"), info = el("div", "spl-info");
      thumb.type = "button"; thumb.title = "크게 보기"; thumb.setAttribute("aria-label", `${x.title} 크게 보기`);
      thumb.addEventListener("click", () => { if (window.SnowmateSlideViewer) window.SnowmateSlideViewer.open(sid, 1); else chrome.runtime.sendMessage({ type: "open-pdf", id: x.id }); });
      const img = el("img"); img.alt = "";
      const put = (u) => { if (u) { img.src = u; thumb.appendChild(img); } };
      if (thumbs.has(x.id)) put(thumbs.get(x.id));
      else chrome.runtime.sendMessage({ type: "slide", videoId: sid, page: 1 }, (r) => { const u = !chrome.runtime.lastError && r && r.ok ? r.url : null; if (u) thumbs.set(x.id, u); put(u); });
      const pdf = act("download", "PDF 받기", () => chrome.runtime.sendMessage({ type: "open-pdf", id: x.id }, (r) => {          // 서버가 꺼졌거나 그사이 내린 자료: 눌러도 아무 일도 없던 것
        if (chrome.runtime.lastError || !r || !r.ok) { const n = el("span", "ml-note", "PDF를 받지 못했어요"); n.style.cssText = "align-self:center;margin:0 2px 0 0"; pdf.before(n); setTimeout(() => n.remove(), 3000); }
      }));
      acts.append(pdf,
                  act("x", "내 기록에서 빼기", () => { chrome.runtime.sendMessage({ type: "supplement-mark", id: x.id, on: false }).catch(() => {}); }));          // 북마크해서 모인 곳이라 북마크 아이콘 대신 빼기 (피드백 7차)
      const text = el("div", "spl-text");                                    // 아래 줄: 왼쪽에 주차·제목, 오른쪽 끝에 북마크·PDF 받기 (늘 보인다)
      text.append(el("div", "spl-week", x.week != null ? `${x.week}주차` : "보충 자료"), el("div", "spl-title", x.title));
      info.append(text, acts);
      card.append(thumb, info);
      grid.appendChild(card);
    });
    wrap.appendChild(grid);
    return wrap;
  }
  let redrawLog = null;
  chrome.storage.onChanged.addListener((ch) => { if ((ch.snowmateMarks || ch.snowmateSupMarks || ch.snowmateDemo) && host && host.isConnected && redrawLog) redrawLog(!!ch.snowmateDemo); });          // 시연 모드를 바꿔도, 영상 탭에서 질문을 저장해도 다시 그린다
  let drawSeq = 0;                                                                  // 그리기는 기다림이 섞여 겹친다: 늦게 끝난 옛 그리기가 지운 항목·바꾼 탭을 되돌리지 않게 마지막 것만 그린다
  let got = null;                                                                   // 최근에 받은 서버 응답 (시연 모드, 이 강좌의 보충 자료): 탭을 바꾸거나 지울 때마다 다시 묻지 않는다 (탭 전환이 서버 왕복만큼 늦던 것)
  async function render(body, seg, pick, fresh = false) {
    const draw = ++drawSeq;
    const cid = courseId();
    const reuse = !fresh && got && got.cid === cid && Date.now() - got.at < 10000;
    const demoOn = reuse ? got.demoOn : ((await api("/demo")) || { on: true }).on !== false;                    // 시연 모드를 끄면 예시 항목(demo-)을 빼고 채우지도 않는다. 서버에 못 닿으면 그대로 보인다
    if (demoOn && !seeding && window.SnowmateDemoMarks) {                                            // 예시 채우기는 한 번만, 처음 열 때 잠깐(1.5초)만 기다린다: 서버가 느려도 내 기록은 바로 보이고, 채워지면 화면을 다시 그린다
      seeding = window.SnowmateDemoMarks.ensure().then(() => { if (host && host.isConnected) render(body, seg, pick); }).catch(() => {});
      await Promise.race([seeding, new Promise((r) => setTimeout(r, 1500))]);
    }
    if (draw !== drawSeq) return;
    const store = await chrome.storage.local.get(["snowmateMarks", "snowmateSupMarks"]);
    const all = store.snowmateMarks || {}, supMarks = new Set(store.snowmateSupMarks || []);
    const supRes = reuse ? got.supRes : cid ? await api(`/supplements/course?course=${cid}`) : null;
    if (draw !== drawSeq) return;
    if (!reuse) got = { cid, demoOn, supRes, at: Date.now() };
    const sups = ((supRes && supRes.items) || []).filter((x) => Number.isInteger(x.id));
    const vids = courseVideos();
    const homeVid = cid ? `course-${cid}` : null;                                       // 강좌 홈 질문창에서 북마크한 답: 영상이 없어 맨 위에 「강좌 홈」 묶음으로 (SNOWBOARD의 강좌 개요가 1주차 위에 있는 것처럼)
    const homeItems = homeVid ? ((all[homeVid] || {}).items || []).filter((x) => x.kind === "q").sort((a, b) => a.at - b.at) : [];
    const groups = (homeItems.length ? [{ vid: homeVid, title: "강좌 홈", home: true, items: homeItems }] : []).concat(Object.entries(vids).map(([vid, v]) => ({ vid, ...v, items: ((all[vid] || {}).items || []).filter((x) => (x.kind === "q" || x.src === "s") && (demoOn || !String(x.id).startsWith("demo-"))).sort((a, b) => a.t - b.t) })).filter((g) => g.items.length));          // 옛 퀴즈 북마크(src "z")는 보이지 않는다
    if (sel !== "all" && !groups.some((g) => g.vid === sel)) sel = "all";
    pick.replaceChildren(...[{ vid: "all", title: "전체 강의" }, ...groups].map((g) => { const o = el("option", null, g.title); o.value = g.vid; o.selected = g.vid === sel; return o; }));
    pick.onchange = () => { sel = pick.value; render(body, seg, pick); };
    const one = tab === "q" || !tab ? sel : "all";                                  // 강의 고르기는 질문 탭에만 (요약·보충 자료는 몇 개 안 되어 전체로 본다, 피드백 4차)
    pick.hidden = !!tab && tab !== "q";
    const scoped = one === "all" ? groups : groups.filter((g) => g.vid === one);
    const supScoped = (one === "all" ? sups : sups.filter((x) => x.video_id === one)).filter((x) => supMarks.has(x.id));          // 내 학습 기록에는 북마크한 보충 자료만 (피드백 7차: 다른 탭처럼 내가 모은 것)
    const count = (k) => (k === "p" ? supScoped.length : scoped.reduce((n, g) => n + g.items.filter((m) => inTab(m, k)).length, 0));
    if (!tab) { tab = (KINDS.find(([k]) => count(k)) || KINDS[0])[0]; if (tab !== "q") return render(body, seg, pick); }
    seg.replaceChildren(...KINDS.map(([k, label]) => {
      const b = el("button", k === tab ? "on" : "", label); b.type = "button"; b.setAttribute("role", "tab"); b.setAttribute("aria-selected", String(k === tab));
      b.appendChild(el("b", null, String(count(k))));
      b.addEventListener("click", () => { tab = k; render(body, seg, pick); });
      return b;
    }));
    const kind = tab, mine = scoped.map((g) => ({ ...g, items: g.items.filter((m) => inTab(m, kind)) })).filter((g) => g.items.length);
    redrawLog = (again) => render(body, seg, pick, again);
    if (kind === "p") { body.replaceChildren(cid && !supRes && supMarks.size ? supFail() : supCards(supScoped)); return; }          // 서버에 닿지 않으면 「없다」가 아니라 「불러오지 못했다」
    const open = async (g, t) => {
      const url = new URL(`/mod/xncommons/viewer.php?id=${encodeURIComponent(g.cmid)}`, location.href).href;
      const w = window.open(url, "_blank");                                  // 누른 바로 그 순간에 연다(팝업 차단을 피한다). 이동할 장면은 새 탭이 영상을 시작하기 전에 맡겨 둔다
      if (t != null) await chrome.storage.local.set({ snowmatePendingSeek: { videoId: g.vid, t, at: Date.now() } });          // 강의 이름으로 열 때는 맡기지 않는다: 0초로 맡기면 시작 말풍선이 안 뜨고 이어 보기 자리도 덮였다
      if (!w) location.href = url;                 // 강좌 화면에서처럼 새 창으로 연다: SNOWBOARD 영상 화면의 X 단추는 창을 닫는(self.close) 방식이라 같은 탭에서 열면 눌러도 안 닫힌다. 학습 기록은 원래 탭에 그대로 남는다
    };
    const delBtn = (g, m) => {
      const del = el("button", "ml-del"); del.type = "button"; del.title = "삭제"; del.setAttribute("aria-label", "삭제"); del.appendChild(SMI("trash", 13));
      let armed = 0;
      del.addEventListener("click", async (e) => {
        e.stopPropagation();
        if (!del.classList.contains("armed")) {                               // 한 번 누르면 빨갛게 「삭제」로 바뀐다. 3초 안에 한 번 더 눌러야 지운다 (11/28 하은 님: 잘못 누르기 쉬웠다)
          del.classList.add("armed"); del.appendChild(el("span", null, "삭제")); del.title = "한 번 더 누르면 삭제";
          armed = setTimeout(() => { del.classList.remove("armed"); const t = del.querySelector("span"); if (t) t.remove(); del.title = "삭제"; }, 3000);
          return;
        }
        clearTimeout(armed);
        const cur = (await chrome.storage.local.get("snowmateMarks")).snowmateMarks || {};
        if (cur[g.vid] && cur[g.vid].items) cur[g.vid].items = cur[g.vid].items.filter((x) => x.id !== m.id);
        await chrome.storage.local.set({ snowmateMarks: cur });
        render(body, seg, pick);
      });
      return del;
    };
    const press = (node) => node.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === node) { e.preventDefault(); node.click(); } });
    const grid = el("div", "ml-grid"), cards = [];
    const shown = mine.length ? mine : (one === "all" ? [] : scoped.map((g) => ({ ...g, items: [] })));          // 강의 고르기는 질문 탭에만 있다 (다른 탭에서 sel을 보면 빈 강의 카드가 늘어섰다)
    if (!shown.length) {
      const empty = el("p", "ml-empty"), em = el("img"); em.src = chrome.runtime.getURL("img/mascot-look.png"); em.alt = "";
      empty.append(em, "저장한 것이 아직 없어요"); body.replaceChildren(empty); return;
    }
    shown.forEach((g) => {
      const card = el("section", "card");
      const head = el("div", "card-head");
      const title = el(g.home ? "div" : "button", g.home ? "ml-title plain" : "ml-title"); if (!g.home) title.type = "button"; title.title = g.title;
      const wk = /^(\d+주차(?:\s*\(\d+\))?)\s*(.*)$/.exec(String(g.title || ""));                           // 「10주차(1)(출석 X, 복습용): 18장 2절…」 → 「10주차(1)」 + 「18장 2절…」 (피드백 3차: 줄글처럼 보이지 않게)
      const rest = wk ? wk[2].replace(/^\([^)]*\)\s*/, "").replace(/^[:：]\s*/, "") : "";
      if (g.home) title.append(el("span", "ml-wk", g.title));                                               // 강좌 홈은 열 영상이 없다: 이름만 (링크·재생 아이콘 없음)
      else if (wk) title.append(el("span", "ml-wk", wk[1]), ...(rest ? [el("span", "ml-sub", rest)] : []), SMI("play", 11));
      else title.append(el("span", null, g.title), SMI("play", 11));
      if (!g.home) title.addEventListener("click", () => open(g, null));   // 강의 이름이 영상으로 가는 링크
      head.append(title, el("span", "grow"), el("span", "ml-count", `${g.items.length}개`));
      card.appendChild(head);
      if (!g.items.length) card.appendChild(el("p", "ml-none", kind === "q" ? "저장한 질문이 없어요" : "북마크한 단원 정리가 없어요"));
      g.items.forEach((x) => {
        const row = el("div", kind === "q" ? "ml-row q" : "ml-row"); row.tabIndex = 0; row.setAttribute("role", "button"); row.setAttribute("aria-expanded", "false");
        const icon = el("span", "ml-icon"); icon.appendChild(SMI(kind === "q" ? "message" : "list", kind === "q" ? 13 : 15));
        const bodyEl = el("div", "ml-body");
        bodyEl.appendChild(el("div", "ml-q", x.text || (kind === "s" ? "단원 정리" : "")));
        const ans = x.answer ? el("div", "ml-a", x.answer) : null;
        if (ans) bodyEl.appendChild(ans);
        let detail = null;
        row.append(icon, bodyEl);
        const acts = el("div", "ml-acts");
        if (kind === "q") {                                                                                      // 시각 알약은 혼자 한 칸, 답 펼치기는 지우기 옆 아이콘 묶음으로 (11/28 하은 님: 붙어 있어 헷갈렸다)
          const side = el("div", "ml-side");
          if (!g.home) side.appendChild(el("span", "ml-time-text", fmt(x.t)));                                   // 강좌 홈의 답에는 영상 시각이 없다 (빈 칸이 아이콘 묶음을 오른쪽 끝에 둔다)
          row.appendChild(side);
          if (ans && String(x.answer).length > 70) {                                                             // 답은 두 줄까지만
            const more = el("button", "ml-more"); more.type = "button"; more.title = "답 펼치기"; more.setAttribute("aria-label", "답 펼치기"); more.appendChild(SMI("down", 14));
            more.addEventListener("click", (e) => { e.stopPropagation(); const on = row.classList.toggle("open"); ans.classList.toggle("full", on); more.title = on ? "접기" : "답 펼치기"; more.setAttribute("aria-label", more.title); });
            acts.appendChild(more);
          } else acts.appendChild(el("span", "ml-gap"));                                                        // 펼칠 것이 없어도 자리는 둔다 (시각 알약이 줄마다 같은 자리에)
        }
        if (kind !== "q") {                                                                                      // 단원 정리는 PDF로 받는다 (피드백 7차, 보충 자료와 같게)
          const pdf = el("button", "ml-pdf"); pdf.type = "button"; pdf.title = "PDF 받기"; pdf.setAttribute("aria-label", "PDF 받기"); pdf.appendChild(SMI("download", 14));
          pdf.addEventListener("click", (e) => {
            e.stopPropagation();
            chrome.runtime.sendMessage({ type: "open-summary-pdf", videoId: g.vid }, (r) => {
              if (chrome.runtime.lastError || !r || !r.ok) { const n = el("span", "ml-note", "PDF를 만들지 못했어요"); pdf.before(n); setTimeout(() => n.remove(), 3000); }
            });
          });
          acts.appendChild(pdf);
        }
        acts.appendChild(delBtn(g, x));
        row.appendChild(acts);                                                                                   // 받기·지우기는 행 안 오른쪽의 한 묶음 (11/28: 끝에 붙어 있고 잘못 누르기 쉬웠다)
        const toggle = () => {
          const on = row.classList.toggle("open"); row.setAttribute("aria-expanded", String(on));
          if (ans) ans.classList.toggle("full", on);
          if (detail) { detail.remove(); detail = null; }
          if (on && kind !== "q") { detail = detailOf(kind, x, g); bodyEl.appendChild(detail); }
        };
        row.addEventListener("click", kind === "q" && !g.home ? () => open(g, x.t) : toggle); press(row);          // 질문은 그 장면으로, 단원 정리와 강좌 홈의 답은 그 자리에서 펼친다
        card.appendChild(row);
      });
      cards.push(card);
    });
    body.replaceChildren(grid);
    grid.append(...cards);                                                       // 강의 순서 그대로 한 줄씩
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
