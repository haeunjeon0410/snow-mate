// 교수자 대시보드 「학생 이해 피드백」 화면. 독립 페이지(dashboard.html)와 SNOWBOARD 강의 페이지 주입(snowboard.js)이 같이 쓴다.
// 서버가 준 글은 모두 textContent로만 넣는다. 숫자는 서버(코드)가 센 값을 그대로 보여 준다.
(() => {
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const pad = (n) => String(n).padStart(2, "0");
  const fmt = (sec) => { const s = Math.round(sec), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`; };
  const range = (a, b) => `${fmt(a)} ~ ${fmt(b)}`;

  // 글꼴(@font-face)은 shadow DOM 안에서는 등록되지 않아서 문서 쪽에 한 번 넣는다.
  function ensureFont(base) {
    if (document.getElementById("snowmate-font")) return;
    const st = document.createElement("style");
    st.id = "snowmate-font";
    st.textContent = [[400, "Regular"], [600, "SemiBold"], [700, "Bold"]].map(([w, n]) =>
      `@font-face{font-family:"Pretendard";font-weight:${w};font-display:swap;src:url("${base}fonts/Pretendard-${n}.woff2") format("woff2")}`).join("");
    document.head.appendChild(st);
  }

  function card(label, num, unit) {
    const c = el("div", "card");
    c.append(el("div", "stat-label", label));
    const n = el("div", "stat-num", String(num));
    if (unit) n.appendChild(el("small", null, unit));
    c.appendChild(n);
    return c;
  }

  function heatmap(data) {
    const sec = el("section", "section");
    sec.append(el("div", "h2", "질문이 몰린 구간"), el("div", "note", "질문이 많다고 이해가 부족하다는 뜻은 아니에요. 다시 살펴볼 만한 구간을 알려 주는 신호예요."));
    if (!data.heatmap.length) { sec.appendChild(el("div", "empty", "아직 질문이 없어요.")); return sec; }
    const bin = data.bin_sec, byStart = Object.fromEntries(data.heatmap.map((b) => [b.start, b.count]));
    const last = data.heatmap[data.heatmap.length - 1].start, max = Math.max(...data.heatmap.map((b) => b.count));
    const top = [...data.heatmap].sort((a, b) => b.count - a.count).slice(0, 3).map((b) => b.start);
    const chips = el("div", "chips");
    top.forEach((s) => chips.appendChild(el("span", "chip", `${range(s, s + bin)} · ${byStart[s]}건`)));
    const bars = el("div", "heat");
    for (let s = 0; s <= last; s += bin) {
      const n = byStart[s] || 0, b = el("div", "bar" + (top.includes(s) ? " hot" : n ? " on" : ""));
      b.style.height = n ? `${Math.max(6, Math.round((n / max) * 100))}%` : "2px";
      b.title = `${range(s, s + bin)} · ${n}건`;
      bars.appendChild(b);
    }
    const axis = el("div", "axis");
    [0, 0.25, 0.5, 0.75, 1].forEach((f) => axis.appendChild(el("span", null, fmt((last + bin) * f))));
    sec.append(chips, bars, axis);
    return sec;
  }

  function groups(data) {
    const sec = el("section", "section");
    sec.append(el("div", "h2", "자주 나온 질문 주제"), el("div", "note", "비슷한 질문을 주제별로 묶었어요. 건수는 코드가 세고, 주제 이름은 AI가 붙였어요."));
    if (!data.clusters.length) sec.appendChild(el("div", "empty", "같은 주제의 질문이 3건 이상 모이면 여기에 나타나요."));
    data.clusters.forEach((c) => {
      const g = el("div", "group"), head = el("div", "group-head");
      head.append(el("span", "group-name", c.label), el("span", "chip", `${c.size}건 · ${Math.round(c.share * 100)}%`),
        el("span", "chip gray", range(c.t_min, c.t_max)));
      if (c.unanswered) head.appendChild(el("span", "chip warn", `강의에서 답을 못 찾음 ${c.unanswered}건`));
      const meter = el("div", "meter"), fill = el("i");
      fill.style.width = `${Math.max(3, Math.round(c.share * 100))}%`;
      meter.appendChild(fill);
      g.append(head, meter, el("div", "quote", c.representative));
      if (c.examples.length > 1) {
        const d = el("details", "more");
        d.appendChild(el("summary", null, "비슷한 질문 보기"));
        const ul = el("ul");
        ul.style.margin = "6px 0 0"; ul.style.paddingLeft = "18px";
        c.examples.forEach((t) => ul.appendChild(el("li", null, t)));
        d.appendChild(ul);
        g.appendChild(d);
      }
      sec.appendChild(g);
    });
    if (data.hidden.questions) sec.appendChild(el("div", "foot", `3건 미만인 주제 ${data.hidden.clusters}개(질문 ${data.hidden.questions}건)는 개인이 드러나지 않게 숨겼어요.`));
    return sec;
  }

  function forwards(items) {
    const sec = el("section", "section");
    sec.append(el("div", "h2", "교수님께 전달된 질문"), el("div", "note", "학생이 직접 확인하고 보낸 질문이에요. 이름과 학번은 저장하지 않았어요."));
    if (!items.length) sec.appendChild(el("div", "empty", "아직 전달된 질문이 없어요."));
    items.forEach((f) => {
      const row = el("div", "fwd");
      row.append(el("span", "chip gray", fmt(f.t)), el("div", "text", f.text.replace(/^교수님, 강의 [^\n]*\n/, "")));
      sec.appendChild(row);
    });
    return sec;
  }

  // ---- 주간 리포트 · 개선 제안 · 보충자료 (T44~T47) ----
  const copyText = (text, btn) => navigator.clipboard.writeText(text).then(() => { btn.textContent = "복사했어요"; }).catch(() => { btn.textContent = "복사하지 못했어요"; });
  const button = (label, onclick, primary) => { const b = el("button", "btn" + (primary ? " primary" : ""), label); b.type = "button"; b.addEventListener("click", onclick); return b; };
  const list = (items) => { const ul = el("ul", "plain"); items.forEach((t) => ul.appendChild(el("li", null, t))); return ul; };

  function reportView(r) {
    const wrap = el("div"), n = r.numbers;
    const head = el("section", "section");
    head.append(el("div", "h2", "주간 리포트"), el("div", "note", r.note));
    head.appendChild(el("p", "lead", r.text.summary));
    const act = el("div", "chips");
    const cp = button("리포트 복사", () => copyText(r.markdown, cp));
    const dl = button("내려받기 (.md)", () => {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([r.markdown], { type: "text/markdown;charset=utf-8" }));
      a.download = "학생-이해-피드백-리포트.md";
      a.click();
    });
    act.append(cp, dl);
    if (r.text_source === "template") act.appendChild(el("span", "chip gray", "AI 문장 대신 기본 문장을 썼어요"));
    head.appendChild(act);
    const rep = el("section", "section");
    rep.appendChild(el("div", "h2", "반복해서 나온 질문"));
    n["주제"].forEach((t, i) => {
      const row = el("div", "group");
      const h = el("div", "group-head");
      h.append(el("span", "group-name", t["이름"]), el("span", "chip", `${t["건수"]}건 · ${t["비율(%)"]}%`), el("span", "chip gray", t["구간"]));
      row.append(h, el("div", "quote", t["대표 질문"]));
      if (r.text.repeated[i]) row.appendChild(el("div", "note", r.text.repeated[i]));
      rep.appendChild(row);
    });
    if (!n["주제"].length) rep.appendChild(el("div", "empty", "같은 주제의 질문이 3건 이상 모이면 여기에 나타나요."));
    const rv = el("section", "section");
    rv.append(el("div", "h2", "복습 안내 추천"), list(r.text.review));
    const prep = el("section", "section");
    prep.append(el("div", "h2", "대면 수업 준비"), el("div", "note", "집계에서 뽑은 개념과 토의 질문 초안이에요."), el("div", "stat-label", "짚을 개념"), list(r.text.prep.concepts),
      el("div", "stat-label", "토의 질문"), list(r.text.prep.discussion));
    wrap.append(head, rep, rv, prep);
    return wrap;
  }

  function suggestionsView(d) {
    const sec = el("section", "section");
    sec.append(el("div", "h2", "개선 제안"), el("div", "note", d.note));
    if (!d.items.length) sec.appendChild(el("div", "empty", "질문이 쌓이면 보충 설명을 권장하는 구간이 여기에 나타나요."));
    d.items.forEach((it) => {
      const row = el("div", "group"), h = el("div", "group-head");
      h.append(el("span", "chip", `${it.window} · ${it.count}건`));
      it.pages.forEach((p) => h.appendChild(el("span", "chip gray", `${p}쪽`)));
      row.append(h, el("div", "lead", it.sentence));
      sec.appendChild(row);
    });
    return sec;
  }

  function supplementView(d) {
    const wrap = el("div"), sec = el("section", "section");
    sec.append(el("div", "h2", `보충자료 초안 · ${d.label}`), el("div", "note", d.notice));
    if (!d.ok) { sec.appendChild(el("div", "error", "초안을 만들지 못했어요. 잠시 뒤에 다시 눌러 주세요.")); wrap.appendChild(sec); return wrap; }
    [["개념 요약", d.draft.concept], ["쉬운 설명", d.draft.easy], ["예시", d.draft.example]].forEach(([t, x]) => { sec.append(el("div", "stat-label", t), el("p", "lead", x)); });
    sec.append(el("div", "stat-label", "자주 헷갈리는 점"), list(d.draft.confusing));
    const text = [`# 보충자료 초안: ${d.label}`, "", "## 개념 요약", d.draft.concept, "", "## 쉬운 설명", d.draft.easy, "", "## 예시", d.draft.example, "", "## 자주 헷갈리는 점",
      ...d.draft.confusing.map((x) => `- ${x}`), "", `_${d.notice}_`].join("\n");
    const cp = button("초안 복사", () => copyText(text, cp));
    sec.appendChild(cp);
    const src = el("section", "section");
    src.append(el("div", "h2", "근거로 쓴 강의 내용"), el("div", "note", "초안은 아래 내용에서만 만들었어요."));
    d.evidence.forEach((e) => { const row = el("div", "fwd"); row.append(el("span", "chip gray", e.label), el("div", "text", e.text)); src.appendChild(row); });
    wrap.append(sec, src);
    return wrap;
  }

  // root: 그릴 곳(ShadowRoot 또는 요소). loader: {videos(), insights(id), forwards(id), report(id), suggestions(id), supplement(id, label)} 각각 Promise.
  // opts: {assetBase: 화면 코드·글꼴·이미지가 있는 주소(끝에 /)}
  async function mount(root, loader, opts) {
    const base = (opts && opts.assetBase) || "/ext/";
    ensureFont(base);
    const wrap = el("div", "dash-root"), dash = el("div", "dash");
    wrap.appendChild(dash);
    root.appendChild(wrap);
    let videoId = null, tab = "overview", topic = null, overview = null;

    const TABS = [["overview", "현황"], ["report", "주간 리포트"], ["suggest", "개선 제안"], ["supplement", "보충자료"]];
    const tabbar = el("div", "tabs");
    TABS.forEach(([k, label]) => { const b = el("button", "tab", label); b.type = "button"; b.dataset.k = k; b.addEventListener("click", () => { tab = k; render(); }); tabbar.appendChild(b); });

    async function render() {
      tabbar.querySelectorAll(".tab").forEach((b) => b.classList.toggle("on", b.dataset.k === tab));
      body.replaceChildren(el("div", "empty", "불러오는 중…"));
      try {
        if (tab === "overview") {
          const [data, fw] = await Promise.all([loader.insights(videoId), loader.forwards(videoId)]);
          overview = data;
          badge.hidden = !data.synthetic;
          const cards = el("div", "cards");
          cards.append(card("받은 질문", data.total, "건"), card("강의에서 답을 찾은 질문", data.answered, "건"),
            card("답을 못 찾은 질문", data.insufficient, "건"), card("교수님께 전달된 질문", fw.length, "건"));
          const g = groups(data);
          g.querySelectorAll(".group").forEach((row, i) => {                  // 주제마다 보충자료 초안으로 가는 버튼
            const c = data.clusters[i];
            if (!c) return;
            row.appendChild(button("보충자료 초안 만들기", () => { topic = c.label; tab = "supplement"; render(); }));
          });
          body.replaceChildren(cards, heatmap(data), g, forwards(fw));
        } else if (tab === "report") {
          body.replaceChildren(reportView(await loader.report(videoId)));
        } else if (tab === "suggest") {
          body.replaceChildren(suggestionsView(await loader.suggestions(videoId)));
        } else {
          if (!overview || overview.video_id !== videoId) overview = await loader.insights(videoId);
          const sec = el("section", "section"), row = el("div", "chips"), pick = el("select", "select");
          sec.append(el("div", "h2", "보충자료 초안"), el("div", "note", "자주 나온 질문 주제를 고르면 강의 내용을 근거로 초안을 만들어요. 교수자가 검토하고 고쳐서 쓰는 초안이에요."));
          overview.clusters.forEach((c) => { const o = el("option", null, `${c.label} (${c.size}건)`); o.value = c.label; pick.appendChild(o); });
          if (!overview.clusters.length) { sec.appendChild(el("div", "empty", "같은 주제의 질문이 3건 이상 모이면 고를 수 있어요.")); body.replaceChildren(sec); return; }
          if (topic && overview.clusters.some((c) => c.label === topic)) pick.value = topic;
          const result = el("div");
          const make = button("초안 만들기", async () => {
            make.disabled = true; make.textContent = "만드는 중…"; result.replaceChildren();
            try { result.replaceChildren(supplementView(await loader.supplement(videoId, pick.value))); }
            catch (e) { result.replaceChildren(el("div", "error", "초안을 만들지 못했어요. 잠시 뒤에 다시 눌러 주세요.")); }
            make.disabled = false; make.textContent = "다시 만들기";
          }, true);
          row.append(pick, make);
          sec.appendChild(row);
          body.replaceChildren(sec, result);
          if (topic) { make.click(); topic = null; }
        }
      } catch (e) {
        body.replaceChildren(el("div", "error", String(e && e.message) === "401" ? "접근 코드가 맞지 않아요. 확장 프로그램 설정에서 코드를 다시 넣어 주세요." : "데이터를 불러오지 못했어요. 서버가 켜져 있는지 확인해 주세요."));
      }
    }

    const top = el("div", "top");
    const mascot = el("img");
    mascot.src = `${base}img/mascot.png`; mascot.alt = ""; mascot.width = 40; mascot.height = 36;
    const titles = el("div", "titles");
    titles.append(el("div", "h1", "학생 이해 피드백"), el("div", "sub", "강의 영상에서 학생들이 막힌 곳을 한눈에 봐요"));
    const badge = el("span", "badge", "가상 질문 데이터");
    badge.hidden = true;
    badge.title = "시연을 위해 만든 가상 질문이 포함되어 있어요. 실제 학생의 질문이 아니에요.";
    const sel = el("select", "select");
    sel.setAttribute("aria-label", "영상 선택");
    top.append(mascot, titles, badge, sel);
    const body = el("div");
    dash.append(top, tabbar, body);
    sel.addEventListener("change", () => { videoId = sel.value; overview = null; render(); });

    let videos = [];
    try { videos = await loader.videos(); } catch (e) { /* 아래에서 안내 */ }
    if (!videos.length) { body.replaceChildren(el("div", "error", "아직 강의 내용이 준비된 영상이 없어요.")); return; }
    videos.forEach((v) => { const o = el("option", null, `${v.title || v.video_id} (${v.questions}건)`); o.value = v.video_id; sel.appendChild(o); });
    const wanted = (opts && opts.videoId) || (new URLSearchParams(location.search)).get("video_id");
    if (wanted && videos.some((v) => v.video_id === wanted)) sel.value = wanted;
    videoId = sel.value;
    render();
  }

  window.SnowmateDashboard = { mount };
})();
