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

  const copyText = (text, btn) => navigator.clipboard.writeText(text).then(() => { btn.textContent = "복사됨"; }).catch(() => { btn.textContent = "복사 실패"; });
  const button = (label, onclick, kind) => { const b = el("button", "btn" + (kind ? " " + kind : ""), label); b.type = "button"; b.addEventListener("click", onclick); return b; };
  const list = (items) => { const ul = el("ul", "plain"); items.forEach((t) => ul.appendChild(el("li", null, t))); return ul; };
  const section = (title) => { const s = el("section", "section"); s.appendChild(el("h2", "h2", title)); return s; };
  const ERR_AUTH = "접근 코드가 맞지 않습니다. 확장 프로그램 팝업에서 코드를 다시 입력해 주세요.";
  const ERR_LOAD = "데이터를 불러오지 못했습니다. 서버 연결을 확인해 주세요.";

  // 요약: 카드 하나 안에 숫자 네 개
  function summary(data, forwarded) {
    const c = el("div", "summary");
    [["질문", data.total], ["답을 찾음", data.answered], ["답을 못 찾음", data.insufficient], ["교수님께 전달", forwarded]].forEach(([label, n], i) => {
      const cell = el("div", "stat" + (i === 0 ? " main" : ""));
      cell.append(el("div", "stat-num", String(n)), el("div", "stat-label", label));
      c.appendChild(cell);
    });
    return c;
  }

  // 질문이 몰린 구간: 막대 그래프와 구간별 제안을 한 곳에 둔다
  function windows(data, sugg) {
    const sec = section("질문이 몰린 구간");
    if (!data.heatmap.length) { sec.appendChild(el("p", "empty", "아직 질문이 없습니다.")); return sec; }
    const bin = data.bin_sec, byStart = Object.fromEntries(data.heatmap.map((b) => [b.start, b.count]));
    const last = data.heatmap[data.heatmap.length - 1].start, max = Math.max(...data.heatmap.map((b) => b.count));
    const top = [...data.heatmap].sort((a, b) => b.count - a.count).slice(0, 3).map((b) => b.start);
    const bars = el("div", "heat");
    for (let s = 0; s <= last; s += bin) {
      const n = byStart[s] || 0, b = el("div", "bar" + (top.includes(s) ? " hot" : n ? " on" : ""));
      b.style.height = n ? `${Math.max(6, Math.round((n / max) * 100))}%` : "2px";
      b.title = `${range(s, s + bin)} · ${n}건`;
      bars.appendChild(b);
    }
    const axis = el("div", "axis");
    [0, 0.5, 1].forEach((f) => axis.appendChild(el("span", null, fmt((last + bin) * f))));
    sec.append(bars, axis);
    const rows = el("div", "rows");
    if (sugg && sugg.items && sugg.items.length) {
      sugg.items.forEach((it) => {
        const r = el("div", "row"), l = el("div", "row-main"), side = el("div", "row-side");
        l.append(el("div", "row-title", it.window), el("div", "row-text", (it.topics || []).join(" · ")));
        side.appendChild(el("span", "chip", `${it.count}건`));
        if (it.pages && it.pages.length) side.appendChild(el("span", "chip gray", `슬라이드 ${it.pages.join(", ")}쪽`));
        r.append(l, side);
        rows.appendChild(r);
      });
    } else {
      top.forEach((s) => {
        const r = el("div", "row"), side = el("div", "row-side");
        side.appendChild(el("span", "chip", `${byStart[s]}건`));
        r.append(el("div", "row-title", range(s, s + bin)), side);
        rows.appendChild(r);
      });
    }
    sec.append(rows, el("p", "foot", "질문이 많다고 이해가 부족한 것은 아닙니다. 다시 볼 구간을 정하는 참고 자료입니다."));
    return sec;
  }

  function supplementView(d) {
    const box = el("div", "draft");
    if (!d.ok) { box.appendChild(el("p", "error", "초안을 만들지 못했습니다. 다시 시도해 주세요.")); return box; }
    [["개념 요약", d.draft.concept], ["쉬운 설명", d.draft.easy], ["예시", d.draft.example]].forEach(([t, x]) => box.append(el("div", "k", t), el("p", null, x)));
    box.append(el("div", "k", "자주 헷갈리는 점"), list(d.draft.confusing));
    const text = [`# 보충자료 초안: ${d.label}`, "", "## 개념 요약", d.draft.concept, "", "## 쉬운 설명", d.draft.easy, "", "## 예시", d.draft.example, "", "## 자주 헷갈리는 점",
      ...d.draft.confusing.map((x) => `- ${x}`), "", `_${d.notice}_`].join("\n");
    const act = el("div", "actions"), cp = button("복사", () => copyText(text, cp));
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

  function topics(data, loader, videoId) {
    const sec = section("주제별 질문");
    if (!data.clusters.length) sec.appendChild(el("p", "empty", "같은 주제의 질문이 3건 이상 모이면 표시됩니다."));
    const rows = el("div", "rows"), SHOW = 5;
    data.clusters.forEach((c, idx) => {
      const r = el("div", "topic" + (idx >= SHOW ? " extra" : "")), head = el("div", "topic-head");
      head.append(el("span", "row-title", c.label), el("span", "chip", `${c.size}건 · ${Math.round(c.share * 100)}%`), el("span", "chip gray", range(c.t_min, c.t_max)));
      if (c.unanswered) head.appendChild(el("span", "chip warn", `답 못 찾음 ${c.unanswered}`));
      const meter = el("div", "meter"), fill = el("i");
      fill.style.width = `${Math.max(3, Math.round(c.share * 100))}%`;
      meter.appendChild(fill);
      r.append(head, meter, el("div", "quote", c.representative));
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
        try { draft.replaceChildren(supplementView(await loader.supplement(videoId, c.label))); make.classList.add("on"); }
        catch (e) { draft.replaceChildren(el("p", "error", "초안을 만들지 못했습니다. 다시 시도해 주세요.")); }
        make.disabled = false; make.textContent = "보충자료 초안";
      }, "ghost");
      acts.appendChild(make);
      r.append(acts, similar, draft);
      rows.appendChild(r);
    });
    sec.appendChild(rows);
    if (data.clusters.length > SHOW) {
      rows.classList.add("folded");
      const more = button(`나머지 ${data.clusters.length - SHOW}개 보기`, () => { const f = rows.classList.toggle("folded"); more.textContent = f ? `나머지 ${data.clusters.length - SHOW}개 보기` : "접기"; }, "ghost");
      sec.appendChild(more);
    }
    if (data.hidden.questions) sec.appendChild(el("p", "foot", `3건 미만인 주제 ${data.hidden.clusters}개(${data.hidden.questions}건)는 숨겼습니다.`));
    return sec;
  }

  function forwardsView(items) {
    const sec = section("교수님께 전달된 질문"), rows = el("div", "rows");
    items.forEach((f) => {
      const r = el("div", "row"), main = el("div", "row-main"), side = el("div", "row-side");
      main.appendChild(el("div", "row-text", f.text.replace(/^교수님, 강의 [^\n]*\n/, "")));
      side.appendChild(el("span", "chip gray", fmt(f.t)));
      r.append(main, side);
      rows.appendChild(r);
    });
    sec.appendChild(rows);
    return sec;
  }

  // 주간 리포트: 요약, 복습 안내, 대면 수업 준비 (주제별 질문은 위 목록과 겹치므로 복사본에만 넣는다)
  function reportView(r) {
    const sec = section("주간 리포트");
    sec.classList.add("report");
    sec.appendChild(el("p", "lead", r.text.summary));
    sec.append(el("div", "k", "복습 안내"), list(r.text.review), el("div", "k", "대면 수업에서 짚을 개념"), list(r.text.prep.concepts), el("div", "k", "토의 질문"), list(r.text.prep.discussion));
    const act = el("div", "actions"), cp = button("복사", () => copyText(r.markdown, cp));
    const dl = button(".md 저장", () => {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([r.markdown], { type: "text/markdown;charset=utf-8" }));
      a.download = "학생-이해-피드백-리포트.md";
      a.click();
    });
    act.append(cp, dl);
    if (r.text_source === "template") act.appendChild(el("span", "foot", "AI 문장 대신 기본 문장을 사용했습니다."));
    sec.appendChild(act);
    return sec;
  }

  // root: 그릴 곳(ShadowRoot 또는 요소). loader: {videos(), insights(id), forwards(id), report(id), suggestions(id), supplement(id, label)} 각각 Promise.
  // opts: {assetBase: 화면 코드·글꼴·이미지가 있는 주소(끝에 /)}
  async function mount(root, loader, opts) {
    const base = (opts && opts.assetBase) || "/ext/";
    ensureFont(base);
    const wrap = el("div", "dash-root"), dash = el("div", "dash");
    wrap.appendChild(dash);
    root.appendChild(wrap);
    let videoId = null, reportSec = null;

    const top = el("header", "top");
    const mascot = el("img");
    mascot.src = `${base}img/mascot-prof.png`; mascot.alt = ""; mascot.width = 40; mascot.height = 37;
    const badge = el("span", "badge", "가상 데이터");
    badge.hidden = true;
    badge.title = "시연용으로 만든 가상 질문이 포함되어 있습니다. 실제 학생의 질문이 아닙니다.";
    const sel = el("select", "select");
    sel.setAttribute("aria-label", "영상 선택");
    const reportBtn = button("주간 리포트", () => toggleReport(), "primary");
    top.append(mascot, el("div", "h1", "학생 이해 피드백"), badge, el("span", "grow"), sel, reportBtn);
    const body = el("div", "body");
    dash.append(top, body);

    async function toggleReport() {
      if (reportSec) { reportSec.remove(); reportSec = null; reportBtn.classList.remove("on"); return; }
      reportBtn.disabled = true; reportBtn.textContent = "만드는 중";
      try {
        reportSec = reportView(await loader.report(videoId));
        const first = body.querySelector(".summary");
        if (first) first.after(reportSec); else body.prepend(reportSec);
        reportBtn.classList.add("on");
      } catch (e) { body.prepend(el("p", "error", "리포트를 만들지 못했습니다. 다시 시도해 주세요.")); }
      reportBtn.disabled = false; reportBtn.textContent = "주간 리포트";
    }

    async function render() {
      reportSec = null; reportBtn.classList.remove("on");
      body.replaceChildren(el("p", "empty", "불러오는 중"));
      try {
        const [data, fw, sugg] = await Promise.all([loader.insights(videoId), loader.forwards(videoId), loader.suggestions(videoId).catch(() => null)]);
        badge.hidden = !data.synthetic;
        const parts = [summary(data, fw.length), windows(data, sugg), topics(data, loader, videoId)];
        if (fw.length) parts.push(forwardsView(fw));
        body.replaceChildren(...parts);
      } catch (e) {
        body.replaceChildren(el("p", "error", String(e && e.message) === "401" ? ERR_AUTH : ERR_LOAD));
      }
    }
    sel.addEventListener("change", () => { videoId = sel.value; render(); });

    let videos = [];
    try { videos = await loader.videos(); }
    catch (e) { body.replaceChildren(el("p", "error", String(e && e.message) === "401" ? ERR_AUTH : ERR_LOAD)); return; }
    if (!videos.length) { body.replaceChildren(el("p", "empty", "강의 내용이 준비된 영상이 없습니다.")); return; }
    videos.forEach((v) => { const o = el("option", null, v.title || v.video_id); o.value = v.video_id; sel.appendChild(o); });
    const wanted = (opts && opts.videoId) || (new URLSearchParams(location.search)).get("video_id");
    if (wanted && videos.some((v) => v.video_id === wanted)) sel.value = wanted;
    videoId = sel.value;
    render();
  }

  window.SnowmateDashboard = { mount };
})();
