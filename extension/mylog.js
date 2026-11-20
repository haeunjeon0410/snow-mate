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
    const shadow = host.attachShadow({ mode: "open" });
    const link = el("link"); link.rel = "stylesheet"; link.href = chrome.runtime.getURL("dashboard.css");
    const style = el("style");
    style.textContent = `
      .ml-row { display: flex; align-items: flex-start; gap: 10px; width: 100%; padding: 10px 4px; border: 0; border-top: 1px solid var(--border); background: transparent; text-align: left; cursor: pointer; font-size: 15px; line-height: 1.55; }
      .ml-row:first-of-type { border-top: 0; }
      .ml-row:hover { background: var(--surface-2); }
      .ml-icon { flex: none; display: inline-flex; margin-top: 3px; color: var(--text-3); }
      .ml-body { flex: 1; min-width: 0; }
      .ml-q { font-weight: 600; }
      .ml-a { margin-top: 2px; font-size: 14px; color: var(--text-2); white-space: pre-wrap; }
      .ml-time { flex: none; margin-top: 1px; }
      .ml-vt { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
      .ml-empty { padding: 36px 8px; text-align: center; color: var(--text-3); }
      .ml-tools { display: flex; align-items: center; gap: 10px; margin-left: auto; }`;
    const back = el("button", "snowmate-back"); back.type = "button"; back.append(SMI("arrow-left", 15), "강의 화면으로"); back.addEventListener("click", close);
    const root = el("div", "dash-root"), dash = el("div", "dash");
    root.appendChild(dash);
    const top = el("header", "top");
    const mascot = el("img"); mascot.src = chrome.runtime.getURL("img/mascot.png"); mascot.alt = ""; mascot.width = 44; mascot.height = 40;
    const copy = el("button", "btn", "전체 복사"); copy.type = "button"; copy.prepend(SMI("copy", 16));
    top.append(mascot, el("div", "h1", LABEL), el("span", "grow"), copy);
    const body = el("div", "body");
    dash.append(top, body);
    shadow.append(link, style, back, root);
    area.prepend(host);
    host.scrollIntoView({ block: "start" });
    render(body, copy);
  }

  async function render(body, copyBtn) {
    const all = (await chrome.storage.local.get("snowmateMarks")).snowmateMarks || {};
    const vids = courseVideos();
    const groups = Object.entries(vids).map(([vid, v]) => ({ vid, ...v, items: ((all[vid] || {}).items || []).slice().sort((a, b) => a.t - b.t) })).filter((g) => g.items.length);
    if (!groups.length) { body.replaceChildren(el("p", "ml-empty", "영상을 보면서 북마크하거나 저장한 답이 여기 모여요")); copyBtn.disabled = true; return; }
    const lines = [];
    body.replaceChildren(...groups.map((g) => {
      const card = el("section", "card");
      const head = el("div", "card-head"); head.appendChild(el("h2", "h2", g.title));
      head.appendChild(el("span", "chart-unit", `${g.items.length}개`));
      card.appendChild(head);
      lines.push(g.title);
      g.items.forEach((m) => {
        const row = el("button", "ml-row"); row.type = "button";
        const icon = el("span", "ml-icon"); icon.appendChild(SMI(m.kind === "q" ? "message" : "flag", 16));
        const bodyEl = el("div", "ml-body");
        bodyEl.appendChild(el("div", "ml-q", m.kind === "q" ? m.text : "북마크"));
        if (m.kind === "q" && m.answer) bodyEl.appendChild(el("div", "ml-a", m.answer));
        const chip = el("span", "chip ml-time", fmt(m.t)); chip.prepend(SMI("play", 11));
        row.append(icon, bodyEl, chip);
        row.addEventListener("click", async () => {
          await chrome.storage.local.set({ snowmatePendingSeek: { videoId: g.vid, t: m.t, at: Date.now() } });
          location.href = new URL(`/mod/xncommons/viewer.php?id=${encodeURIComponent(g.cmid)}`, location.href).href;
        });
        card.appendChild(row);
        lines.push(m.kind === "q" ? `  [${fmt(m.t)}] 질문: ${m.text}\n    답: ${m.answer || ""}` : `  [${fmt(m.t)}] 북마크`);
      });
      lines.push("");
      return card;
    }));
    copyBtn.onclick = () => navigator.clipboard.writeText(lines.join("\n").trim()).then(() => { copyBtn.textContent = "복사됨"; }).catch(() => { copyBtn.textContent = "복사 실패"; });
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
