// 교수자 대시보드 「학생 이해 피드백」 화면. 독립 페이지(dashboard.html)와 SNOWBOARD 강의 페이지 주입(snowboard.js)이 같이 쓴다.
// 서버가 준 글은 모두 textContent로만 넣는다. 숫자는 서버(코드)가 센 값을 그대로 보여 준다.
// 한 화면에 한 번씩만: 숫자 세 개, 질문이 몰린 구간 그래프(전체 너비), 아래에 많이 나온 주제(목록 + 늘 같은 크기의 상세 칸)와 이번 주 리포트 한 장. 무엇을 눌러도 배치는 바뀌지 않고, 보충자료 초안은 가운데 시트로 뜬다.
(() => {
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const pad = (n) => String(n).padStart(2, "0");
  const fmt = (sec) => { const s = Math.round(sec), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`; };
  const range = (a, b) => `${fmt(a)}~${fmt(b)}`;

  // 글꼴(@font-face)은 shadow DOM 안에서는 등록되지 않아서 문서 쪽에 한 번 넣는다.
  function ensureFont(base) {
    if (document.getElementById("snowmate-font")) return;
    const st = document.createElement("style");
    st.id = "snowmate-font";
    st.textContent = [[400, "Regular"], [600, "SemiBold"], [700, "Bold"]].map(([w, n]) =>
      `@font-face{font-family:"Pretendard";font-weight:${w};font-display:swap;src:url("${base}fonts/Pretendard-${n}.woff2") format("woff2")}`).join("");
    document.head.appendChild(st);
  }

  const copyText = (text, btn) => navigator.clipboard.writeText(text).then(() => { btn.textContent = "복사됨"; }).catch(() => { btn.textContent = "복사 실패"; });
  const button = (label, onclick, kind, icon) => { const b = el("button", "btn" + (kind ? " " + kind : ""), label); if (icon) b.prepend(SMI(icon, 16)); b.type = "button"; b.addEventListener("click", onclick); return b; };
  const list = (items) => { const ul = el("ul", "plain"); items.forEach((t) => ul.appendChild(el("li", null, t))); return ul; };
  const ERR_AUTH = "접근 코드가 맞지 않아요";
  const ERR_LOAD = "불러오지 못했어요";
  
  // ---------- 첫 화면 ----------
  // 기다리는 동안 마스코트가 통통 튀며 하는 일을 말해 준다 (같은 기다림도 덜 길게 느껴지게). 문장은 2초마다 바뀌고, 이 요소가 화면에서 사라지면 멈춘다.
  let ASSET = "/ext/";
  function loading(lines, size = "sm") {
    const box = el("div", `mload ${size}`);
    const img = el("img", "mbob");
    img.alt = ""; img.src = `${ASSET}img/mascot-prof.png`;
    const text = el("span", "mtext", lines[0]);
    box.append(img, text);
    let n = 0;
    const timer = setInterval(() => {
      if (!box.isConnected) { clearInterval(timer); return; }
      n += 1;
      text.classList.remove("show"); void text.offsetWidth;
      text.textContent = lines[n % lines.length];
      img.src = `${ASSET}img/${n % 2 ? "mascot-look" : "mascot-prof"}.png`;        // 번갈아 위를 올려다보며 생각하는 모습
      text.classList.add("show");
    }, 2000);
    return box;
  }

  function tiles(data, forwarded) {
    const row = el("div", "tiles");
    const rate = data.total ? Math.round((data.answered / data.total) * 100) : 0;
    const list = [["질문", String(data.total), "건"], ["강의에서 답한 비율", String(rate), "%"], ["Q&A에 남긴 질문", String(forwarded), "건"]];
    const h = data.helpful;                                                // 학생이 답에 누른 👍👎: 누른 사람이 있을 때만 네 번째 칸으로 (R12)
    if (h && h.total > 0) { list.push(["도움이 된 답변", String(Math.round((h.up / h.total) * 100)), "%"]); row.classList.add("four"); }
    list.forEach(([label, n, unit], i) => {
      const t = el("div", "tile" + (i === 0 ? " main" : ""));
      const num = el("div", "tile-num", n);
      num.appendChild(el("small", null, unit));
      t.append(el("div", "tile-label", label), num);
      row.appendChild(t);
    });
    return row;
  }

  // 질문이 몰린 구간: 막대는 30개 이하(서버가 영상 길이에 맞춰 구간 단위를 정한다), 상위 3개 막대에는 구간과 건수를 바로 적는다. 높이는 늘 같다.
  function chartCard(data, opts = {}) {
    const card = el("section", "card chart");
    const bin = data.bin_sec, U = opts.unit || "건";
    const right = el("div", "card-tools");
    if (opts.toggle) right.appendChild(opts.toggle);
    if (data.heatmap.length) right.appendChild(el("span", "chart-unit", bin >= 60 ? `${Math.round(bin / 60)}분 단위` : `${bin}초 단위`));
    card.appendChild(headRow(opts.title || "질문이 몰린 구간", right.children.length ? right : null));
    if (!data.heatmap.length) { card.appendChild(el("p", "empty", opts.empty || "질문이 아직 없어요")); return card; }
    const last = data.heatmap[data.heatmap.length - 1].start;
    const duration = Math.max(data.duration_sec || 0, last + bin);
    const n = Math.max(1, Math.ceil(duration / bin));
    const byStart = Object.fromEntries(data.heatmap.map((b) => [b.start, b.count])), info = Object.fromEntries(data.heatmap.map((b) => [b.start, b]));
    const max = Math.max(...data.heatmap.map((b) => b.count));
    const top = [...data.heatmap].sort((a, b) => b.count - a.count || a.start - b.start).slice(0, 3).map((b) => b.start);
    const tip = el("div", "tip");
    tip.hidden = true;
    const wrap = el("div", "chart-body");
    const ylab = el("div", "ylab");
    ylab.appendChild(el("span", null, `${max}${U}`));
    if (max >= 4) ylab.appendChild(el("span", null, `${Math.round(max / 2)}`));
    ylab.appendChild(el("span", null, "0"));
    const plot = el("div", "plot"), bars = el("div", "heat");
    const showTip = (s, b) => {                                          // 막대에 마우스를 올리면 그 구간의 질문이 보인다 (키보드 초점, 터치 모두)
      const d = info[s];
      if (!d) { tip.hidden = true; return; }
      const head = el("div", "tip-h");
      head.append(el("b", null, range(s, s + bin)), el("span", "chip", `${d.count}${U}`));
      tip.replaceChildren(head);
      (d.samples || []).forEach((q) => tip.appendChild(el("div", "tip-q", q)));
      if (d.count > (d.samples || []).length) tip.appendChild(el("div", "tip-more", `외 ${d.count - (d.samples || []).length}${U}`));
      tip.hidden = false;
      const cr = card.getBoundingClientRect(), br = b.getBoundingClientRect();
      const x = br.left + br.width / 2 - cr.left, w = tip.offsetWidth;
      tip.style.left = `${Math.max(8, Math.min(x - w / 2, cr.width - w - 8))}px`;
      const above = br.top - cr.top - tip.offsetHeight - 8;
      if (above >= 44) { tip.style.top = `${above}px`; return; }
      // 위에 자리가 없으면 막대 옆에 둔다 (아래로 내리면 카드 밖으로 나가 다음 카드를 가린다)
      const bx = br.left - cr.left, right = bx + br.width + 8, left = bx - w - 8;
      tip.style.left = `${right + w <= cr.width - 8 ? right : Math.max(8, left)}px`;
      tip.style.top = `${Math.max(44, Math.min(br.top - cr.top, cr.height - tip.offsetHeight - 8))}px`;
    };
    for (let i = 0; i < n; i++) {
      const s = i * bin, v = byStart[s] || 0;
      const b = el("div", "bar" + (top.includes(s) ? " hot" : v ? " on" : ""));
      b.style.height = v ? `${Math.max(4, (v / max) * 100)}%` : "3px";
      if (v) {
        b.tabIndex = 0; b.setAttribute("aria-label", `${range(s, s + bin)} ${v}${U}`);
        b.addEventListener("mouseenter", () => showTip(s, b)); b.addEventListener("mouseleave", () => { tip.hidden = true; });
        b.addEventListener("focus", () => showTip(s, b)); b.addEventListener("blur", () => { tip.hidden = true; });
        b.addEventListener("click", () => showTip(s, b));
      }
      bars.appendChild(b);
    }
    plot.appendChild(bars);
    let prev = null;                                                       // 상위 3개 막대 위에 구간과 건수를 적는다. 서로 가까우면 구간은 생략하고 건수만, 아주 가까우면 건수도 생략한다
    top.slice().sort((a, b) => a - b).forEach((s) => {
      const left = ((s / bin + 0.5) / n) * 100;
      if (prev !== null && left - prev < 5) return;
      const call = el("div", "callout" + (left < 9 ? " edge-l" : left > 91 ? " edge-r" : ""));
      call.style.left = `${left}%`; call.style.bottom = `calc(${(byStart[s] / max) * 100}% + 6px)`;
      if (prev === null || left - prev >= 17) call.appendChild(el("span", "cw", range(s, s + bin)));
      call.appendChild(el("b", null, `${byStart[s]}${U}`));
      bars.appendChild(call);          // 막대 칸 안에 두어야 bottom 비율이 막대 높이와 맞는다
      prev = left;
    });
    const axis = el("div", "axis");
    [0, 0.25, 0.5, 0.75, 1].forEach((f) => axis.appendChild(el("span", null, fmt(Math.round(duration * f)))));
    wrap.append(ylab, plot, el("span", "corner"), axis);
    card.append(wrap, tip);
    return card;
  }

  // 질문이 몰린 구간 ↔ 다시 본 구간 (R17): 같은 자리에서 바꿔 본다. 다시 본 구간은 학생이 되감거나 멈춘 횟수(익명 합계)이고, 이해 부족의 확정 지표가 아니라 점검 신호다.
  function watchData(data, wm) {
    const bin = data.bin_sec, by = new Map();
    (wm.items || []).forEach((i) => {
      const start = Math.floor(i.start / bin) * bin, b = by.get(start) || { start, count: 0, r: 0, p: 0 };
      b.r += i.rewind; b.p += i.pause; b.count += i.rewind + i.pause;
      by.set(start, b);
    });
    const heatmap = [...by.values()].filter((b) => b.count > 0).sort((a, b) => a.start - b.start)
      .map((b) => ({ start: b.start, count: b.count, samples: [`되감기 ${b.r}회 · 일시정지 ${b.p}회`] }));
    return { ...data, heatmap };
  }
  function chartBlock(data, wm) {
    const slot = el("div", "chart-slot");
    const has = !!(wm && wm.items && wm.items.some((i) => i.rewind + i.pause > 0));
    let mode = "q";
    const draw = () => {
      let toggle = null;
      if (has) {
        toggle = el("div", "mode-seg");
        [["q", "질문"], ["w", "다시 본 구간"]].forEach(([k, label]) => {
          const b = el("button", null, label); b.type = "button"; b.setAttribute("aria-pressed", String(mode === k));
          b.addEventListener("click", () => { if (mode !== k) { mode = k; draw(); } });
          toggle.appendChild(b);
        });
      }
      slot.replaceChildren(mode === "q" ? chartCard(data, { toggle }) : chartCard(watchData(data, wm), { title: "다시 본 구간", unit: "회", toggle, empty: "되감거나 멈춘 기록이 아직 없어요" }));
    };
    draw();
    return slot;
  }

  // 보충자료 초안과 「전체 보기」는 화면 배치를 바꾸지 않도록 가운데 시트로 띄운다.
  let SHEET_HOST = null;
  function openSheet(title, content) {
    if (!SHEET_HOST) return;
    const back = el("div", "sheet-back"), sheet = el("div", "sheet");
    const head = el("div", "sheet-head");
    const x = el("button", "sheet-x"); x.type = "button"; x.setAttribute("aria-label", "닫기"); x.appendChild(SMI("x", 18));
    head.append(el("h2", "h2", title), x);
    sheet.append(head, content);
    back.appendChild(sheet);
    const close = () => { back.remove(); document.removeEventListener("keydown", onKey, true); };
    const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
    document.addEventListener("keydown", onKey, true);
    x.addEventListener("click", close);
    back.addEventListener("click", (e) => { if (e.target === back) close(); });
    SHEET_HOST.appendChild(back);
    x.focus();
  }

  const SHOW_TOPICS = 5, SHOW_WINDOWS = 3, SHOW_FORWARDS = 3;          // 첫 화면에 고정해 보이는 개수: 질문이 아무리 늘어도 첫 화면은 이 크기로 한눈에 보이고, 나머지는 「전체 보기」에서 본다
  const moreButton = (onclick) => { const b = button("전체 보기", onclick, "ghost more", null); b.appendChild(SMI("right", 14)); return b; };
  const headRow = (title, extra) => { const h = el("div", "card-head"); h.appendChild(el("h2", "h2", title)); if (extra) h.appendChild(extra); return h; };

  // 전체 보기 시트: 주제 전부
  function allTopicsSheet(data) {
    const box = el("div", "all-list");
    let divider = false;
    data.clusters.forEach((c, i) => {
      if (c.small && !divider && i) { divider = true; box.appendChild(el("div", "tsmall", "소수 질문")); }
      const row = el("div", "all-row");
      const top = el("div", "all-top");
      top.append(el("b", null, c.label), el("span", "all-meta", `${c.size}건 · ${Math.round(c.share * 100)}% · ${range(c.t_min, c.t_max)}${c.unanswered ? ` · 답 못 찾음 ${c.unanswered}` : ""}`));
      row.append(top, el("div", "all-q", c.representative));
      box.appendChild(row);
    });
    openSheet(`많이 나온 주제 ${data.clusters.length}`, box);
  }

  // 전체 보기 시트: 질문이 있었던 구간 전부 (많은 순)
  function allWindowsSheet(data, sugg) {
    const pages = {};
    ((sugg && sugg.items) || []).forEach((it) => { pages[it.window] = it.pages || []; });
    const box = el("div", "all-list");
    [...data.heatmap].filter((b) => b.count > 0).sort((a, b) => b.count - a.count || a.start - b.start).forEach((b) => {
      const w = range(b.start, b.start + data.bin_sec);
      const names = [...data.clusters].filter((c) => (c.bins || {})[b.start]).sort((x, y) => y.bins[b.start] - x.bins[b.start]).slice(0, 2).map((c) => c.label);
      const row = el("div", "all-row");
      const top = el("div", "all-top");
      top.append(el("b", "win", w), el("span", "all-meta", `${b.count}건`));
      const bits = [...names];
      if ((pages[w] || []).length) bits.push(`슬라이드 ${pages[w].join(", ")}쪽`);
      row.append(top);
      if (bits.length) row.appendChild(el("div", "all-q", bits.join(" · ")));
      box.appendChild(row);
    });
    openSheet("질문이 있었던 구간", box);
  }

  // 많이 나온 주제: 위는 주제 목록, 아래는 고른 주제의 상세. 상세 칸은 늘 같은 크기라서 무엇을 눌러도 화면 배치가 바뀌지 않는다.
  function topicsCard(data, loader, videoId) {
    const card = el("section", "card topics");
    card.appendChild(headRow("많이 나온 주제", data.clusters.length > SHOW_TOPICS ? moreButton(() => allTopicsSheet(data)) : null));
    if (!data.clusters.length) { card.appendChild(el("p", "empty", "질문이 아직 없어요")); return card; }
    const max = Math.max(...data.clusters.map((c) => c.size));
    const list = el("div", "tlist"), detail = el("div", "tdetail");
    list.setAttribute("role", "listbox");
    const rows = [];
    const show = (c, row) => {
      rows.forEach((r) => { r.setAttribute("aria-selected", "false"); });
      row.setAttribute("aria-selected", "true");
      detail.replaceChildren();
      const body = el("div", "td-body");
      const chips = el("div", "tchips");
      chips.append(el("span", "chip", `${Math.round(c.share * 100)}%`), el("span", "chip gray", range(c.t_min, c.t_max)));
      if (c.unanswered) chips.appendChild(el("span", "chip warn", `답 못 찾음 ${c.unanswered}`));
      body.append(chips, el("div", "td-label", "대표 질문"), el("div", "quote", c.representative));
      const similar = (c.examples || []).filter((x) => !x.includes(c.representative) && !c.representative.includes(x)).slice(0, 2);
      if (similar.length) { body.appendChild(el("div", "td-label", "비슷한 질문")); similar.forEach((q) => body.appendChild(el("div", "td-sim", q))); }
      const foot = el("div", "td-foot");
      foot.appendChild(button("보충자료 초안", async () => {
        const box = el("div");
        box.appendChild(loading(["초안을 쓰는 중", "근거를 찾는 중"], "sm"));
        openSheet(`보충자료 초안 · ${c.label}`, box);
        try { box.replaceChildren(supplementView(await loader.supplement(videoId, c.label))); }
        catch (e) { box.replaceChildren(el("p", "error", "초안을 만들지 못했어요")); }
      }, "ghost", "file"));
      detail.append(body, foot);
      detail.classList.remove("swap"); void detail.offsetWidth; detail.classList.add("swap");
    };
    data.clusters.slice(0, SHOW_TOPICS).forEach((c) => {
      const row = el("button", "trow");
      row.type = "button"; row.setAttribute("role", "option"); row.setAttribute("aria-selected", "false");
      const bar = el("div", "tbar"), fill = el("i");
      fill.style.width = `${Math.max(6, Math.round((c.size / max) * 100))}%`;
      bar.appendChild(fill);
      row.append(el("span", "tname", c.label), bar, el("span", "tcount", `${c.size}건`));
      row.addEventListener("click", () => show(c, row));
      rows.push(row);
      list.appendChild(row);
    });
    card.append(list, detail);
    show(data.clusters[0], rows[0]);
    return card;
  }

  // 리포트를 PDF로 저장: 보이지 않는 틀 안에 대시보드와 같은 모양의 인쇄용 문서(A4 한 장)를 만들고 인쇄 창을 연다(「PDF로 저장」을 고르면 된다). 서버나 라이브러리가 필요 없다.
  function printReport(meta, data, sugg, r) {
    const f = document.createElement("iframe");
    f.setAttribute("data-sm-print", "1");
    f.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden";
    document.body.appendChild(f);
    const d = f.contentDocument;
    d.open(); d.write("<!doctype html><meta charset='utf-8'><title>학생 이해 피드백 리포트</title>"); d.close();
    const st = d.createElement("style");
    st.textContent = [[400, "Regular"], [600, "SemiBold"], [700, "Bold"]].map(([w, n]) =>
      `@font-face{font-family:"Pretendard";font-weight:${w};src:url("${ASSET}fonts/Pretendard-${n}.woff2") format("woff2")}`).join("") + `
      @page { size: A4; margin: 14mm 14mm 12mm; }
      * { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
      body { margin: 0; font: 400 10.5pt/1.6 "Pretendard", sans-serif; letter-spacing: -.01em; color: #1c2230; word-break: keep-all; }
      .head { display: flex; align-items: center; gap: 12pt; padding-bottom: 12pt; }
      .head img { width: 40pt; height: auto; display: block; }
      .eyebrow { font-size: 9pt; font-weight: 600; color: #0a4fb0; letter-spacing: .02em; }
      h1 { margin: 1pt 0 0; font-size: 20pt; line-height: 1.25; letter-spacing: -.02em; }
      .sub { margin-top: 2pt; font-size: 9.5pt; color: #697284; }
      .grow { flex: 1; }
      .tag { align-self: flex-start; padding: 2pt 9pt; border: 1px dashed #b8c0cc; border-radius: 99pt; font-size: 8.5pt; color: #697284; white-space: nowrap; }
      .tiles { display: grid; grid-template-columns: repeat(3, 1fr); gap: 9pt; }
      .tile { background: #f4f6f9; border-radius: 10pt; padding: 10pt 14pt 9pt; }
      .tile .l { font-size: 9pt; font-weight: 600; color: #697284; }
      .tile .n { font-size: 25pt; font-weight: 700; line-height: 1.2; letter-spacing: -.03em; }
      .tile .n small { font-size: 11pt; font-weight: 600; color: #697284; margin-left: 2pt; }
      .tile.main .n { color: #0a4fb0; }
      .card { margin-top: 10pt; border: 1px solid #e3e8ee; border-radius: 12pt; padding: 12pt 16pt 13pt; break-inside: avoid; }
      h2 { margin: 0 0 8pt; font-size: 11.5pt; font-weight: 700; letter-spacing: -.01em; }
      .axis { display: flex; justify-content: space-between; margin-top: 3pt; font-size: 8.5pt; color: #697284; }
      .trow { display: grid; grid-template-columns: 34% 1fr 36pt; gap: 10pt; align-items: center; padding: 3.5pt 0; }
      .trow .nm { font-weight: 600; font-size: 10pt; }
      .trow .bar { height: 6pt; border-radius: 3pt; background: #eef1f5; overflow: hidden; } .trow .bar i { display: block; height: 100%; background: #0b63d9; border-radius: 3pt; }
      .trow .ct { text-align: right; font-size: 9.5pt; color: #4a5262; font-variant-numeric: tabular-nums; }
      .lead { margin: 0 0 4pt; font-size: 11pt; line-height: 1.65; }
      .rrow { display: grid; grid-template-columns: 78pt 1fr; gap: 12pt; padding: 8pt 0; border-top: 1px solid #e3e8ee; }
      .rrow .k { font-size: 9pt; font-weight: 700; color: #697284; padding-top: 1pt; }
      .win { display: flex; gap: 10pt; align-items: baseline; padding: 1.5pt 0; font-size: 9.5pt; color: #4a5262; } .win b { color: #0a4fb0; font-size: 10pt; min-width: 62pt; font-variant-numeric: tabular-nums; }
      .chips { display: flex; flex-wrap: wrap; gap: 5pt; } .chip { padding: 2pt 9pt; border-radius: 99pt; background: rgba(11,99,217,.09); color: #0a4fb0; font-weight: 600; font-size: 9.5pt; }
      .qs { margin: 0; padding: 0; list-style: none; counter-reset: q; } .qs li { counter-increment: q; position: relative; padding: 1.5pt 0 1.5pt 16pt; font-size: 9.5pt; color: #4a5262; }
      .qs li::before { content: counter(q); position: absolute; left: 0; top: 2.5pt; width: 11pt; height: 11pt; border-radius: 50%; background: #eef1f5; color: #697284; font-size: 7.5pt; font-weight: 700; text-align: center; line-height: 11pt; }
`;
    d.head.appendChild(st);
    const mk = (tag, cls, text, parent) => { const e = d.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; (parent || d.body).appendChild(e); return e; };
    const rate = data.total ? Math.round((data.answered / data.total) * 100) : 0;

    const head = mk("div", "head");
    const img = d.createElement("img"); img.src = `${ASSET}img/mascot-prof.png`; img.alt = ""; head.appendChild(img);
    const hb = mk("div", null, null, head);
    mk("div", "eyebrow", "SNOW:MATE", hb); mk("h1", null, meta.title || "학생 이해 피드백 리포트", hb);
    mk("div", "sub", `학생 이해 피드백 리포트 · ${new Date().toLocaleDateString("ko-KR", { year: "numeric", month: "long", day: "numeric" })}`, hb);
    mk("span", "grow", null, head);
    if (data.synthetic) mk("span", "tag", "가상 데이터", head);

    const tiles = mk("div", "tiles");
    [["질문", String(data.total), "건", true], ["강의에서 답한 비율", String(rate), "%"], ["Q&A에 남긴 질문", String(meta.forwarded), "건"]].forEach(([l, n, u, main]) => {
      const t = mk("div", "tile" + (main ? " main" : ""), null, tiles);
      mk("div", "l", l, t); const nn = mk("div", "n", n, t); mk("small", null, u, nn);
    });

    if (data.heatmap.length) {                                            // 질문이 몰린 구간: 대시보드와 같은 막대 그래프 (상위 3개는 건수 표시)
      const c = mk("div", "card"); mk("h2", null, "질문이 몰린 구간", c);
      const bin = data.bin_sec, byStart = Object.fromEntries(data.heatmap.map((b) => [b.start, b.count]));
      const last = data.heatmap[data.heatmap.length - 1].start, duration = Math.max(data.duration_sec || 0, last + bin), max = Math.max(...data.heatmap.map((b) => b.count));
      const top = [...data.heatmap].sort((a, b) => b.count - a.count || a.start - b.start).slice(0, 3).map((b) => b.start);
      const n = Math.max(1, Math.ceil(duration / bin)), W = 700, H = 96, PT = 16, gap = 4, bw = (W - gap * (n - 1)) / n;
      const NS = "http://www.w3.org/2000/svg", svg = d.createElementNS(NS, "svg");
      svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("width", "100%"); svg.style.display = "block";
      for (let i = 0; i < n; i++) {
        const s0 = i * bin, v = byStart[s0] || 0, h = v ? Math.max(4, (v / max) * (H - PT)) : 2;
        const rc = d.createElementNS(NS, "rect");
        rc.setAttribute("x", String(i * (bw + gap))); rc.setAttribute("y", String(H - h)); rc.setAttribute("width", String(bw)); rc.setAttribute("height", String(h)); rc.setAttribute("rx", "3");
        rc.setAttribute("fill", top.includes(s0) ? "#0b63d9" : v ? "#8fb4ee" : "#e3e8ee");
        svg.appendChild(rc);
        if (top.includes(s0)) {
          const t = d.createElementNS(NS, "text"); t.textContent = `${v}건`;
          t.setAttribute("x", String(i * (bw + gap) + bw / 2)); t.setAttribute("y", String(H - h - 4)); t.setAttribute("text-anchor", "middle"); t.setAttribute("font-size", "10"); t.setAttribute("font-weight", "700"); t.setAttribute("fill", "#0a4fb0");
          svg.appendChild(t);
        }
      }
      c.appendChild(svg);
      const ax = mk("div", "axis", null, c); [0, 0.25, 0.5, 0.75, 1].forEach((fr) => mk("span", null, fmt(Math.round(duration * fr)), ax));
    }

    if (data.clusters.length) {                                           // 많이 나온 주제
      const c = mk("div", "card"); mk("h2", null, "많이 나온 주제", c);
      const max = Math.max(...data.clusters.map((x) => x.size));
      data.clusters.slice(0, 6).forEach((x) => {
        const row = mk("div", "trow", null, c); mk("span", "nm", x.label, row);
        const bar = mk("div", "bar", null, row); const fill = d.createElement("i"); fill.style.width = `${Math.max(6, Math.round((x.size / max) * 100))}%`; bar.appendChild(fill);
        mk("span", "ct", `${x.size}건`, row);
      });
    }

    const rc = mk("div", "card"); mk("h2", null, "이번 주 리포트", rc); mk("p", "lead", r.text.summary, rc);
    const items = sugg && sugg.items ? sugg.items.slice(0, 3) : [];
    if (items.length) {
      const row = mk("div", "rrow", null, rc); mk("div", "k", "복습 구간", row); const box = mk("div", null, null, row);
      items.forEach((it) => { const w = mk("div", "win", null, box); mk("b", null, it.window, w); mk("span", null, `${it.count}건 · ${it.topics.slice(0, 2).join(", ")}${it.pages && it.pages.length ? ` · 슬라이드 ${it.pages.join(", ")}쪽` : ""}`, w); });
    }
    const concepts = (r.text.prep.concepts || []).slice(0, 4);
    if (concepts.length) { const row = mk("div", "rrow", null, rc); mk("div", "k", "수업에서 다룰 것", row); const box = mk("div", "chips", null, row); concepts.forEach((t) => mk("span", "chip", t, box)); }
    const disc = (r.text.prep.discussion || []).slice(0, 3);
    if (disc.length) { const row = mk("div", "rrow", null, rc); mk("div", "k", "토의 질문", row); const ul = mk("ul", "qs", null, row); disc.forEach((t) => mk("li", null, t, ul)); }

    const done = () => { try { f.remove(); } catch (e) { /* 이미 지워짐 */ } };
    f.contentWindow.addEventListener("afterprint", done);
    const go = () => { f.contentWindow.focus(); f.contentWindow.print(); };
    const imgReady = img.decode ? img.decode().catch(() => {}) : Promise.resolve();
    const fit = () => {                                                    // 인쇄 폭(A4에서 여백을 뺀 약 688px)으로 높이를 재서, 한 장(약 1000px)보다 길면 그만큼 줄인다
      f.style.width = "688px"; f.style.height = "1200px";
      const h = d.body.offsetHeight;
      if (h > 1000) d.body.style.zoom = String(Math.max(0.6, 1000 / h));
    };
    Promise.all([d.fonts && d.fonts.ready ? d.fonts.ready : Promise.resolve(), imgReady]).then(() => { fit(); setTimeout(go, 150); });          // 글꼴과 그림이 준비된 뒤에 연다 (아니면 빠진 채 인쇄된다)
    setTimeout(done, 120000);
  }

  // 이번 주 리포트 한 장: 요약 한두 줄 아래에 라벨과 내용을 표처럼 한 덩어리로 둔다. 「PDF 저장」은 이 카드에서 한다.
  function reportCard(data, sugg, reportPromise, onReport) {
    const card = el("section", "card report");
    const head = el("div", "rp-head");
    head.append(el("h2", "h2", "이번 주 리포트"));
    const sum = el("p", "lead");
    sum.appendChild(loading(["리포트를 쓰는 중", "숫자를 확인하는 중"], "xs"));
    const rows = el("div", "rp-rows");
    rows.hidden = true;
    card.append(head, sum, rows);
    const row = (title, node, more) => { const r = el("div", "rp-row" + (more ? " has-more" : "")); r.append(el("div", "k", title), node); if (more) r.appendChild(more); rows.appendChild(r); };
    reportPromise.then((r) => {
      sum.textContent = r.text.summary;
      const items = sugg && sugg.items ? sugg.items.slice(0, SHOW_WINDOWS) : [];
      if (items.length) {
        const ul = el("ul", "rp-list");
        items.forEach((it) => {
          const li = el("li");
          li.append(el("b", null, it.window), el("span", null, `${it.count}건 · ${it.topics.slice(0, 2).join(", ")}${it.pages && it.pages.length ? ` · 슬라이드 ${it.pages.join(", ")}쪽` : ""}`));
          ul.appendChild(li);
        });
        const more = data.heatmap.filter((b) => b.count > 0).length > SHOW_WINDOWS ? moreButton(() => allWindowsSheet(data, sugg)) : null;
        row("복습 구간", ul, more);
      }
      const concepts = (r.text.prep.concepts || []).slice(0, 4);
      if (concepts.length) { const box = el("div", "rp-chips"); concepts.forEach((t) => box.appendChild(el("span", "chip", t))); row("수업에서 다룰 것", box); }
      const disc = (r.text.prep.discussion || []).slice(0, 3);
      if (disc.length) row("토의 질문", list(disc));
      rows.hidden = !rows.children.length;
      if (onReport) onReport(r);                                       // 화면 맨 위의 「PDF 저장」이 이 글을 쓴다
    }).catch(() => { sum.textContent = `질문 ${data.total}건`; });
    return card;
  }

  // Q&A에 남긴 질문은 있을 때만 보인다 (개수는 위의 숫자에 이미 있다). 각 질문에 교수님 답을 적어 두면 같은 강좌에서 같은 뜻의 질문에 「교수님 답변」으로 바로 나간다 (R19).
  function forwardsCard(fw, answers, loader, videoId) {
    const clean = (f) => f.text.replace(/^(교수님, )?강의 [^\n]*\n/, "");
    const canAnswer = !!(loader && loader.answer);
    const byForward = new Map((answers || []).filter((a) => a.forward_id != null).map((a) => [a.forward_id, a]));
    const rowOf = (f) => {
      const item = el("div", "fw-item"), r = el("div", "row"), box = el("div", "fw-answer");
      const state = el("button", "btn ghost mini"); state.type = "button";
      r.append(el("div", "row-text", clean(f)), el("span", "chip gray", fmt(f.t)));
      if (canAnswer) r.appendChild(state);
      const paint = () => {
        const a = byForward.get(f.id);
        state.textContent = a ? "답변함" : "답변하기";
        state.classList.toggle("done", !!a);
        box.replaceChildren();
        if (a) {
          box.append(el("div", "fw-text", a.answer));
          const del = button("지우기", async () => { try { await loader.unanswer(a.id); byForward.delete(f.id); paint(); } catch (e) { del.textContent = "지우지 못했어요"; } }, "ghost mini");
          box.appendChild(del);
        }
      };
      state.addEventListener("click", () => {
        if (!box.querySelector("textarea") && !byForward.get(f.id)) {
          const ta = el("textarea", "fw-input"); ta.rows = 3; ta.maxLength = 1500; ta.placeholder = "같은 질문을 하는 학생에게 「교수님 답변」으로 보여요";
          const msg = el("span", "fw-msg");
          ta.addEventListener("input", () => { msg.textContent = ""; });                 // 「답을 적어 주세요」는 적기 시작하면 사라진다
          const save = button("저장", async () => {
            const text = ta.value.trim();
            if (!text) { msg.textContent = "답을 적어 주세요"; return; }
            save.disabled = true; msg.textContent = "";
            try { const d = await loader.answer(videoId, clean(f), text, f.id); byForward.set(f.id, { id: d.id, answer: text, forward_id: f.id }); paint(); }
            catch (e) { save.disabled = false; msg.textContent = "저장하지 못했어요"; }
          }, "primary mini");
          const cancel = button("취소", () => paint(), "ghost mini");
          const bar = el("div", "fw-bar"); bar.append(save, cancel, msg);
          box.replaceChildren(ta, bar); ta.focus();
        } else if (byForward.get(f.id)) box.hidden = !box.hidden;
      });
      paint();
      item.append(r, box);
      return item;
    };
    const card = el("section", "card");
    card.appendChild(headRow("Q&A에 남긴 질문", fw.length > SHOW_FORWARDS ? moreButton(() => { const b = el("div", "all-list"); fw.forEach((f) => b.appendChild(rowOf(f))); openSheet(`Q&A에 남긴 질문 ${fw.length}`, b); }) : null));
    fw.slice(0, SHOW_FORWARDS).forEach((f) => card.appendChild(rowOf(f)));
    return card;
  }

  // Q&A 게시판에서 가져온 교수님 답 (R19): 학생들의 브라우저가 게시판에서 읽어 온 것. 교수님이 맞다고 확인한 것만 남기도록 지울 수 있고, 지운 것은 다시 가져오지 않는다.
  function boardAnswersCard(items, loader) {
    const card = el("section", "card");
    card.appendChild(headRow("Q&A 게시판에서 가져온 답변", el("span", "chart-unit", `${items.length}개`)));
    items.forEach((a) => {
      const item = el("div", "fw-item"), r = el("div", "row");
      const text = el("div", "row-text");
      text.append(el("div", "fw-q", a.question), el("div", "fw-a", a.answer));
      const del = button("지우기", async () => { try { await loader.unanswer(a.id); item.remove(); if (!card.querySelector(".fw-item")) card.remove(); } catch (e) { del.textContent = "지우지 못했어요"; } }, "ghost mini");
      r.append(text, el("span", "chip gray", (a.day || "").slice(5).replace("-", "/")), loader.unanswer ? del : el("span"));
      item.appendChild(r);
      card.appendChild(item);
    });
    return card;
  }

  // ---------- 보충자료 초안 ----------
  function supplementView(d) {
    const box = el("div", "draft");
    if (!d.ok) { box.appendChild(el("p", "error", "초안을 만들지 못했어요")); return box; }
    [["개념 요약", d.draft.concept], ["쉬운 설명", d.draft.easy], ["예시", d.draft.example]].forEach(([t, x]) => box.append(el("div", "k", t), el("p", null, x)));
    box.append(el("div", "k", "자주 헷갈리는 점"), list(d.draft.confusing));
    const text = [`# 보충자료 초안: ${d.label}`, "", "## 개념 요약", d.draft.concept, "", "## 쉬운 설명", d.draft.easy, "", "## 예시", d.draft.example, "", "## 자주 헷갈리는 점",
      ...d.draft.confusing.map((x) => `- ${x}`), "", `_${d.notice}_`].join("\n");
    const act = el("div", "actions"), cp = button("복사", () => copyText(text, cp), "ghost");
    act.append(cp, el("span", "foot", d.notice));
    box.appendChild(act);
    if (d.evidence && d.evidence.length) {
      const det = el("details", "more");
      det.appendChild(el("summary", null, "근거로 쓴 강의 내용"));
      d.evidence.forEach((e) => { const r = el("div", "ev"); r.append(el("span", "chip gray", e.label), el("span", null, e.text)); det.appendChild(r); });
      box.appendChild(det);
    }
    return box;
  }

  // root: 그릴 곳(ShadowRoot 또는 요소). loader: {videos(), insights(id), forwards(id), report(id), suggestions(id), supplement(id, label)} 각각 Promise.
  // opts: {assetBase: 화면 코드·글꼴·이미지가 있는 주소(끝에 /)}
  // 「확인 필요」: AI 답이 근거에 충실한지 모델 판정이 엇갈린 것만 올라온다. 없으면 보이지 않는다. 교수자는 「맞아요」「틀렸어요」만 누른다 (T62, ADR-0016).
  function reviewCard(items, loader, done) {
    const card = el("section", "card review");
    items.forEach((it) => {
      const row = el("div", "rv-item");
      const text = el("div", "rv-text");
      const src = el("div", "rv-src");
      it.sources.forEach((s) => src.appendChild(el("span", "chip gray", s.label)));
      text.append(el("div", "rv-q", it.question), el("div", "rv-a", it.answer.replace(/\s*\[S\d+\]/g, "")), src);
      const decide = (verdict) => loader.review(it.id, verdict).then(() => { row.remove(); done(); }).catch(() => {});
      const acts = el("div", "rv-acts");
      const mk = (cls, icon, label, verdict) => { const b = el("button", "rv-btn " + cls, label); b.type = "button"; b.prepend(SMI(icon, 14)); b.addEventListener("click", () => decide(verdict)); return b; };
      acts.append(mk("ok", "check", "맞아요", "ok"), mk("no", "x", "틀렸어요", "wrong"));
      row.append(text, acts);
      card.appendChild(row);
    });
    return card;
  }

  async function mount(root, loader, opts) {
    const base = (opts && opts.assetBase) || "/ext/";
    ASSET = base;
    ensureFont(base);
    const wrap = el("div", "dash-root"), dash = el("div", "dash");
    wrap.appendChild(dash);
    SHEET_HOST = dash;
    root.appendChild(wrap);
    let videoId = null;

    const top = el("header", "top");
    const mascot = el("img");
    mascot.src = `${base}img/mascot-prof.png`; mascot.alt = ""; mascot.width = 44; mascot.height = 41;
    const badge = el("span", "badge", "가상 데이터");
    badge.hidden = true;
    badge.title = "시연용으로 만든 가상 질문이 들어 있어요. 실제 학생의 질문이 아니에요";
    const sel = el("select", "select");
    sel.setAttribute("aria-label", "강의 선택");
    const rvChip = el("button", "chip warn rv-chip");
    rvChip.type = "button"; rvChip.hidden = true;
    let printState = null;                                           // 리포트와 집계가 모두 준비되면 채운다 (PDF는 이 화면 전체를 담는다)
    const pdfBtn = button("PDF 저장", () => { if (printState) printReport(printState.meta, printState.data, printState.sugg, printState.r); }, "pdf", "download");
    pdfBtn.disabled = true;
    top.append(mascot, el("div", "h1", "학생 이해 피드백"), badge, el("span", "grow"), rvChip, pdfBtn, sel);
    const body = el("div", "body");
    const rvBox = el("div", "rv-box");
    top.appendChild(rvBox);                                        // 칩 아래에 뜨는 작은 목록 (본문을 밀어내지 않는다)
    dash.append(top, body);
    body.addEventListener("click", () => rvBox.replaceChildren());
    let rvCount = 0;
    const rvLabel = () => { rvChip.textContent = `확인 필요 ${rvCount}`; };
    const rvUpdate = () => { rvCount = Math.max(0, rvCount - 1); rvLabel(); if (!rvCount) { rvChip.hidden = true; rvBox.replaceChildren(); } };
    async function loadReviews() {                                      // 판정이 엇갈린 답이 있을 때만 작은 칩이 생긴다. 실패해도 화면은 그대로다
      rvBox.replaceChildren(); rvChip.hidden = true;
      if (!loader.reviews || !videoId) return;
      const id = videoId;
      try {
        const d = await loader.reviews(id);
        if (id !== videoId || !d || !d.count) return;
        rvCount = d.count; rvLabel(); rvChip.hidden = false;
        rvChip.onclick = () => { rvBox.firstChild ? rvBox.replaceChildren() : rvBox.replaceChildren(reviewCard(d.items, loader, rvUpdate)); };
      } catch (e) {}
    }

    let renderToken = 0;
    async function render() {
      const mine = ++renderToken;                                     // 영상을 빠르게 바꿨을 때 늦게 온 이전 영상의 결과가 덮어쓰지 않게
      printState = null; pdfBtn.disabled = true;
      loadReviews();
      body.replaceChildren(loading(["질문을 불러오는 중", "구간을 계산하는 중"], "lg"));
      try {
        const reportPromise = loader.report(videoId);
        reportPromise.catch(() => {});
        // 숫자와 히트맵은 AI 없이 바로 나오므로 먼저 그리고, 주제 묶음(AI)은 이어서 채운다 (답답함을 줄인다: 처음 열 때 묶음까지 기다리면 몇 초 걸린다).
        const fullP = loader.insights(videoId), fwP = loader.forwards(videoId), suggP = loader.suggestions(videoId).catch(() => null);
        fullP.catch(() => {}); suggP.catch(() => {});
        if (loader.insightsLight) {
          const [light, fw0] = await Promise.all([loader.insightsLight(videoId).catch(() => null), fwP]);
          if (mine !== renderToken) return;
          if (light) {
            badge.hidden = !light.synthetic;
            const wait = el("section", "card topics");
            wait.append(el("h2", "h2", "많이 나온 주제"), loading(["질문을 읽는 중", "비슷한 질문을 묶는 중", "주제 이름을 정하는 중"], "sm"));
            const grid0 = el("div", "grid single");
            grid0.append(wait);
            body.replaceChildren(tiles(light, fw0.length), chartCard(light), grid0);
          }
        }
        const ansP = (loader.answers ? loader.answers(videoId) : Promise.resolve(null)).then((d) => (d && d.items) || []).catch(() => []);
        const wmP = (loader.watchmap ? loader.watchmap(videoId) : Promise.resolve(null)).catch(() => null);
        const [data, fw, sugg, wm, ans] = await Promise.all([fullP, fwP, suggP, wmP, ansP]);
        if (mine !== renderToken) return;
        badge.hidden = !data.synthetic;
        const grid = el("div", "grid");
        const meta = { title: (sel.selectedOptions[0] || {}).textContent || "", forwarded: fw.length };
        grid.append(topicsCard(data, loader, videoId), reportCard(data, sugg, reportPromise, (r) => { if (mine === renderToken) { printState = { meta, data, sugg, r }; pdfBtn.disabled = false; } }));
        body.replaceChildren(tiles(data, fw.length), chartBlock(data, wm), grid, ...(fw.length ? [forwardsCard(fw, ans, loader, videoId)] : []), ...(ans.some((a) => a.source === "board") ? [boardAnswersCard(ans.filter((a) => a.source === "board"), loader)] : []));
      } catch (e) {
        if (mine !== renderToken) return;
        body.replaceChildren(el("p", "error", String(e && e.message) === "401" ? ERR_AUTH : ERR_LOAD));
      }
    }
    const notReady = () => (videos.find((v) => v.video_id === videoId) || {}).ready === false;
    const SEM = "__semester__";
    let course = null;
    sel.addEventListener("change", () => { if (sel.value === SEM) { renderSemester(); return; } videoId = sel.value; start(); });

    // 학기말 리포트 (R18): 한 강좌의 모든 영상을 한 화면에. 영상을 누르면 그 영상의 화면으로 넘어간다.
    async function renderSemester() {
      const mine = ++renderToken;
      printState = null; pdfBtn.disabled = true; rvChip.hidden = true; rvBox.replaceChildren(); badge.hidden = true;
      body.replaceChildren(loading(["질문을 모으는 중", "주제를 합치는 중", "요약을 쓰는 중"], "lg"));
      try {
        const d = await loader.semester(course);
        if (mine !== renderToken) return;
        badge.hidden = !d.synthetic;
        if (!d.videos.length) { body.replaceChildren(el("p", "empty", "질문이 아직 없어요")); return; }
        const row = el("div", "tiles");
        [["질문이 있었던 영상", `${d.videos.length}`, `/ ${d.videos_total}개`, true], ["질문", String(d.questions), "건"], ["강의에서 답한 비율", String(d.rate), "%"]].forEach(([label, n, unit, main]) => {
          const t = el("div", "tile" + (main ? " main" : "")), num = el("div", "tile-num", n);
          num.appendChild(el("small", null, unit)); t.append(el("div", "tile-label", label), num); row.appendChild(t);
        });
        const vc = el("section", "card topics");
        vc.appendChild(headRow("질문이 많았던 영상", null));
        const vlist = el("div", "tlist"), vmax = Math.max(...d.videos.map((v) => v.questions));
        d.videos.slice(0, 10).forEach((v) => {
          const r = el("button", "trow"); r.type = "button";
          const bar = el("div", "tbar"), fill = el("i"); fill.style.width = `${Math.max(6, Math.round((v.questions / vmax) * 100))}%`; bar.appendChild(fill);
          r.append(el("span", "tname", (v.week != null ? `${v.week}주차 ` : "") + ((videos.find((x) => x.video_id === v.video_id) || {}).title || v.title)), bar, el("span", "tcount", `${v.questions}건`));
          r.title = v.top_start != null ? `가장 몰린 구간 ${range(v.top_start, v.top_start + v.bin_sec)} (${v.top_count}건)` : "";
          r.addEventListener("click", () => { sel.value = v.video_id; videoId = v.video_id; start(); });
          vlist.appendChild(r);
        });
        vc.appendChild(vlist);
        const parts = [row, vc];
        if (d.topics.length) {
          const tc = el("section", "card topics");
          tc.appendChild(headRow("학기 전체에서 많이 나온 주제", null));
          const tmax = Math.max(...d.topics.map((t) => t.size)), tl = el("div", "tlist");
          d.topics.forEach((t) => {
            const r = el("div", "trow static"), bar = el("div", "tbar"), fill = el("i"); fill.style.width = `${Math.max(6, Math.round((t.size / tmax) * 100))}%`; bar.appendChild(fill);
            r.append(el("span", "tname", t.label), bar, el("span", "tcount", `${t.size}건 · ${t.videos}개 영상`));
            tl.appendChild(r);
          });
          tc.appendChild(tl); parts.push(tc);
        }
        if (d.text && d.text.summary) {
          const rc = el("section", "card report");
          rc.appendChild(el("div", "rp-head")).appendChild(el("h2", "h2", "학기 요약"));
          rc.appendChild(el("p", "lead", d.text.summary));
          if (d.text.notes.length) rc.appendChild(list(d.text.notes));
          parts.push(rc);
        }
        body.replaceChildren(...parts);
      } catch (e) {
        if (mine !== renderToken) return;
        body.replaceChildren(el("p", "error", String(e && e.message) === "401" ? ERR_AUTH : ERR_LOAD));
      }
    }

    let videos = [];
    try { videos = await loader.videos(); }
    catch (e) { body.replaceChildren(el("p", "error", String(e && e.message) === "401" ? ERR_AUTH : ERR_LOAD)); return; }
    if (!videos.length) { body.replaceChildren(el("p", "empty", "영상이 없어요")); return; }
    const courses = [...new Set(videos.map((v) => v.course).filter(Boolean))];
    if (loader.semester && courses.length === 1 && videos.filter((v) => (v.questions || 0) > 0).length >= 1) {          // 강좌가 하나로 정해지고 질문이 있을 때만 「학기 전체」를 보인다
      course = courses[0];
      const o = el("option", null, "학기 전체"); o.value = SEM; sel.appendChild(o);
    }
    videos.forEach((v) => { const o = el("option", null, (v.title || v.video_id) + (v.ready === false ? " · 준비 안 됨" : "")); o.value = v.video_id; sel.appendChild(o); });
    if (sel.value === SEM && videos.length) sel.selectedIndex = 1;                    // 처음에는 영상 하나를 연다 (학기 전체는 고르면 열린다)
    const wanted = (opts && opts.videoId) || (new URLSearchParams(location.search)).get("video_id");
    const firstReady = videos.filter((v) => v.ready !== false).sort((a, b) => (b.questions || 0) - (a.questions || 0))[0];   // 처음 열 때는 내용이 있고 질문이 가장 많은 영상부터 (강좌 페이지 순서의 첫 영상이 준비 안 됨이면 빈 화면만 보였다)
    if (wanted && videos.some((v) => v.video_id === wanted)) sel.value = wanted;
    else if (firstReady) sel.value = firstReady.video_id;
    videoId = sel.value;
    // 강의 내용이 올라가지 않은 영상은 질문도 없다: 서버에 물어 오류를 만들지 않고 알려 준다
    function start() {
      renderToken++; printState = null; pdfBtn.disabled = true;
      if (notReady()) { rvChip.hidden = true; rvBox.replaceChildren(); badge.hidden = true; body.replaceChildren(el("p", "empty", "강의 내용이 아직 준비되지 않았어요")); return; }
      render();
    }
    start();
  }

  window.SnowmateDashboard = { mount };
})();
