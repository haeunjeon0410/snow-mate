// 교수자 대시보드 「학생 이해 피드백」 화면. 독립 페이지(dashboard.html)와 SNOWBOARD 강의 페이지 주입(snowboard.js)이 같이 쓴다.
// 서버가 준 글은 모두 textContent로만 넣는다. 숫자는 서버(코드)가 센 값을 그대로 보여 준다.
// 첫 화면(요약)은 한눈에 보이게: 숫자 세 개, 질문이 몰린 구간 그래프, 많이 나온 주제, 이번 주 정리. 자세한 것은 [상세 보기]에서 본다.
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
  const ERR_AUTH = "접근 코드가 맞지 않습니다.";
  const ERR_LOAD = "불러오지 못했습니다.";
  const SHOW_TOPICS = 5;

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
    if (!data.heatmap.length) { card.appendChild(el("p", "empty", "아직 질문이 없습니다.")); return card; }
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
    const pills = el("div", "pills");
    [...top].sort((a, b) => byStart[b] - byStart[a]).forEach((s) => {
      const p = el("div", "pill");
      p.append(el("b", null, range(s, s + bin)), el("span", null, `${byStart[s]}건`));
      pills.appendChild(p);
    });
    card.append(bars, axis, pills, tip);
    return card;
  }

  function topicsCard(data, openDetail) {
    const card = el("section", "card topics");
    card.appendChild(el("h2", "h2", "많이 나온 주제"));
    if (!data.clusters.length) { card.appendChild(el("p", "empty", "아직 질문이 없습니다.")); return card; }
    const max = Math.max(...data.clusters.map((c) => c.size));
    let dividerShown = false;
    data.clusters.slice(0, SHOW_TOPICS).forEach((c) => {
      if (c.small && !dividerShown && card.querySelector(".trow")) { dividerShown = true; card.appendChild(el("div", "tsmall", "소수 질문")); }
      const row = el("button", "trow");
      row.type = "button";
      row.title = "상세 보기";
      const bar = el("div", "tbar"), fill = el("i");
      fill.style.width = `${Math.max(6, Math.round((c.size / max) * 100))}%`;
      bar.appendChild(fill);
      row.append(el("span", "tname", c.label), bar, el("span", "tcount", `${c.size}건`));
      row.addEventListener("click", () => openDetail(c.label));
      card.appendChild(row);
    });
    return card;
  }

  // 이번 주 정리: 리포트를 따로 누르지 않아도 함께 보인다. 교수님께 지시하지 않고 살펴본 것과 준비해 둔 것을 알려 드리는 말투.
  function summaryCard(data, sugg, reportPromise, openDetail) {
    const card = el("section", "card summary");
    card.appendChild(el("h2", "h2", "이번 주 정리"));
    const lines = el("div", "lines");
    card.appendChild(lines);
    const put = (icon, label, text) => { const r = el("div", "line"); const ic = el("span", "line-icon"); ic.appendChild(SMI(icon, 18)); r.append(ic, el("div", "line-body")); r.lastChild.append(el("div", "line-label", label), el("div", "line-text", text)); lines.appendChild(r); return r; };
    const first = sugg && sugg.items && sugg.items[0];
    const placeholder = put("file", "요약", "");
    placeholder.querySelector(".line-text").replaceChildren(loading(["이번 주 질문을 정리하는 중입니다…", "교수님께 드릴 말씀을 고르는 중입니다…"], "xs"));
    if (first) put("pin", "다시 살펴보실 만한 곳", `${first.window} 구간 · ${first.topics.slice(0, 2).join(", ")}${first.pages && first.pages.length ? ` (슬라이드 ${first.pages.join(", ")}쪽)` : ""}`);
    const prep = put("bulb", "수업에 참고하실 점", "");
    prep.hidden = true;
    const act = el("div", "actions");
    const detail = button("상세 보기", () => openDetail(null), "primary");
    act.append(detail);
    card.appendChild(act);
    reportPromise.then((r) => {
      placeholder.querySelector(".line-text").textContent = r.text.summary;
      const hint = (r.text.prep.concepts || []).slice(0, 3).join(", ");
      if (hint) { prep.querySelector(".line-text").textContent = `${hint} 부분을 다루실 때 참고하실 수 있습니다.`; prep.hidden = false; }
    }).catch(() => { placeholder.querySelector(".line-text").textContent = `질문 ${data.total}건을 주제별로 정리했습니다.`; });
    return card;
  }

  // ---------- 상세 보기 ----------
  function supplementView(d) {
    const box = el("div", "draft");
    if (!d.ok) { box.appendChild(el("p", "error", "초안을 만들지 못했습니다.")); return box; }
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

  function detailView(data, fw, reportPromise, loader, videoId, focusLabel, back) {
    const wrap = el("div", "detail");
    const bar = el("div", "detail-bar");
    bar.append(button("요약으로", back, "ghost", "arrow-left"), el("h2", "h2", "상세 보기"));
    wrap.appendChild(bar);

    const topics = el("section", "card");
    topics.appendChild(el("h2", "h2", "주제별 질문"));
    if (!data.clusters.length) topics.appendChild(el("p", "empty", "아직 질문이 없습니다."));
    let focusEl = null;
    data.clusters.forEach((c) => {
      const r = el("div", "topic"), head = el("div", "topic-head");
      head.append(el("span", "row-title", c.label), el("span", "chip", `${c.size}건 · ${Math.round(c.share * 100)}%`), el("span", "chip gray", range(c.t_min, c.t_max)));
      if (c.unanswered) head.appendChild(el("span", "chip warn", `답 못 찾음 ${c.unanswered}`));
      r.append(head, el("div", "quote", c.representative));
      const acts = el("div", "actions"), similar = el("div"), draft = el("div");
      if (c.examples.length > 1) {
        const more = button("비슷한 질문", () => {
          if (similar.firstChild) { similar.replaceChildren(); more.classList.remove("on"); } else { similar.appendChild(list(c.examples)); more.classList.add("on"); }
        }, "ghost");
        acts.appendChild(more);
      }
      const make = button("보충자료 초안", async () => {
        if (draft.firstChild) { draft.replaceChildren(); make.classList.remove("on"); return; }
        make.disabled = true; make.textContent = "만드는 중";
        draft.replaceChildren(loading(["보충자료 초안을 쓰는 중입니다…", "근거가 되는 강의 내용을 살펴보는 중입니다…"], "sm"));
        try { draft.replaceChildren(supplementView(await loader.supplement(videoId, c.label))); make.classList.add("on"); }
        catch (e) { draft.replaceChildren(el("p", "error", "초안을 만들지 못했습니다.")); }
        make.disabled = false; make.textContent = "보충자료 초안";
      }, "ghost");
      acts.appendChild(make);
      r.append(acts, similar, draft);
      topics.appendChild(r);
      if (c.label === focusLabel) focusEl = r;
    });
    wrap.appendChild(topics);

    const fwd = el("section", "card");
    fwd.appendChild(el("h2", "h2", "Q&A에 남긴 질문"));
    if (!fw.length) fwd.appendChild(el("p", "empty", "Q&A에 남긴 질문이 없습니다."));
    fw.forEach((f) => {
      const r = el("div", "row");
      r.append(el("div", "row-text", f.text.replace(/^(교수님, )?강의 [^\n]*\n/, "")), el("span", "chip gray", fmt(f.t)));
      fwd.appendChild(r);
    });
    wrap.appendChild(fwd);

    const rep = el("section", "card report");
    rep.appendChild(el("h2", "h2", "주간 리포트"));
    const body = el("div");
    body.appendChild(loading(["리포트를 쓰는 중입니다…", "숫자를 다시 확인하는 중입니다…"], "sm"));
    rep.appendChild(body);
    reportPromise.then((r) => {
      body.replaceChildren();
      body.append(el("p", "lead", r.text.summary), el("div", "k", "복습 안내에 참고하실 점"), list(r.text.review), el("div", "k", "대면 수업에서 다루실 만한 개념"), list(r.text.prep.concepts), el("div", "k", "토의 질문 후보"), list(r.text.prep.discussion));
      const act = el("div", "actions"), cp = button("복사", () => copyText(r.markdown, cp), "ghost");
      const dl = button(".md 저장", () => {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(new Blob([r.markdown], { type: "text/markdown;charset=utf-8" }));
        a.download = "학생-이해-피드백-리포트.md";
        a.click();
      }, "ghost");
      act.append(cp, dl);
      body.appendChild(act);
    }).catch(() => { body.replaceChildren(el("p", "empty", "리포트를 만들지 못했습니다.")); });
    wrap.appendChild(rep);
    if (focusEl) requestAnimationFrame(() => focusEl.scrollIntoView({ block: "center" }));
    return wrap;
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
    badge.title = "시연용으로 만든 가상 질문이 포함되어 있습니다. 실제 학생의 질문이 아닙니다.";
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
    async function render(focus) {
      const mine = ++renderToken;                                     // 영상을 빠르게 바꿨을 때 늦게 온 이전 영상의 결과가 덮어쓰지 않게
      loadReviews();
      body.replaceChildren(loading(["학생들의 질문을 불러오고 있습니다…", "질문이 어느 구간에 몰렸는지 살펴보는 중입니다…"], "lg"));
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
            wait.append(el("h2", "h2", "많이 나온 주제"), loading(["질문을 읽고 있습니다…", "비슷한 질문끼리 묶는 중입니다…", "주제 이름을 붙이는 중입니다…"], "sm"));
            const grid0 = el("div", "grid");
            grid0.append(chartCard(light), wait);
            body.replaceChildren(tiles(light, fw0.length), grid0);
          }
        }
        const [data, fw, sugg] = await Promise.all([fullP, fwP, suggP]);
        if (mine !== renderToken) return;
        badge.hidden = !data.synthetic;
        const showMain = () => {
          const grid = el("div", "grid");
          grid.append(chartCard(data), topicsCard(data, showDetail));
          body.replaceChildren(tiles(data, fw.length), grid, summaryCard(data, sugg, reportPromise, showDetail));
        };
        const showDetail = (label) => { body.replaceChildren(detailView(data, fw, reportPromise, loader, videoId, label, showMain)); dash.scrollIntoView({ block: "start" }); };
        if (focus === "detail") showDetail(null); else showMain();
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
    if (!videos.length) { body.replaceChildren(el("p", "empty", "강의 내용이 준비된 영상이 없습니다.")); return; }
    videos.forEach((v) => { const o = el("option", null, (v.title || v.video_id) + (v.ready === false ? " · 준비 안 됨" : "")); o.value = v.video_id; sel.appendChild(o); });
    const wanted = (opts && opts.videoId) || (new URLSearchParams(location.search)).get("video_id");
    if (wanted && videos.some((v) => v.video_id === wanted)) sel.value = wanted;
    videoId = sel.value;
    // 강의 내용이 올라가지 않은 영상은 질문도 없다: 서버에 물어 오류를 만들지 않고 알려 준다
    function start() {
      renderToken++;
      if (notReady()) { rvChip.hidden = true; rvBox.replaceChildren(); badge.hidden = true; body.replaceChildren(el("p", "empty", "아직 강의 내용이 준비되지 않은 영상입니다.")); return; }
      render();
    }
    start();
  }

  window.SnowmateDashboard = { mount };
})();
