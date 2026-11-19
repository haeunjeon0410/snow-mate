// 교수자 대시보드 「학생 이해 피드백」 화면. 독립 페이지(dashboard.html)와 SNOWBOARD 강의 페이지 주입(snowboard.js)이 같이 쓴다.
// 서버가 준 글은 모두 textContent로만 넣는다. 숫자는 서버(코드)가 센 값을 그대로 보여 준다.
// 한 화면에 한 번씩만: 숫자 세 개, 질문이 몰린 구간 그래프, 많이 나온 주제(눌러서 그 자리에서 펼침), 이번 주 리포트 한 장. 상세 보기 페이지는 없다.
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
  const SHOW_TOPICS = 5;          // 처음에 보이는 주제 수 (나머지는 「전체 보기」로)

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
    [["질문", String(data.total), "건"], ["강의에서 답한 비율", String(rate), "%"], ["Q&A에 남긴 질문", String(forwarded), "건"]].forEach(([label, n, unit], i) => {
      const t = el("div", "tile" + (i === 0 ? " main" : ""));
      const num = el("div", "tile-num", n);
      num.appendChild(el("small", null, unit));
      t.append(el("div", "tile-label", label), num);
      row.appendChild(t);
    });
    return row;
  }

  function chartCard(data) {
    const card = el("section", "card chart");
    card.appendChild(el("h2", "h2", "질문이 몰린 구간"));
    if (!data.heatmap.length) { card.appendChild(el("p", "empty", "질문이 아직 없어요")); return card; }
    const bin = data.bin_sec, byStart = Object.fromEntries(data.heatmap.map((b) => [b.start, b.count]));
    const last = data.heatmap[data.heatmap.length - 1].start, max = Math.max(...data.heatmap.map((b) => b.count));
    const top = [...data.heatmap].sort((a, b) => b.count - a.count).slice(0, 3).map((b) => b.start);
    const bars = el("div", "heat");
    const info = Object.fromEntries(data.heatmap.map((b) => [b.start, b]));
    const tip = el("div", "tip");
    tip.hidden = true;
    const showTip = (s, b) => {                                          // 막대에 마우스를 올리면 그 구간의 질문이 보인다 (상세 보기에 가지 않아도)
      const d = info[s];
      if (!d) { tip.hidden = true; return; }
      const head = el("div", "tip-h");
      head.append(el("b", null, range(s, s + bin)), el("span", "chip", `${d.count}건`));
      tip.replaceChildren(head);
      (d.samples || []).forEach((q) => tip.appendChild(el("div", "tip-q", q)));
      if (d.count > (d.samples || []).length) tip.appendChild(el("div", "tip-more", `외 ${d.count - (d.samples || []).length}건`));
      tip.hidden = false;
      const cr = card.getBoundingClientRect(), br = b.getBoundingClientRect();
      const x = br.left + br.width / 2 - cr.left, w = tip.offsetWidth;
      tip.style.left = `${Math.max(8, Math.min(x - w / 2, cr.width - w - 8))}px`;
      const above = br.top - cr.top - tip.offsetHeight - 8;
      tip.style.top = `${above >= 44 ? above : br.bottom - cr.top + 8}px`;                 // 위에 자리가 모자라면(제목을 가리게 되면) 막대 아래에 띄운다
    };
    for (let s = 0; s <= last; s += bin) {
      const n = byStart[s] || 0, b = el("div", "bar" + (top.includes(s) ? " hot" : n ? " on" : ""));
      b.style.height = n ? `${Math.max(5, Math.round((n / max) * 100))}%` : "2px";
      if (n) {                                                         // 마우스(올리기), 키보드(초점), 터치(누르기) 모두 그 구간의 질문을 보여 준다
        b.tabIndex = 0; b.setAttribute("aria-label", `${range(s, s + bin)} ${n}건`);
        b.addEventListener("mouseenter", () => showTip(s, b)); b.addEventListener("mouseleave", () => { tip.hidden = true; });
        b.addEventListener("focus", () => showTip(s, b)); b.addEventListener("blur", () => { tip.hidden = true; });
        b.addEventListener("click", () => showTip(s, b));
      }
      bars.appendChild(b);
    }
    const axis = el("div", "axis");
    [0, 0.5, 1].forEach((f) => axis.appendChild(el("span", null, fmt((last + bin) * f))));
    card.append(bars, axis, tip);          // 많이 몰린 구간은 진한 막대로 보이고, 구간별 건수와 관련 쪽은 아래 리포트의 「복습 구간」에 있다
    return card;
  }

  // 주제를 누르면 그 자리에서 펼쳐진다(한 번에 하나). 펼치면 대표 질문, 비슷한 질문, 구간, 보충자료 초안 단추가 나온다.
  function topicsCard(data, loader, videoId) {
    const card = el("section", "card topics");
    card.appendChild(el("h2", "h2", "많이 나온 주제"));
    if (!data.clusters.length) { card.appendChild(el("p", "empty", "질문이 아직 없어요")); return card; }
    const max = Math.max(...data.clusters.map((c) => c.size));
    let opened = null;
    const close = () => { if (opened) { opened.classList.remove("open"); opened.querySelector(".trow").setAttribute("aria-expanded", "false"); opened = null; } };
    const makeGroup = (c) => {
      const g = el("div", "tgroup"), row = el("button", "trow");
      row.type = "button"; row.setAttribute("aria-expanded", "false");
      const bar = el("div", "tbar"), fill = el("i");
      fill.style.width = `${Math.max(6, Math.round((c.size / max) * 100))}%`;
      bar.appendChild(fill);
      const count = el("span", "tcount", `${c.size}건`);
      const chev = el("span", "tchev"); chev.appendChild(SMI("down", 14)); count.appendChild(chev);
      row.append(el("span", "tname", c.label), bar, count);
      const panel = el("div", "tpanel");
      const chips = el("div", "tchips");
      chips.append(el("span", "chip", `${Math.round(c.share * 100)}%`), el("span", "chip gray", range(c.t_min, c.t_max)));
      if (c.unanswered) chips.appendChild(el("span", "chip warn", `답 못 찾음 ${c.unanswered}`));
      panel.append(chips, el("div", "quote", c.representative));
      const similar = (c.examples || []).filter((x) => !x.includes(c.representative) && !c.representative.includes(x)).slice(0, 5);          // 대표 질문에 말머리만 붙인 것은 같은 질문이라 뺀다
      if (similar.length) panel.append(el("div", "k", "비슷한 질문"), list(similar));
      const draft = el("div");
      const make = button("보충자료 초안", async () => {
        if (draft.firstChild) { draft.replaceChildren(); make.classList.remove("on"); return; }
        make.disabled = true;
        draft.replaceChildren(loading(["초안을 쓰는 중", "근거를 찾는 중"], "sm"));
        try { draft.replaceChildren(supplementView(await loader.supplement(videoId, c.label))); make.classList.add("on"); }
        catch (e) { draft.replaceChildren(el("p", "error", "초안을 만들지 못했어요")); }
        make.disabled = false;
      }, "ghost");
      const act = el("div", "actions"); act.appendChild(make);
      panel.append(act, draft);
      row.addEventListener("click", () => {
        const was = g.classList.contains("open");
        close();
        if (!was) { g.classList.add("open"); row.setAttribute("aria-expanded", "true"); opened = g; }
      });
      g.append(row, panel);
      return g;
    };
    let dividerShown = false, hiddenBox = null, shown = 0;
    data.clusters.forEach((c, i) => {
      const target = i < SHOW_TOPICS ? card : (hiddenBox = hiddenBox || el("div", "thidden"));
      if (c.small && !dividerShown && shown) { dividerShown = true; target.appendChild(el("div", "tsmall", "소수 질문")); }
      target.appendChild(makeGroup(c));
      shown += 1;
    });
    if (hiddenBox) {
      hiddenBox.hidden = true;
      const n = data.clusters.length - SHOW_TOPICS;
      const more = button(`전체 보기 ${n}`, () => { hiddenBox.hidden = !hiddenBox.hidden; more.textContent = hiddenBox.hidden ? `전체 보기 ${n}` : "접기"; }, "ghost");
      more.classList.add("tmore");
      card.append(hiddenBox, more);
    }
    return card;
  }

  // 리포트를 PDF로 저장: 보이지 않는 틀 안에 인쇄용 문서를 만들고 인쇄 창을 연다(「PDF로 저장」을 고르면 된다). 서버나 라이브러리가 필요 없다.
  function printReport(meta, data, sugg, r) {
    const f = document.createElement("iframe");
    f.setAttribute("data-sm-print", "1");
    f.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden";
    document.body.appendChild(f);
    const d = f.contentDocument;
    d.open(); d.write("<!doctype html><meta charset='utf-8'><title>학생 이해 피드백 리포트</title>"); d.close();
    const st = d.createElement("style");
    st.textContent = [[400, "Regular"], [600, "SemiBold"], [700, "Bold"]].map(([w, n]) =>
      `@font-face{font-family:"Pretendard";font-weight:${w};src:url("${ASSET}fonts/Pretendard-${n}.woff2") format("woff2")}`).join("") + `@page { margin: 18mm 16mm; }
      body { font: 400 12pt/1.65 "Pretendard", sans-serif; color: #1c2230; word-break: keep-all; }
      h1 { font-size: 20pt; margin: 0 0 2pt; } .sub { color: #697284; font-size: 10.5pt; margin-bottom: 16pt; }
      h2 { font-size: 13pt; margin: 18pt 0 6pt; padding-bottom: 4pt; border-bottom: 1px solid #d5dbe4; }
      .nums { display: flex; gap: 10pt; margin: 6pt 0 4pt; } .num { flex: 1; border: 1px solid #d5dbe4; border-radius: 8pt; padding: 8pt 12pt; }
      .num b { display: block; font-size: 20pt; } .num span { color: #697284; font-size: 10pt; }
      .lead { font-size: 12.5pt; } ul { margin: 0; padding-left: 16pt; } li { margin: 3pt 0; }
      .row { display: grid; grid-template-columns: minmax(90pt, 36%) 1fr; gap: 12pt; padding: 3pt 0; }
      .note { margin-top: 20pt; color: #697284; font-size: 9.5pt; }`;
    d.head.appendChild(st);
    const add = (tag, text, cls) => { const e = d.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; d.body.appendChild(e); return e; };
    const rate = data.total ? Math.round((data.answered / data.total) * 100) : 0;
    add("h1", "학생 이해 피드백 리포트");
    add("div", `${meta.title} · ${new Date().toLocaleDateString("ko-KR")}${data.synthetic ? " · 가상 데이터 포함" : ""}`, "sub");
    const nums = add("div", null, "nums");
    [[`${data.total}건`, "질문"], [`${rate}%`, "강의에서 답한 비율"], [`${meta.forwarded}건`, "Q&A에 남긴 질문"]].forEach(([n, l]) => { const c = d.createElement("div"); c.className = "num"; const b = d.createElement("b"); b.textContent = n; const sp = d.createElement("span"); sp.textContent = l; c.append(b, sp); nums.appendChild(c); });
    add("h2", "요약"); add("p", r.text.summary, "lead");
    const rows = (title, items, fmtRow) => { if (!items.length) return; add("h2", title); items.forEach((it) => { const row = add("div", null, "row"); fmtRow(row, it); }); };
    const items = sugg && sugg.items ? sugg.items.slice(0, 3) : [];
    rows("복습 구간", items, (row, it) => { const b = d.createElement("b"); b.textContent = it.window; const t = d.createElement("span"); t.textContent = `${it.count}건 · ${it.topics.slice(0, 2).join(", ")}${it.pages && it.pages.length ? ` · 슬라이드 ${it.pages.join(", ")}쪽` : ""}`; row.append(b, t); });
    rows("많이 나온 주제", data.clusters.slice(0, 8), (row, c) => { const b = d.createElement("b"); b.textContent = c.label; const t = d.createElement("span"); t.textContent = `${c.size}건 · ${range(c.t_min, c.t_max)}`; row.append(b, t); });
    const bullets = (title, arr) => { if (!arr || !arr.length) return; add("h2", title); const ul = add("ul"); arr.forEach((x) => { const li = d.createElement("li"); li.textContent = x; ul.appendChild(li); }); };
    bullets("수업에서 다룰 것", r.text.prep.concepts);
    bullets("토의 질문", r.text.prep.discussion);
    add("div", "질문 수는 이해 부족의 확정 지표가 아닌 참고 신호입니다.", "note");
    const done = () => { try { f.remove(); } catch (e) { /* 이미 지워짐 */ } };
    f.contentWindow.addEventListener("afterprint", done);
    const go = () => { f.contentWindow.focus(); f.contentWindow.print(); };
    (d.fonts && d.fonts.ready ? d.fonts.ready : Promise.resolve()).then(() => setTimeout(go, 150));          // 글꼴이 준비된 뒤에 연다 (아니면 기본 글꼴로 인쇄된다)
    setTimeout(done, 120000);
  }

  // 이번 주 리포트 한 장: 요약 한두 줄 아래에 라벨과 내용을 표처럼 한 덩어리로 둔다. 「PDF 저장」은 이 카드에서 한다.
  function reportCard(data, sugg, reportPromise, meta) {
    const card = el("section", "card report");
    const head = el("div", "rp-head");
    const acts = el("div", "actions");
    head.append(el("h2", "h2", "이번 주 리포트"), acts);
    const sum = el("p", "lead");
    sum.appendChild(loading(["리포트를 쓰는 중", "숫자를 확인하는 중"], "xs"));
    const rows = el("div", "rp-rows");
    rows.hidden = true;
    card.append(head, sum, rows);
    const row = (title, node) => { const r = el("div", "rp-row"); r.append(el("div", "k", title), node); rows.appendChild(r); };
    reportPromise.then((r) => {
      sum.textContent = r.text.summary;
      const items = sugg && sugg.items ? sugg.items.slice(0, 3) : [];
      if (items.length) {
        const ul = el("ul", "rp-list");
        items.forEach((it) => {
          const li = el("li");
          li.append(el("b", null, it.window), el("span", null, `${it.count}건 · ${it.topics.slice(0, 2).join(", ")}${it.pages && it.pages.length ? ` · 슬라이드 ${it.pages.join(", ")}쪽` : ""}`));
          ul.appendChild(li);
        });
        row("복습 구간", ul);
      }
      const concepts = (r.text.prep.concepts || []).slice(0, 4);
      if (concepts.length) { const box = el("div", "rp-chips"); concepts.forEach((t) => box.appendChild(el("span", "chip", t))); row("수업에서 다룰 것", box); }
      const disc = (r.text.prep.discussion || []).slice(0, 3);
      if (disc.length) row("토의 질문", list(disc));
      rows.hidden = !rows.children.length;
      acts.appendChild(button("PDF 저장", () => printReport(meta, data, sugg, r), "ghost", "download"));
    }).catch(() => { sum.textContent = `질문 ${data.total}건`; });
    return card;
  }

  // Q&A에 남긴 질문은 있을 때만 보인다 (개수는 위의 숫자에 이미 있다)
  function forwardsCard(fw) {
    const card = el("section", "card");
    card.appendChild(el("h2", "h2", "Q&A에 남긴 질문"));
    fw.forEach((f) => {
      const r = el("div", "row");
      r.append(el("div", "row-text", f.text.replace(/^(교수님, )?강의 [^\n]*\n/, "")), el("span", "chip gray", fmt(f.t)));
      card.appendChild(r);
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
    top.append(mascot, el("div", "h1", "학생 이해 피드백"), badge, el("span", "grow"), rvChip, sel);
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
            const grid0 = el("div", "grid");
            grid0.append(chartCard(light), wait);
            body.replaceChildren(tiles(light, fw0.length), grid0);
          }
        }
        const [data, fw, sugg] = await Promise.all([fullP, fwP, suggP]);
        if (mine !== renderToken) return;
        badge.hidden = !data.synthetic;
        const grid = el("div", "grid");
        grid.append(chartCard(data), topicsCard(data, loader, videoId));
        body.replaceChildren(tiles(data, fw.length), grid, reportCard(data, sugg, reportPromise, { title: (sel.selectedOptions[0] || {}).textContent || "", forwarded: fw.length }), ...(fw.length ? [forwardsCard(fw)] : []));
      } catch (e) {
        if (mine !== renderToken) return;
        body.replaceChildren(el("p", "error", String(e && e.message) === "401" ? ERR_AUTH : ERR_LOAD));
      }
    }
    const notReady = () => (videos.find((v) => v.video_id === videoId) || {}).ready === false;
    sel.addEventListener("change", () => { videoId = sel.value; start(); });

    let videos = [];
    try { videos = await loader.videos(); }
    catch (e) { body.replaceChildren(el("p", "error", String(e && e.message) === "401" ? ERR_AUTH : ERR_LOAD)); return; }
    if (!videos.length) { body.replaceChildren(el("p", "empty", "영상이 없어요")); return; }
    videos.forEach((v) => { const o = el("option", null, (v.title || v.video_id) + (v.ready === false ? " · 준비 안 됨" : "")); o.value = v.video_id; sel.appendChild(o); });
    const wanted = (opts && opts.videoId) || (new URLSearchParams(location.search)).get("video_id");
    if (wanted && videos.some((v) => v.video_id === wanted)) sel.value = wanted;
    videoId = sel.value;
    // 강의 내용이 올라가지 않은 영상은 질문도 없다: 서버에 물어 오류를 만들지 않고 알려 준다
    function start() {
      renderToken++;
      if (notReady()) { rvChip.hidden = true; rvBox.replaceChildren(); badge.hidden = true; body.replaceChildren(el("p", "empty", "강의 내용이 아직 준비되지 않았어요")); return; }
      render();
    }
    start();
  }

  window.SnowmateDashboard = { mount };
})();
