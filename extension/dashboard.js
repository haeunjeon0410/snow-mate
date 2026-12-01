// 교수자 대시보드 「학생 질문 리포트」 화면. 독립 페이지(dashboard.html)와 SNOWBOARD 강의 페이지 주입(snowboard.js)이 같이 쓴다.
// 서버가 준 글은 모두 textContent로만 넣는다. 숫자는 서버(코드)가 센 값을 그대로 보여 준다.
// 한 화면에 한 번씩만: 숫자 세 칸(카드 하나), 질문이 몰린 구간 그래프(전체 너비), 많이 나온 주제(목록 + 상세). 이번 주 리포트는 위의 「리포트」 단추를 눌렀을 때 만든다. 무엇을 눌러도 배치는 바뀌지 않고.
(() => {
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const pad = (n) => String(n).padStart(2, "0");
  const ticks = (span) => { const step = [60, 120, 300, 600, 900, 1200, 1800, 3600, 7200].find((s) => span / s <= 5) || 7200, out = []; for (let t = 0; t < span - step * 0.35; t += step) out.push(t); return out; };          // 눈금은 딱 떨어지는 시간에 많아야 6개 (끝에 너무 붙는 것은 뺀다)
  const fmt = (sec) => { const s = Math.round(sec), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`; };
  const range = (a, b) => `${fmt(a)}~${fmt(b)}`;
  const richInto = (node, text, doc = document) => {                            // 「**핵심**」을 굵게: 글은 textContent로만 넣는다
    String(text || "").split(/\*\*(.+?)\*\*/).forEach((part, i) => { if (!part) return; if (i % 2) { const b = doc.createElement("b"); b.textContent = part; node.appendChild(b); } else node.appendChild(doc.createTextNode(part)); });
    return node;
  };
  // 리포트에 보이는 영상 이름: 「(출석 X, 복습용)」 같은 괄호 안내와 「: 화면 안나오고 소리만 나와요」 같은 공지성 꼬리는 뺀다 (저장된 이름은 그대로, 화면에서만)
  const cleanTitle = (t) => {
    let x = String(t || "").replace(/\s*\([^)]*(출석|복습|참고|보강)[^)]*\)/g, "");
    x = x.replace(/\s*:\s*([^:]*)$/, (m, tail) => (/나와요|안\s*나오|소리만|오류|공지|주의|확인\s*바/.test(tail) ? "" : `: ${tail.trim()}`));
    return x.replace(/\s+/g, " ").trim() || String(t || "");
  };

  // 글꼴(@font-face)은 shadow DOM 안에서는 등록되지 않아서 문서 쪽에 한 번 넣는다.
  function ensureFont(base) {
    if (document.getElementById("snowmate-font")) return;
    const st = document.createElement("style");
    st.id = "snowmate-font";
    st.textContent = [[400, "Regular"], [600, "SemiBold"], [700, "Bold"]].map(([w, n]) =>
      `@font-face{font-family:"Pretendard";font-weight:${w};font-display:swap;src:url("${base}fonts/Pretendard-${n}.woff2") format("woff2")}`).join("");
    document.head.appendChild(st);
  }

  // 아이콘만 있는 단추: 이름은 마우스를 올리면 보이고 화면 읽기에도 들린다 (보충 자료 시트 아래 줄, 피드백 3차)
  const named = (b) => { const name = b.textContent.trim(); b.title = name; b.setAttribute("aria-label", name); b.classList.add("named"); return b; };          // 아이콘 옆에 이름을 둔 단추 (보충 자료 시트 아래 줄)
  const iconOnly = (b) => { const name = b.textContent.trim(); [...b.childNodes].forEach((n) => { if (n.nodeType === 3) n.remove(); }); b.title = name; b.setAttribute("aria-label", name); b.classList.add("icon-only"); return b; };
  const button = (label, onclick, kind, icon) => { const b = el("button", "btn" + (kind ? " " + kind : ""), label); if (icon) b.prepend(SMI(icon, 16)); b.type = "button"; b.addEventListener("click", onclick); return b; };
  const list = (items) => { const ul = el("ul", "plain"); items.forEach((t) => ul.appendChild(el("li", null, t))); return ul; };
  const ERR_AUTH = "접근 코드가 맞지 않습니다";
  const ERR_LOAD = "불러오지 못했습니다";
  const failed = (e, retry) => {                                                   // 못 불러왔을 때: 접근 코드 문제가 아니면 마스코트와 「다시 시도」 (빨간 상자 한 줄만 남던 것)
    if (String(e && e.message) === "401") return el("p", "error", ERR_AUTH);
    const b = blank(ERR_LOAD, "mascot-prof-sad.png");
    if (retry) b.appendChild(button("다시 시도", retry, "ghost", null));
    return b;
  };
  const blank = (text, face = "mascot-prof.png") => { const b = el("div", "blank"); const im = el("img", "blank-face"); im.src = `${ASSET}img/${face}`; im.alt = ""; b.append(im, el("p", "empty", text)); return b; };
  
  // ---------- 첫 화면 ----------
  // 기다리는 동안 마스코트가 통통 튀며 하는 일을 말해 준다 (같은 기다림도 덜 길게 느껴지게). 문장은 2초마다 바뀌고, 이 요소가 화면에서 사라지면 멈춘다.
  let ASSET = "/ext/";
  // sketch: 오래 걸리는 곳에서 기다리는 동안 무엇을 만드는지 그림으로 (피드백 5차, AI 기다림이 지루하다). "paper": 쪽에 줄이 차례로 써진다(보충 자료·학기 총정리), "chart": 막대가 차례로 오른다(리포트)
  function loading(lines, size = "sm", sketch = null, every = 0) {          // every(ms): 단계가 차례로 넘어가고 되돌아가지 않는다 (진행 막대, 마스코트가 움직임). 보충 자료처럼 오래 걸리는 곳
    const box = el("div", `mload ${size}${every ? " steps" : ""}`);
    const img = el("img", "mbob");
    img.alt = ""; img.src = `${ASSET}img/mascot-prof.png`;
    const text = el("span", "mtext", lines[0]);
    if (sketch) {
      const sk = el("div", sketch === "page" ? "msk paper page" : `msk ${sketch}`), stage = el("div", "msk-stage");
      if (sketch === "paper" || sketch === "page") {
        sk.appendChild(el("b", "msk-title"));
        [86, 70, 80, 58, 74].forEach((w, i) => { const l = el("i"); l.style.setProperty("--w", `${w}%`); l.style.animationDelay = `${i * 0.5}s`; sk.appendChild(l); });
      } else {
        [34, 58, 42, 86, 66, 48, 28, 54, 40].forEach((h, i) => { const bar = el("i"); bar.style.setProperty("--h", `${h}%`); bar.style.animationDelay = `${i * 0.12}s`; sk.appendChild(bar); });
      }
      stage.append(sk, img);
      box.classList.add("sketch");
      box.append(stage, text);
    } else box.append(img, text);
    let n = 0;
    if (every) {
      // 진행 막대와 퍼센트: 걸린 시간으로 어림한다 (서버가 진행을 알려 주지 않는다). 예상 시간(단계 수 × every)쯤에 90%, 그 뒤로는 99%까지 천천히 다가가고 끝나면 이 그림째 사라진다
      const bar = el("div", "mprog"), fill = el("i"), lineEls = [...box.querySelectorAll(".msk.paper i")], pct = el("span", "mpct", "0%");
      bar.appendChild(fill); box.append(bar, pct);
      const t0 = Date.now(), expect = every * lines.length;
      const paint = () => {
        const done = Math.min(0.99, 1 - Math.exp(-2.3 * (Date.now() - t0) / expect));
        fill.style.width = `${(done * 100).toFixed(1)}%`;
        pct.textContent = `${Math.floor(done * 100)}%`;
        lineEls.forEach((l, i) => { l.style.width = i < Math.round(done * lineEls.length) ? `var(--w)` : "0"; });
        const k = Math.min(lines.length - 1, Math.floor(((Date.now() - t0) / expect) * lines.length));
        if (k > n) { n = k; text.classList.remove("show"); void text.offsetWidth; text.textContent = lines[n]; text.classList.add("show"); }
      };
      paint();
      const step = setInterval(() => { if (!box.isConnected) { clearInterval(step); return; } paint(); }, 200);
      return box;
    }
    if (lines.length < 2) return box;                                      // 한 줄이면 바꿀 글이 없다 (같은 글이 2초마다 깜박이지 않게)
    const timer = setInterval(() => {
      if (!box.isConnected) { clearInterval(timer); return; }
      n += 1;
      text.classList.remove("show"); void text.offsetWidth;
      text.textContent = lines[n % lines.length];
      text.classList.add("show");
    }, 2000);
    return box;
  }

  // 숫자 세 개는 카드 하나 안의 세 칸이다 (칸마다 따로 상자를 두지 않는다)
  function statStrip(items) {
    const row = el("section", "card strip");
    items.forEach(([label, n, unit, main]) => {
      const t = el("div", "stat" + (main ? " main" : "")), num = el("div", "tile-num", n);
      num.appendChild(el("small", null, unit));
      t.append(el("div", "tile-label", label), num);
      row.appendChild(t);
    });
    return row;
  }
  function tiles(data, forwarded, videoId) {
    const rate = data.total ? Math.round((data.answered / data.total) * 100) : 0;
    const row = statStrip([["질문", String(data.total), "건", true], ["강의에서 답한 비율", String(rate), "%"], ["Q&A에 남긴 질문", String(forwarded), "건"]]);
    // Q&A에 남긴 질문은 리포트에 글로 두지 않는다: 교수님은 Q&A 게시판에서 답한다 (피드백 3차). 칸을 누르면 이 강좌의 Q&A 게시판이 열린다
    const qa = LOADER && LOADER.qnaBoard ? LOADER.qnaBoard() : null, qaTile = row.children[2];
    if (qa && qaTile) {
      const label = qaTile.querySelector(".tile-label"); label.appendChild(SMI("right", 12));
      qaTile.classList.add("link"); qaTile.tabIndex = 0; qaTile.setAttribute("role", "link"); qaTile.title = "Q&A 게시판"; qaTile.setAttribute("aria-label", `Q&A에 남긴 질문 ${forwarded}건, Q&A 게시판 열기`);
      const go = () => window.open(qa, "_blank", "noopener");
      qaTile.addEventListener("click", go);
      qaTile.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
    }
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
    if (!data.heatmap.length) { card.appendChild(el("p", "empty", opts.empty || (data.total ? "영상 시점이 있는 질문이 없습니다" : "질문이 아직 없습니다"))); return card; }          // 강좌 홈 질문만 있으면 시점이 없다
    const last = data.heatmap[data.heatmap.length - 1].start;
    const duration = Math.max(data.duration_sec || 0, last + bin);
    const n = Math.max(1, Math.ceil(duration / bin));
    const byStart = Object.fromEntries(data.heatmap.map((b) => [b.start, b.count])), info = Object.fromEntries(data.heatmap.map((b) => [b.start, b]));
    const max = Math.max(...data.heatmap.map((b) => b.count));
    const ranked = [...data.heatmap].sort((a, b) => b.count - a.count || a.start - b.start), cut = (ranked[2] || {}).count;
    const top = ranked.filter((b, i) => i < 3 || (cut && b.count === cut)).slice(0, 5).map((b) => b.start);          // 3위와 같은 건수는 함께 진하게 (같은 높이인데 하나만 연하면 틀려 보인다)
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
      if (d.count > (d.samples || []).length) head.appendChild(el("span", "tip-more", `외 ${d.count - (d.samples || []).length}${U}`));          // 머리줄 오른쪽 끝에 (피드백 7차: 맨 아래 따로 한 줄은 어색했다)
      tip.replaceChildren(head);
      (d.samples || []).forEach((q) => tip.appendChild(el("div", "tip-q", q)));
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
    const axis = el("div", "axis"), span = n * bin;                       // 막대 칸 전체가 n×bin초다 (마지막 칸은 영상 끝을 넘을 수 있다)
    ticks(span).forEach((t) => { const s = el("span", null, fmt(t)); s.style.left = `${(t / span) * 100}%`; axis.appendChild(s); });
    wrap.append(ylab, plot, el("span", "corner"), axis);
    card.append(wrap, tip);
    return card;
  }

  // 학기말 「주차별 질문」 (11/28 하은 님: 학생 질문 리포트의 그래프와 같은 크기·축으로, 막대는 두 톤): 같은 칸·축·말풍선 클래스(chartCard). 막대 아래는 답한 질문(진한 파랑), 위는 강의 밖 질문(연한 파랑).
  // 막대에 마우스를 올리면 그 주의 질문 수와 강의 밖 질문 수가 보인다
  function weekChart(weeks) {
    const card = el("section", "card chart");
    const legend = el("span", "legend"); legend.append(el("i", "lg-a"), "답함", el("i", "lg-u"), "강의 외");          // 두 톤 (11/28 하은 님: 투톤으로 나눈 것이 더 좋았다)
    card.appendChild(headRow("주차별 질문", legend));
    const n = weeks.length, max = Math.max(1, ...weeks.map((w) => w.questions));
    const tip = el("div", "tip one"); tip.hidden = true;                          // 한 줄 (11/28 하은 님: 주 이름·건수·강의 밖 건수뿐이라 두 줄일 까닭이 없다)
    const wrap = el("div", "chart-body"), ylab = el("div", "ylab");
    ylab.appendChild(el("span", null, `${max}건`));
    if (max >= 4) ylab.appendChild(el("span", null, `${Math.round(max / 2)}`));
    ylab.appendChild(el("span", null, "0"));
    const plot = el("div", "plot"), bars = el("div", "heat wk");
    bars.style.setProperty("--n", String(n));                                    // 막대도 건수·주 이름처럼 n칸의 가운데에 (11/28: 막대 사이 gap 때문에 숫자와 어긋났다)
    const showTip = (w, b) => {
      const head = el("div", "tip-h"); head.append(el("b", null, `${w.week}주차`), el("span", "chip", `${w.questions}건`));
      if (w.unanswered) head.appendChild(el("span", "tip-sub", `강의 밖 ${w.unanswered}건`));
      tip.replaceChildren(head);
      tip.hidden = false;
      const cr = card.getBoundingClientRect(), br = b.getBoundingClientRect(), x = br.left + br.width / 2 - cr.left, tw = tip.offsetWidth;
      tip.style.left = `${Math.max(8, Math.min(x - tw / 2, cr.width - tw - 8))}px`;
      tip.style.top = `${Math.max(44, br.top - cr.top - tip.offsetHeight - 8)}px`;
    };
    weeks.forEach((w) => {
      const b = el("div", "bar two");
      b.style.height = w.questions ? `${Math.max(4, (w.questions / max) * 100)}%` : "3px";
      if (w.unanswered && w.questions) { const u = el("i"); u.style.height = `${(w.unanswered / w.questions) * 100}%`; b.appendChild(u); }
      b.tabIndex = 0; b.setAttribute("aria-label", `${w.week}주차 ${w.questions}건`);
      b.addEventListener("mouseenter", () => showTip(w, b)); b.addEventListener("mouseleave", () => { tip.hidden = true; });
      b.addEventListener("focus", () => showTip(w, b)); b.addEventListener("blur", () => { tip.hidden = true; });
      bars.appendChild(b);
    });
    weeks.forEach((w, i) => {                                            // 주가 적어 모든 주에 건수를 적는다
      const left = ((i + 0.5) / n) * 100, call = el("div", "callout");          // 막대 가운데 위 (양 끝도: 막대가 칸보다 좁아 건수가 밖으로 나가지 않는다. 11/28 끝의 건수가 막대에서 비켜나 있었다)
      call.style.left = `${left}%`; call.style.bottom = `calc(${(w.questions / max) * 100}% + 6px)`;
      call.appendChild(el("b", null, `${w.questions}건`));
      bars.appendChild(call);
    });
    plot.appendChild(bars);
    const axis = el("div", "axis wk");
    weeks.forEach((w, i) => { const t = el("span", null, `${w.week}주`); t.style.left = `${((i + 0.5) / n) * 100}%`; axis.appendChild(t); });
    wrap.append(ylab, plot, el("span", "corner"), axis);
    card.append(wrap, tip);
    return card;
  }

  // 다시 본 구간 (R17): 질문이 하나도 없는 영상에서만 질문 대신 보여 준다. 다시 본 구간은 학생이 되감거나 멈춘 횟수(익명 합계)이고, 이해 부족의 확정 지표가 아니라 점검 신호다.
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
    const has = !!(wm && wm.items && wm.items.some((i) => i.rewind + i.pause > 0));
    if (!data.total && has) return chartCard(watchData(data, wm), { title: "다시 본 구간", unit: "회", empty: "되감거나 멈춘 기록이 아직 없습니다" });          // 질문이 없을 때만 보는 데이터다
    return chartCard(data);
  }

  const flash = (text) => {                                                       // 화면 아래 가운데에 잠깐 뜨는 알림 (시트를 닫은 뒤의 결과)
    if (!SHEET_HOST) return;
    const t = el("div", "flash", text); SHEET_HOST.appendChild(t);
    setTimeout(() => t.classList.add("out"), 2200); setTimeout(() => t.remove(), 2600);
  };
  // 보충자료 초안과 「전체 보기」는 화면 배치를 바꾸지 않도록 가운데 시트로 띄운다.
  let SHEET_HOST = null;
  const closeSheets = () => { if (SHEET_HOST) SHEET_HOST.querySelectorAll(".sheet-back").forEach((b) => (b.closeSheet ? b.closeSheet() : b.remove())); };          // 닫기와 같은 길로: Esc 듣기도 함께 뗀다
  function openSheet(title, content, size, unsaved) {                            // unsaved(): 올리지 않은 내용이 있으면 닫기 전에 한 번 묻는다 (보충 자료)
    if (!SHEET_HOST) return;
    const back = el("div", size === "drawer" ? "sheet-back drawer" : "sheet-back"), sheet = el("div", size ? `sheet ${size}` : "sheet");          // drawer: 오른쪽에 붙는 서랍 (리포트를 옆에 두고 본다)
    const head = el("div", "sheet-head");
    const x = el("button", "sheet-x"); x.type = "button"; x.setAttribute("aria-label", "닫기"); x.appendChild(SMI("x", 18));
    head.append(el("h2", "h2", title), x);
    sheet.append(head, content);
    back.appendChild(sheet);
    const close = () => { back.remove(); document.removeEventListener("keydown", onKey, true); };
    back.closeSheet = close;
    let ask = null;
    back.unask = () => { if (ask) { ask.remove(); ask = null; } };                   // 물은 까닭이 사라졌다 (기다리던 초안이 왔다)
    const request = () => {                                                          // 닫기·Esc·바탕 누르기: 올리지 않은 내용이 있으면 한 번 묻고, 한 번 더 누르면 닫는다
      const why = !ask && unsaved ? unsaved() : null;                                // true: 올리지 않은 내용 / [글, 남는 단추]: 그 밖에 닫기 전에 물을 일 (초안을 만드는 중)
      if (!why) { close(); return; }
      const [msg, stay] = Array.isArray(why) ? why : ["올리지 않은 내용이 있습니다", "계속 고치기"];
      ask = el("div", "sheet-ask");
      ask.append(el("span", null, msg), el("span", "grow"),
        button(stay, () => back.unask(), "ghost", null), button("닫기", close, "danger", null));
      head.after(ask);
    };
    const onKey = (e) => {
      if (e.key !== "Escape") return;
      if (e.composedPath().some((n) => n.classList && (n.classList.contains("sp-pop") || n.classList.contains("sp-inl")))) return;
      if (window.SnowmateSlideViewer && window.SnowmateSlideViewer.isOpen && window.SnowmateSlideViewer.isOpen()) return;          // 근거 알약으로 연 강의자료 크게 보기: 그것만 닫는다          // 고치는 칸·제자리 편집 안의 Esc는 그 칸만 닫는다 (시트 닫기 확인까지 뜨던 것)
      e.stopPropagation(); request();
    };
    document.addEventListener("keydown", onKey, true);
    x.addEventListener("click", request);
    let downOnBack = false;                                                          // 바탕에서 누르고 바탕에서 뗀 것만 닫는다 (칸 안에서 글을 끌어 고르다 바탕에서 떼도 닫히지 않게)
    back.addEventListener("pointerdown", (e) => { downOnBack = e.target === back; });
    back.addEventListener("click", (e) => { if (e.target === back && downOnBack) request(); });
    SHEET_HOST.appendChild(back);
    x.focus();
  }

  const SHOW_TOPICS = 5;          // 첫 화면에 고정해 보이는 개수: 질문이 아무리 늘어도 첫 화면은 이 크기로 한눈에 보이고, 나머지는 「전체 보기」에서 본다
  const moreButton = (onclick) => { const b = button("전체 보기", onclick, "ghost more", null); b.appendChild(SMI("right", 14)); return b; };
  const headRow = (title, extra) => { const h = el("div", "card-head"); h.appendChild(el("h2", "h2", title)); if (extra) h.appendChild(extra); return h; };

  // 전체 보기 시트: 주제 전부
  function allTopicsSheet(data) {
    // 흑백 글만 늘어놓으면 시선이 흩어진다 (피드백 7차): 순위·주제 이름·질문 수에 눈이 가고, 몫은 막대로, 대표 질문은 한 단계 옅게
    const box = el("div", "all-list");
    let divider = false;
    data.clusters.forEach((c, i) => {
      if (c.small && !divider && i) { divider = true; box.appendChild(el("div", "tsmall", "소수 질문")); }
      const row = el("div", "all-row");
      const top = el("div", "all-top");
      top.append(el("span", "all-rank", String(i + 1)), el("b", null, c.label));
      if (c.unanswered) top.appendChild(el("span", "pill out", `강의 외 ${c.unanswered}`));
      top.appendChild(el("span", "all-n", `${c.size}건`));          // 비율은 뺐다: 건수와 같은 말 (11/28)
      row.append(top, el("div", "all-q", c.representative));          // 막대 없이 건수만 (하은 님 11/27: 정신없다)
      box.appendChild(row);
    });
    openSheet(`많이 나온 주제 ${data.clusters.length}`, box, "drawer");          // 목록이 길다: 서랍으로 (하은 님 11/27, 팝업보다 낫다)
  }

  const NEED_LABEL = "추가 설명 요청", STUCK_LABEL = "반복 요청";                  // 대화 줄기의 신호 (A-2). 「설명을 더 원함·계속 막힘」은 구어체라 바꿨다 (피드백 3차)
  let OPEN_SUP = null;                                                           // 지금 보는 강의의 보충 자료 시트를 여는 함수 (많이 나온 주제 카드가 정한다, 지표 팝업의 「자료 열기」)
  const SUGGEST_MIN = 3;                     // 마스코트가 보충 자료를 제안하는 주제의 최소 질문 수 (돌아보기 RECAP_MIN_SIZE와 같다)
  // 많이 나온 주제: 왼쪽은 주제 목록(순위·이름·건수·막대), 오른쪽은 고른 주제와 그 주제에서 많이 나온 질문. 좁은 화면에서는 위아래로 놓인다. 무엇을 눌러도 배치는 그대로다.
  function topicsCard(data) {
    const card = el("section", "card topics");
    const tools = el("div", "head-tools");
    const off = data.outside || [];
    if (off.length) { const b = el("button", "pill", `강의 외 질문 ${off.reduce((n, c) => n + c.size, 0)}`); b.type = "button"; b.addEventListener("click", () => outsideSheet(off, data.video_id)); tools.appendChild(b); }
    const canSupplement = !!(LOADER && LOADER.supplementDraft && data.video_id && data.clusters.length);
    let saved = null;                                                              // 이 강의에 올린 보충 자료 (강의 하나에 하나, 하은 님 11/25)
    if (data.clusters.length > SHOW_TOPICS) tools.appendChild(moreButton(() => allTopicsSheet(data)));
    card.appendChild(headRow("많이 나온 주제", tools.children.length ? tools : null));
    if (!data.clusters.length) { card.appendChild(el("p", "empty", "질문이 아직 없습니다")); return card; }
    const list = el("div", "tlist"), detail = el("div", "tdetail");
    list.setAttribute("role", "listbox");
    const rows = [];
    let current = null;
    const show = (c, row) => {
      current = [c, row];
      rows.forEach((r) => { r.setAttribute("aria-selected", "false"); });
      row.setAttribute("aria-selected", "true");
      detail.replaceChildren();
      const head = el("div", "td-head"); head.append(el("b", "td-title", c.label), el("span", "td-count", `${c.size}건`));
      if (c.need) {                                                              // 답을 받고 「더 쉽게·더 자세히·예시로」를 눌렀거나 「이해가 안 돼요」라고 한 질문(추가 설명 요청)과, 같은 단추를 두 번 넘게 누른 질문(반복 요청)
        const needs = el("span", "td-need");
        needs.appendChild(el("span", "pill need", `${NEED_LABEL} ${c.need}`));
        if (c.stuck) needs.appendChild(el("span", "pill stuck", `${STUCK_LABEL} ${c.stuck}`));
        head.appendChild(needs);
      }          // 답을 받고 「더 쉽게·더 자세히·예시로」를 눌렀거나 「이해가 안 돼요」라고 한 질문 수 (A-2). 질문 하나는 한 번만
      const body = el("div", "td-body");
      // 칩 줄은 두지 않는다(비율·시점 범위·강의 밖): 건수는 목록과 제목 옆에, 시점은 구간 그래프에 있고 여기서는 질문이 읽히게 한다
      const asked = [c.representative, ...(c.examples || []).filter((x) => !x.includes(c.representative) && !c.representative.includes(x))].slice(0, 4);   // 대표 질문 하나가 아니라 최소 3개는 보인다
      asked.forEach((q) => body.appendChild(el("div", "tq", q)));
      (c.follow || []).slice(0, 2).forEach((q) => { const r = el("div", "tq tq-follow"); r.append(el("span", "tq-tag", "이어서"), q); body.appendChild(r); });          // 직접 친 이어 질문: 새 질문으로 세지 않고 처음 질문에 붙인 것
      detail.append(head, body);
      detail.classList.remove("swap"); void detail.offsetWidth; detail.classList.add("swap");
    };
    data.clusters.slice(0, SHOW_TOPICS).forEach((c, k) => {
      const row = el("button", "trow");
      row.type = "button"; row.setAttribute("role", "option"); row.setAttribute("aria-selected", "false");
      if (c.need) row.title = `${NEED_LABEL} ${c.need}${c.stuck ? ` · ${STUCK_LABEL} ${c.stuck}` : ""}`;          // 막대는 뺐다 (하은 님 11/27): 건수가 같은 것을 말한다
      row.append(el("span", "trank", String(k + 1)), el("span", "tname", c.label), el("span", "tcount", `${c.size}건`));
      row.addEventListener("click", () => show(c, row));
      rows.push(row);
      list.appendChild(row);
    });
    const grid = el("div", "tgrid"); grid.append(list, detail);
    const suggestSlot = el("div", "sg-slot");
    card.append(suggestSlot, grid);
    show(data.clusters[0], rows[0]);
    // 보충 자료는 강의 하나에 하나: 많이 나온 주제 1~2개를 함께 다룬다(시트에서 바꿀 수 있다).
    const topPicks = () => {                                                      // 설명을 더 원한 질문이 많은 주제를 먼저 (A-2). 없으면 질문이 많은 주제
      const byNeed = data.clusters.filter((x) => (x.need || 0) >= 2).sort((a, b) => b.need - a.need);
      return (byNeed.length ? byNeed : data.clusters.filter((x) => x.size >= SUGGEST_MIN)).slice(0, 2).map((x) => x.label);
    };
    const openSupplement = (picks) => supplementSheet(data.video_id, data.clusters, saved, picks || (saved ? savedLabels(saved) : topPicks().length ? topPicks() : [data.clusters[0].label]),
      (v) => { saved = v; suggest(); });
    // 교수 마스코트 (학생 질문창 제안의 교수 버전): 아직 보충 자료가 없는 강의에서는 많이 나온 주제 1~2개로 제안하고(닫으면 이 영상에서는 다시 띄우지 않음),
    // 올린 뒤에는 같은 자리에서 올린 자료를 다시 연다(고치기·내리기). 보충 자료를 여는 곳은 여기 하나다
    const suggest = () => {
      const key = `snowmate-sg-${data.video_id}`;
      const img = el("img", "sg-mascot"); img.src = `${ASSET}img/mascot-prof-happy.png`; img.alt = "";
      const say = el("div", "sg-say"), bubble = el("div", "sg-bubble"), box = el("div", "sg");
      if (saved) {
        say.append(el("b", null, `「${saved.title.replace(/\s*보충(\s*자료)?$/, "") || saved.title}」`), document.createTextNode(" 보충 자료를 학생들에게 올렸습니다."));          // 제목이 「… 보충」이면 「보충 자료」가 겹치지 않게
        bubble.append(say, button("분석 보기", () => (LOADER.supplementResult ? LOADER.supplementResult(data.video_id).then((p) => metricsSheet(p && p.title ? p : { title: saved.title })).catch(() => metricsSheet({ title: saved.title })) : openSupplement(null)), "ghost sg-open", "chart"),
          button("고치기", () => openSupplement(null), "ghost sg-edit", "pencil"));          // 올린 자료를 고치거나 내리는 곳을 바로 (피드백 7차: 분석 보기 안에 숨어 있어 없는 줄 알았다)
        box.append(img, bubble);
        suggestSlot.replaceChildren(box);
        return;
      }
      try { if (sessionStorage.getItem(key)) { suggestSlot.replaceChildren(); return; } } catch (e) { /* 저장소를 못 쓰면 매번 띄운다 */ }
      const picks = topPicks();
      if (!picks.length) { suggestSlot.replaceChildren(); return; }
      const go = button("만들기", () => openSupplement(picks), "primary sg-go", null);          // 제안은 올릴 때까지 둔다: 시트를 그냥 닫아도 다시 들어올 곳이 있게
      const x = el("button", "sg-x"); x.type = "button"; x.setAttribute("aria-label", "닫기"); x.appendChild(SMI("x", 14));
      x.addEventListener("click", () => { suggestSlot.replaceChildren(); try { sessionStorage.setItem(key, "1"); } catch (e) { /* 무시 */ } });
      say.append(document.createTextNode("학생들이 "));
      picks.forEach((l, i) => { if (i) say.append(document.createTextNode(", ")); say.append(el("b", null, `「${l}」`)); });
      say.append(document.createTextNode("에 대해 질문을 많이 했습니다. 관련 보충 자료를 만들어 볼까요?"));
      bubble.append(say, go, x);
      box.append(img, bubble);
      suggestSlot.replaceChildren(box);
    };
    OPEN_SUP = canSupplement ? () => openSupplement(null) : null;
    if (canSupplement && LOADER.supplements) LOADER.supplements(data.video_id).then((items) => {
      saved = (items || [])[0] || null;
      suggest();
    }).catch(() => {});
    return card;
  }

  // 보충 자료 (ADR-0043): 고른 주제의 초안을 누를 때만 만들고(모델 한 번), 교수자가 고쳐서 올린 것만 다음 강의를 여는 학생에게 간다.
  // 초안은 이 강의의 강의자료·교수님 설명만 쓰고 항목마다 근거(쪽·시점)를 단다. 화면 배치를 바꾸지 않게 가운데 시트로 띄운다.
  let LOADER = null;
  // 올린 보충 자료의 주제: 질문이 늘어 묶음 이름이 바뀌었으면 서버가 알려 준 지금 이름 (labels_now, 질문으로 찾는다)
  const savedLabels = (s) => (s.labels_now && s.labels_now.length ? s.labels_now : s.label.split(" · "));
  function supplementSheet(videoId, clusters, saved, picks, onChange) {
    const chosenFor = (d) => d.labels || picks;                                  // 올릴 때 기록하는 주제: 지금 초안이 다룬 주제
    // 고른 주제를 이름 없이 가리키는 것 (서버 supplement.topic_hint와 같은 모양): 묶음을 다시 계산해 이름이 바뀌어도 서버가 그 질문들로 찾는다.
    // 이름이 닮은 다른 주제(시간 복잡도 → 공간 복잡도)로 만들던 것 (11/27 점검)
    const hintFor = (label, d) => {
      const c = clusters.find((x) => x.label === label);
      if (c) return { ids: (c.ids || []).slice(0, 200), qs: [...new Set([c.representative, ...(c.examples || [])].filter(Boolean))].slice(0, 6) };
      for (const src of [d, saved]) {
        if (!src || !Array.isArray(src.topics)) continue;
        const names = src.labels || (src.label ? src.label.split(" · ") : []), i = names.indexOf(label);
        if (i >= 0 && src.topics[i]) return src.topics[i];
      }
      return null;
    };
    let unsaved = false;                                                         // 올리지 않은 초안이나 올린 뒤 고친 것이 있다 (닫을 때 한 번 묻는다)
    let making = false;                                                          // 초안을 만드는 중 (모델 호출): 이때 닫으면 만든 것이 버려지니 닫기 전에 묻는다
    let curId = saved ? saved.id : null;                                         // 지금 학생에게 올라가 있는 이 강의의 보충 자료 (올리기·내리기가 바꾼다. 다시 만들어도 이어진다)
    // 미리 보기가 곧 편집 화면이다: 실제로 나갈 PDF 쪽(그 과목 강의자료 스타일, ADR-0044) 위의 글을 누르면 그 자리에서 고친다.
    // 같은 글을 목록으로 한 번 더 보이지 않고, 길어져도 쪽을 넘기며 고친다. 서버가 항목마다 자리를 알려 준다(boxes). 고치면 다시 그린다(모델 호출 없음).
    const box = el("div", "sp");
    const status = el("p", "sp-status");
    const FLAG = { unsupported: "근거에서 확인되지 않음", partly: "근거와 일부만 맞음" };
    let lastD = null;                                                              // 지금 시트에 그린 초안 (다시 만들 때 그 주제의 질문을 넘긴다)
    const form = (d) => {
      lastD = d;
      box.replaceChildren();
      const st = { title: d.title || chosenFor(d).join(" · "), heading: d.heading || "", fig: !!d.figure_page, table: d.table || null, chart: d.chart || null,
        points: (d.points || []).map((p, i) => ({ head: !!p.head, text: p.text, sources: p.sources || [], keys: p.keys || [], q: Array.isArray(p.q) ? p.q : [], flag: p.flag || null, why: (d.why || {})[`P${i + 1}`] || "" })),
        layout: { ...(d.layout || {}) }, boxes: (d.textboxes || []).map((t) => ({ ...t })) };
      let editing = null, openAfter = null, boxes = [], movable = false, editMode = false, selected = null, live = null;          // live: 열린 칸에 지금 쓰고 있는 글 (미리 보기가 다시 그려져도 잃지 않게)          // editing: 고치는 칸이 열린 것 {kind, i}; selected: 편집 모드에서 고른 것
      // 다룰 주제 (피드백 7차): 몇 개든 고른다. 초안과 다르게 고르면 그 줄 끝에 「이 주제로 다시 만들기」가 나타난다(누를 때만 모델을 부른다)
      const chosen = (d.labels || (d.label ? d.label.split(" · ") : picks)).slice();
      const topicRow = el("div", "sp-topics");
      const redo = button("이 주제로 다시 만들기", () => make(chosen.slice()), "ghost sp-redo", "refresh");
      const paintTopics = () => {
        const chips = el("div", "sp-chips"); topicRow.replaceChildren(el("span", "sp-k", "다룰 주제"), chips);          // 칩은 한 묶음: 넘친 줄이 이름 밑이 아니라 첫 칩에 맞는다
        topicChoices(chosen).forEach((t) => {
          const on = chosen.includes(t.label);
          const chip = el("button", "sp-tchip" + (on ? " on" : ""), `${t.label} ${t.size}`); chip.type = "button";          // 고르는 화면처럼 질문 수를 붙인다: 순서의 기준이 보이게
          chip.addEventListener("click", () => {
            if (on && chosen.length > 1) chosen.splice(chosen.indexOf(t.label), 1);
            else if (!on) chosen.push(t.label);
            paintTopics();
          });
          chips.appendChild(chip);
        });
        const same = chosen.length === (d.labels || []).length && chosen.every((l) => (d.labels || []).includes(l));
        if (!same) chips.appendChild(redo);
      };
      paintTopics();
      const stage = el("div", "sp-stage busy"), pages = el("div", "sp-pages");
      const firstWait = loading(["강의자료 모양으로 그리는 중"], "lg", "page"); firstWait.classList.add("sp-wait");          // 처음 그리는 동안: 빈 회색 칸이면 멈춘 것처럼 보였다 (11/28, 「고치기」로 다시 열 때 4초 안팎)
      stage.appendChild(pages);
      const body = () => ({
        title: st.title.trim(), heading: st.heading.trim(), figure_page: st.fig ? d.figure_page : null, table: st.table, chart: st.chart,
        points: st.points.map((p) => ({ ...(p.head ? { head: true } : {}), text: p.text.trim(), sources: p.sources, keys: p.keys.filter((k) => p.text.includes(k)), ...(!p.head && p.q && p.q.length ? { q: p.q } : {}) })).filter((p) => p.text),          // q: 이 항목이 답한 질문 (초안이 적은 것을 그대로 돌려보낸다. 글을 고쳐도 남는다)
        layout: st.layout, textboxes: st.boxes.filter((t) => t.text.trim()),
      });
      const keyOf = (kind, i) => (kind === "point" ? `point:${i}` : kind === "box" ? `box:${i}` : kind);
      const shiftKeys = (prefix, gone) => {                                 // 항목을 지우면 뒤 항목의 옮긴 자리 번호를 하나씩 당긴다
        const next = {};
        Object.entries(st.layout).forEach(([k, v]) => {
          const m = k.match(new RegExp(`^${prefix}:(\\d+)$`));
          if (!m) { next[k] = v; return; }
          const n = Number(m[1]);
          if (n < gone) next[k] = v; else if (n > gone) next[`${prefix}:${n - 1}`] = v;
        });
        st.layout = next;
      };
      // 항목 하나의 값·고치기·지우기 (자리 종류마다)
      const tableLines = (t) => [t.header, ...t.rows].map((r) => r.join(" | ")).join("\n");
      const parseTable = (v) => {
        const rows = v.split("\n").map((l) => l.split("|").map((x) => x.trim())).filter((r) => r.some(Boolean));
        if (rows.length < 3 || rows[0].length < 2) return null;
        const n = Math.min(4, rows[0].length);
        const fit = (r) => [...r, ...Array(n).fill("")].slice(0, n);
        return { header: fit(rows[0]).map((c) => c.slice(0, 60)), rows: rows.slice(1, 9).map((r) => fit(r).map((c) => c.slice(0, 60))) };          // 서버가 받는 칸 길이까지
      };
      const fmt = (x) => Number.isInteger(x) ? x.toLocaleString("en-US") : String(x);
      const chartLines = (ch) => [["항목", ...ch.series.map((sr) => sr.name || "값")], ...ch.labels.map((lab, i) => [lab, ...ch.series.map((sr) => fmt(sr.values[i]))])].map((r) => r.join(" | ")).join("\n");
      const parseChart = (v, old) => {
        const rows = v.split("\n").map((l) => l.split("|").map((x) => x.trim())).filter((r) => r.some(Boolean));
        if (rows.length < 3 || rows[0].length < 2) return null;
        const names = rows[0].slice(1, 4).map((x) => x.slice(0, 24)), rest = rows.slice(1, 9).map((r) => [String(r[0] || "").slice(0, 24), ...r.slice(1)]);
        const series = names.map((name, k) => ({ name, values: rest.map((r) => Number(String(r[k + 1] || "").replace(/,/g, ""))) })).filter((sr) => sr.values.every((x) => Number.isFinite(x)));
        return series.length ? { ...old, labels: rest.map((r) => r[0]), series } : null;
      };
      const item = (kind, i) => {
        if (kind === "title") return { value: st.title, multi: false, set: (v) => { if (v.trim()) st.title = v.trim(); } };
        if (kind === "heading") return { value: st.heading, multi: false, set: (v) => { st.heading = v.trim(); }, drop: () => { st.heading = ""; } };
        if (kind === "point") { const p = st.points[i]; return p && { value: p.text, multi: !p.head, p, set: (v) => { p.text = v.trim(); p.flag = null; if (!p.text) { st.points.splice(i, 1); shiftKeys("point", i); } }, drop: () => { st.points.splice(i, 1); shiftKeys("point", i); } }; }
        if (kind === "box") { const t = st.boxes[i]; return t && { value: t.text, multi: true, set: (v) => { t.text = v.trim(); if (!t.text) st.boxes.splice(i, 1); }, drop: () => { st.boxes.splice(i, 1); } }; }
        if (kind === "table") return st.table && { value: tableLines(st.table), multi: true, lines: true, flag: ((st.table.flags || []).includes("unsupported") ? "unsupported" : (st.table.flags || []).some(Boolean) ? "partly" : null), set: (v) => { st.table = parseTable(v); }, drop: () => { st.table = null; } };
        if (kind === "chart") return st.chart && { value: chartLines(st.chart), multi: true, lines: true, set: (v) => { st.chart = parseChart(v, st.chart); }, drop: () => { st.chart = null; } };
        return null;
      };
      const NAME = { title: "제목", heading: "소제목", point: "항목", table: "표", chart: "그래프", box: "글상자" };
      // 고치는 칸: 누른 자리 바로 아래(아래쪽 자리면 위)에 뜬다
      // 표·그래프 칸 편집기: 칸마다 입력란, 아래에 「행 추가」, 표는 「열 추가」(4열까지), 줄 끝의 ×로 그 줄을 지운다. 첫 줄은 머리줄(그래프는 계열 이름)
      const gridEditor = (text, kind, onChange) => {
        const wrap = el("div", "sp-grid");
        let rows = String(text || "").split("\n").map((l) => l.split("|").map((x) => x.trim())).filter((r) => r.some(Boolean));
        if (!rows.length) rows = kind === "chart" ? [["항목", "값"]] : [["", ""]];
        const maxCols = 4, maxRows = 9;
        const cols = () => Math.max(2, ...rows.map((r) => r.length));
        while (rows.length < 3) rows.push(Array(cols()).fill(""));                // 머리줄 + 두 줄은 늘 보인다 (새 표의 빈 줄이 사라지지 않게)
        const value = () => rows.map((r) => [...r, ...Array(cols()).fill("")].slice(0, cols()).join(" | ")).join("\n");
        const paint = () => {
          const n = cols(), table = el("div", "sp-gtable");
          table.style.gridTemplateColumns = `repeat(${n}, minmax(0, 1fr)) 22px`;
          rows.forEach((r, ri) => {
            for (let ci = 0; ci < n; ci++) {
              const c = el("input", "sp-gcell" + (ri === 0 ? " head" : "") + (kind === "chart" && ri > 0 && ci > 0 ? " num" : "")); c.type = "text";
              c.maxLength = kind === "chart" && ci === 0 ? 24 : 60; c.value = r[ci] || "";
              c.placeholder = ri === 0 ? (kind === "chart" ? (ci === 0 ? "항목" : "계열 이름") : "머리줄") : kind === "chart" && ci > 0 ? "수" : "";
              if (kind === "chart" && ri > 0 && ci > 0) c.inputMode = "decimal";
              c.addEventListener("input", () => { r[ci] = c.value; onChange(value()); });
              table.appendChild(c);
            }
            const x = el("button", "sp-gx"); x.type = "button"; x.title = "이 줄 지우기"; x.setAttribute("aria-label", "이 줄 지우기"); x.appendChild(SMI("x", 12));
            x.disabled = ri === 0 || rows.length <= 3;                            // 머리줄과 최소 두 줄은 남긴다 (표·그래프가 되는 최소)
            x.addEventListener("click", () => { rows.splice(ri, 1); onChange(value()); paint(); });
            table.appendChild(x);
          });
          const add = el("div", "sp-gadd");
          const addRow = button("행 추가", () => { rows.push(Array(cols()).fill("")); onChange(value()); paint(); const cs = wrap.querySelectorAll(".sp-gcell"); if (cs.length) cs[cs.length - cols()].focus(); }, "ghost quiet", "plus");
          addRow.disabled = rows.length >= maxRows;
          add.appendChild(addRow);
          const addCol = button(kind === "chart" ? "계열 추가" : "열 추가", () => { rows.forEach((r, ri) => r.push(ri === 0 && kind === "chart" ? `계열 ${cols()}` : "")); onChange(value()); paint(); }, "ghost quiet", "plus");
          addCol.disabled = cols() >= maxCols;
          add.appendChild(addCol);
          wrap.replaceChildren(table, add);
        };
        paint();
        Object.defineProperty(wrap, "value", { get: value });                     // 완료(done)가 글 칸처럼 .value로 읽는다
        return wrap;
      };
      // 제자리 편집 (11/28): 누른 글 위에 같은 자리·폭의 흰 입력란을 얹고(아래 그림을 가린다), 글자 크기는 그 칸에 글이 같은 줄 수로 들어가게 맞춘다.
      // Enter(여러 줄 글은 Ctrl+Enter)나 바깥을 누르면 적용, Esc는 취소. 아래에 작은 줄: 근거 · 삭제
      const inlineEdit = (host, b, it) => {
        const wrap = el("div", "sp-inl");
        const W = host.clientWidth, H = host.clientHeight;
        const bw = (b.rect[2] - b.rect[0]) * W, bh = (b.rect[3] - b.rect[1]) * H;
        Object.assign(wrap.style, { left: `${b.rect[0] * 100}%`, top: `${b.rect[1] * 100}%`, width: `${Math.max(bw, 160)}px` });
        const inp = el("textarea", "sp-inl-text");
        if (b.fs) inp.style.paddingLeft = `${Math.max(6, ((b.tx || b.rect[0]) - b.rect[0]) * W + 6)}px`;          // 글이 그림의 글 자리에서 시작한다 (글머리 자리를 비운다)
        inp.maxLength = it.multi ? 400 : 80; inp.rows = 1; inp.spellcheck = false;
        inp.value = live && live.kind === b.kind && live.i === b.i ? live.value : it.value;
        wrap.appendChild(inp);
        const bar = el("div", "sp-inl-bar");
        const flag = (it.p && it.p.flag) || it.flag;
        if (flag) bar.appendChild(el("span", `sp-why ${flag}`, it.p && it.p.why ? `${FLAG[flag]} · ${it.p.why}` : FLAG[flag]));
        bar.appendChild(el("span", "grow"));                                        // 근거(쪽·시각)는 빼고(마우스를 올리면 보인다), 나머지는 예전 모양 (11/28 하은 님)
        bar.appendChild(el("span", "sp-inl-hint", it.multi ? "Ctrl+Enter 적용 · Esc 취소" : "Enter 적용 · Esc 취소"));
        let closed = false;
        const close = () => { closed = true; document.removeEventListener("mousedown", outside, true); };
        const done = () => { if (closed) return; close(); it.set(inp.value); editing = null; live = null; paintHits(); later(); };
        const cancel = () => { if (closed) return; close(); editing = null; live = null; paintHits(); };
        if (it.drop) {
          const del = el("button", "sp-act danger"); del.type = "button"; del.append(SMI("trash", 13), el("span", null, "삭제"));
          del.addEventListener("mousedown", (e) => e.preventDefault());
          del.addEventListener("click", () => { if (closed) return; close(); it.drop(); editing = null; live = null; boxes = []; paintHits(); later(); });
          bar.appendChild(del);
        }
        wrap.appendChild(bar);
        const outside = (e) => { if (!wrap.contains(e.target)) done(); };
        const grow = () => { inp.style.height = "auto"; inp.style.height = `${inp.scrollHeight}px`; };
        inp.addEventListener("input", () => { live = { kind: b.kind, i: b.i, value: inp.value }; grow(); });
        inp.addEventListener("keydown", (e) => {
          if (e.key === "Enter" && (!it.multi || e.ctrlKey || e.metaKey)) { e.preventDefault(); done(); }
          if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancel(); }
        });
        wrap.addEventListener("click", (e) => e.stopPropagation());
        host.appendChild(wrap);
        // 글자 크기: 칸 높이에 맞춘다. 한 줄 글은 칸 높이로, 여러 줄은 같은 높이에 들어가는 가장 큰 크기 (그림의 글과 비슷한 크기)
        // 서버가 그 글의 글꼴 크기(fs, 쪽 폭에 대한 비율)를 주면 그 크기 그대로 (11/28 하은 님: 칸 높이로 맞추면 근거 줄까지 높이에 들어가 글자가 커졌다)
        const fit = () => {
          if (b.fs) { inp.style.fontSize = `${Math.max(10, b.fs * W).toFixed(1)}px`; grow(); return; }
          let lo = 10, hi = Math.max(12, Math.min(44, bh * 0.8));
          for (let k = 0; k < 8; k++) { const mid = (lo + hi) / 2; inp.style.fontSize = `${mid}px`; inp.style.height = "auto"; if (inp.scrollHeight <= bh * 1.06) lo = mid; else hi = mid; }
          inp.style.fontSize = `${Math.floor(lo)}px`; grow();
        };
        fit();
        setTimeout(() => { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); document.addEventListener("mousedown", outside, true); wrap.scrollIntoView({ block: "nearest" }); }, 0);
      };
      const popover = (host, b, it) => {
        if (!it.lines) return inlineEdit(host, b, it);                        // 글은 그 자리에서 바로 고친다 (11/28 하은 님: 칸을 따로 띄우면 두 번 거친다)
        const pop = el("div", "sp-pop");
        const below = b.rect[3] < 0.62;
        pop.style.left = `${Math.min(b.rect[0], 0.48) * 100}%`;
        if (below) pop.style.top = `calc(${b.rect[3] * 100}% + 6px)`; else pop.style.bottom = `calc(${(1 - b.rect[1]) * 100}% + 6px)`;
        const inp = it.lines ? gridEditor(live && live.kind === b.kind && live.i === b.i ? live.value : it.value, b.kind, (v) => { live = { kind: b.kind, i: b.i, value: v }; })
          : el(it.multi ? "textarea" : "input", it.multi ? "sp-text" : "sp-line");
        if (!it.multi) inp.type = "text";
        if (!it.lines) {
          inp.maxLength = it.multi ? 400 : 80;
          inp.value = live && live.kind === b.kind && live.i === b.i ? live.value : it.value;
          inp.addEventListener("input", () => { live = { kind: b.kind, i: b.i, value: inp.value }; });
        }
        const done = () => { it.set(inp.value); editing = null; live = null; paintHits(); later(); };
        inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && (!it.multi || e.ctrlKey || e.metaKey)) { e.preventDefault(); done(); } if (e.key === "Escape") { e.stopPropagation(); editing = null; live = null; paintHits(); } });
        // 고치는 칸은 작게 (피드백 7차): 이름표 없이 글 칸, 그 아래 한 줄에 근거(작게)와 아이콘 둘(지우기는 빨강, 완료는 파랑)
        // 고치는 칸 (11/28 하은 님: 편집 화면이 허술해 보였다): 머리에 무엇을 고치는지와 근거, 가운데 입력란, 아래에 「삭제 · 취소 · 적용」 글자 단추
        const label = it.p && it.p.head ? "소제목" : NAME[b.kind] || "항목";
        const head = el("div", "sp-pop-h");
        head.appendChild(el("b", null, `${label} 고치기`));
        const meta = el("span", "sp-pop-meta");
        if (it.p && it.p.sources.length) meta.textContent = `근거 ${it.p.sources.join(" · ")}`;
        else if (it.lines) meta.textContent = b.kind === "chart" ? "첫 줄은 계열 이름, 아래는 항목과 수" : "첫 줄은 머리줄";
        head.appendChild(meta);
        const flag = (it.p && it.p.flag) || it.flag;
        const why = flag ? el("div", `sp-why ${flag}`, it.p && it.p.why ? `${FLAG[flag]} · ${it.p.why}` : FLAG[flag]) : null;
        const acts = el("div", "sp-pop-acts");
        if (it.drop) {
          const del = el("button", "sp-act danger"); del.type = "button"; del.append(SMI("trash", 14), el("span", null, "삭제"));
          del.addEventListener("click", () => { it.drop(); editing = null; live = null; boxes = []; paintHits(); later(); });          // 지운 뒤 새 그림이 오기 전에는 누를 자리를 비운다
          acts.appendChild(del);
        }
        acts.appendChild(el("span", "grow"));
        const cancel = el("button", "sp-act", "취소"); cancel.type = "button";
        cancel.addEventListener("click", () => { editing = null; live = null; paintHits(); });
        const ok = el("button", "sp-act primary sp-done", "적용"); ok.type = "button"; ok.addEventListener("click", done);
        acts.append(cancel, ok);
        pop.append(head, ...(why ? [why] : []), inp, acts);
        pop.addEventListener("click", (e) => e.stopPropagation());
        host.appendChild(pop);
        if (it.lines) pop.classList.add("grid");
        setTimeout(() => { const f = it.lines ? inp.querySelector("input") : inp; if (f) { f.focus(); if (f.setSelectionRange) f.setSelectionRange(f.value.length, f.value.length); } pop.scrollIntoView({ block: "nearest" }); }, 0);
      };
      // 쪽 그림 위에 누를 자리(hit)를 얹는다. 판정에 걸린 항목은 늘 노란 테두리.
      // 근거 말풍선 (11/28 하은 님: 그래프처럼 마우스를 올리면 뜬다): 항목 위에 올리면 그 항목의 근거(강의 시점 · 강의안 쪽)가 그 줄 위에 뜬다. 미리 보기 위에만 있고 올리는 PDF·학생 화면에는 없다
      // 근거 알약을 누르면 그 근거를 연다: 강의안 쪽은 그 쪽 그림, 강의 시점은 그때 교수님이 한 말 (11/28 하은 님: 마우스로 보이기만 하고 확인할 수 없었다)
      const openEvidence = (src) => {
        if (!LOADER.supplementEvidence) return;
        const slide = src.endsWith("쪽"), box = el("div", slide ? "sp-ev slide" : "sp-ev");
        box.appendChild(el("div", "sp-ev-wait", "불러오는 중"));
        openSheet(slide ? `강의안 ${src}` : `교수님 설명 ${src}`, box, slide ? "ev-slide" : null);          // 쪽 그림은 넓은 창에 (기본 640px 창에서 잘렸다)
        LOADER.supplementEvidence(videoId, src).then((d) => {
          if (d.kind === "slide") { const im = el("img", "sp-ev-img"); im.src = d.image; im.alt = `강의안 ${d.page}쪽`; box.replaceChildren(im); }
          else box.replaceChildren(el("div", "sp-ev-time", range(d.start, d.end)), el("p", "sp-ev-text", d.text));
        }).catch(() => box.replaceChildren(el("div", "sp-ev-wait", "불러오지 못했습니다")));
      };
      // 질문창의 근거 칩과 같이 (11/28 하은 님): 영상 시점은 그 영상을 새 탭으로 열어 그 장면부터, 강의안 쪽은 강의자료 크게 보기. 강좌 페이지 밖(대시보드 단독 화면)에서는 근거 창으로
      const goSource = (x) => {
        const m = /^(\d+):(\d{2})$/.exec(x), pg = /^(\d+)쪽$/.exec(x);
        if (m && LOADER.openVideo && LOADER.openVideo(videoId, Number(m[1]) * 60 + Number(m[2]))) return;
        if (pg && LOADER.openSlide && LOADER.openSlide(videoId, Number(pg[1]))) return;
        openEvidence(x);
      };
      const srcTip = (list) => {                                         // 질문창 답의 「근거」와 같은 모양: 이름표 「근거」 + 알약 (강의 시점은 재생 아이콘, 강의안은 쪽). 알약은 눌러서 연다
        const tip = el("div", "sp-src-tip");
        tip.appendChild(el("span", "sp-src-label", "근거"));
        const chips = el("span", "sp-src-chips");
        const chip = (x, cls) => {
          const c = el("button", cls, x); c.type = "button";
          c.addEventListener("click", (e) => { e.stopPropagation(); tip.remove(); goSource(x); });
          chips.appendChild(c);
          return c;
        };
        list.filter((x) => x.includes(":")).forEach((x) => chip(x, "sp-chip").prepend(SMI("play", 10)));
        list.filter((x) => x.endsWith("쪽")).forEach((x) => chip(x, "sp-chip slide"));
        tip.appendChild(chips);
        return tip;
      };
      const paintHits = () => {
        pages.querySelectorAll(".sp-hit, .sp-pop, .sp-inl").forEach((x) => x.remove());
        pages.querySelectorAll(".sp-pg").forEach((host, page) => {
          boxes.filter((b) => b.page === page).forEach((b) => {
            const it = item(b.kind, b.i);
            if (!it) return;
            const hit = el("button", "sp-hit"); hit.type = "button";
            hit.dataset.kind = b.kind; hit.dataset.i = String(b.i);
            Object.assign(hit.style, { left: `${b.rect[0] * 100}%`, top: `${b.rect[1] * 100}%`, width: `${(b.rect[2] - b.rect[0]) * 100}%`, height: `${(b.rect[3] - b.rect[1]) * 100}%` });
            const flag = (it.p && it.p.flag) || it.flag;
            if (flag) hit.classList.add("flag-" + flag);
            hit.title = it.p && it.p.sources.length ? "" : it.p && it.p.head ? "소제목" : NAME[b.kind];
            if (it.p && it.p.sources.length) hit.dataset.src = it.p.sources.join(" · ");          // 근거는 말풍선으로 (화면 시험이 읽는 자리)
            if (it.p && it.p.sources.length) {
              let tip = null;
              const place = (e) => {                                        // 마우스가 있는 곳의 그 항목 바로 아래에: 보는 자리에서 바로 읽히고 글은 가리지 않는다 (11/28 하은 님: 항목 위 왼쪽은 불편했다)
                if (!tip) return;
                const hr = host.getBoundingClientRect(), x = e.clientX - hr.left, tw = tip.offsetWidth, th = tip.offsetHeight;
                tip.style.left = `${Math.max(4, Math.min(x - 24, hr.width - tw - 4))}px`;          // 가로는 마우스를 따라간다
                const below = b.rect[3] * hr.height + 6, above = b.rect[1] * hr.height - 6 - th;          // 세로는 짚은 항목 바로 아래 (그 글을 가리지 않게), 쪽 끝이면 위
                tip.style.top = `${below + th <= hr.height - 4 ? below : Math.max(4, above)}px`;
              };
              // 항목에서 말풍선으로 마우스를 옮기는 사이 사라지지 않게: 항목을 떠나도 잠시 두고, 말풍선 위에 있으면 그대로 둔다. 말풍선 위에서는 따라 움직이지 않는다
              let hide = 0;
              const drop = () => { clearTimeout(hide); if (tip) tip.remove(); tip = null; };
              hit.addEventListener("mouseenter", (e) => {
                if (editing) return;                                          // 고치는 칸이 열려 있으면 띄우지 않는다
                clearTimeout(hide);
                if (!tip || !tip.isConnected) {
                  pages.querySelectorAll(".sp-src-tip").forEach((x) => x.remove());          // 다른 항목의 말풍선이 남아 있으면 지운다
                  tip = srcTip(it.p.sources);
                  tip.addEventListener("mouseenter", () => clearTimeout(hide));
                  tip.addEventListener("mouseleave", () => { hide = setTimeout(drop, 200); });
                  host.appendChild(tip);
                }
                place(e);
              });
              hit.addEventListener("mousemove", place);
              hit.addEventListener("mouseleave", () => { hide = setTimeout(drop, 350); });
              hit.addEventListener("click", drop);
            }
            const on = editing && editing.kind === b.kind && editing.i === b.i;
            if (on) hit.classList.add("on");
            const canMove = editMode && b.kind !== "title";                // 제목은 그 자료의 제목 자리에 둔다
            if (canMove) {
              hit.classList.add("move");
              if (selected && selected.kind === b.kind && selected.i === b.i) hit.classList.add("sel");
              const grip = el("span", "sp-grip"); hit.appendChild(grip);
              drag(hit, host, b, grip);
              hit.addEventListener("dblclick", () => { editing = { kind: b.kind, i: b.i }; paintHits(); });
            } else {
              hit.addEventListener("click", () => { editing = on ? null : { kind: b.kind, i: b.i }; paintHits(); });
            }
            host.appendChild(hit);
            if (on && !pages.querySelector(".sp-pop, .sp-inl")) popover(host, b, it);          // 여러 쪽에 같은 제목 자리가 있어도 고치는 칸은 하나만
          });
        });
      };
      // 끌어서 옮기기·크기 바꾸기: 손을 떼면 그 자리(쪽 대비 0~1)를 기억하고 서버가 그 자리 그대로 다시 그린다. 다른 쪽 위에서 놓으면 그 쪽으로 옮긴다
      const drag = (hit, host, b, grip) => {
        hit.addEventListener("pointerdown", (e) => {
          if (e.button !== 0) return;
          e.preventDefault();
          selected = { kind: b.kind, i: b.i };
          pages.querySelectorAll(".sp-hit.sel").forEach((x) => x.classList.remove("sel")); hit.classList.add("sel");
          const resize = e.target === grip;
          const W = host.clientWidth, H = host.clientHeight, sx = e.clientX, sy = e.clientY, r0 = b.rect.slice();
          let moved = false, r = r0.slice();
          hit.setPointerCapture(e.pointerId);
          const move = (ev) => {
            const dx = (ev.clientX - sx) / W, dy = (ev.clientY - sy) / H;
            if (Math.abs(ev.clientX - sx) + Math.abs(ev.clientY - sy) > 3) moved = true;
            r = resize ? [r0[0], r0[1], Math.max(r0[0] + 0.08, Math.min(1, r0[2] + dx)), Math.max(r0[1] + 0.03, Math.min(1, r0[3] + dy))]
              : [r0[0] + dx, r0[1] + dy, r0[2] + dx, r0[3] + dy];
            Object.assign(hit.style, { left: `${r[0] * 100}%`, top: `${r[1] * 100}%`, width: `${(r[2] - r[0]) * 100}%`, height: `${(r[3] - r[1]) * 100}%` });
          };
          const up = (ev) => {
            hit.removeEventListener("pointermove", move); hit.removeEventListener("pointerup", up);
            if (!moved) return;
            let page = b.page, rr = r;
            const list = [...pages.querySelectorAll(".sp-pg")];
            const under = list.find((pg) => { const q = pg.getBoundingClientRect(); return ev.clientY >= q.top && ev.clientY <= q.bottom && ev.clientX >= q.left && ev.clientX <= q.right; });          // 자리로 찾는다 (SNOWBOARD 안의 shadow DOM에서는 document.elementsFromPoint가 쪽을 못 찾는다)
            if (!resize && under && list.indexOf(under) >= 0 && list.indexOf(under) !== b.page) {          // 다른 쪽에 놓음: 그 쪽 기준으로 위치를 다시 잰다
              page = list.indexOf(under);
              const box2 = under.getBoundingClientRect(), h = r[3] - r[1], w = r[2] - r[0];
              const top = (ev.clientY - box2.top) / box2.height - h / 2;
              rr = [r[0], top, r[0] + w, top + h];
            }
            const w = rr[2] - rr[0], h = rr[3] - rr[1];
            const x0 = Math.max(0, Math.min(1 - w, rr[0])), y0 = Math.max(0, Math.min(1 - h, rr[1]));
            const spot = { page, rect: [x0, y0, x0 + w, y0 + h].map((v) => Math.round(v * 10000) / 10000) };
            if (b.kind === "box") Object.assign(st.boxes[b.i], spot); else st.layout[keyOf(b.kind, b.i)] = spot;
            later();
          };
          hit.addEventListener("pointermove", move); hit.addEventListener("pointerup", up);
        });
      };
      let pvTimer = 0, pvSeq = 0, pending = false, boxWanted = false, rev = 0, busyTimer = 0;          // pending: 새 미리 보기가 오는 중 (지금 boxes는 지난 배치) / rev: 고칠 때마다 는다
      const refresh = () => {
        pending = false;
        const b = body();
        if (!b.points.length || !b.title || !LOADER.supplementPreview) return;
        const mine = ++pvSeq; pending = true;
        clearTimeout(busyTimer); busyTimer = setTimeout(() => { if (mine === pvSeq && pending) stage.classList.add("busy"); }, 600);          // 금방 오면 흐리게 하지 않는다 (고칠 때마다 화면이 깜박이던 것)
        if (!pages.children.length && !firstWait.isConnected) stage.appendChild(firstWait);          // 고칠 때 다시 그리는 동안은 지금 그림을 흐리게 두던 그대로
        LOADER.supplementPreview(videoId, b).then((r) => {
          if (mine !== pvSeq) return;
          const imgs = r.images.map((src, i) => { const im = el("img", "sp-img"); im.src = src; im.alt = `${i + 1}쪽`; return im; });
          return Promise.all(imgs.map((im) => (im.decode ? im.decode().catch(() => {}) : Promise.resolve()))).then(() => [r, imgs]);          // 새 그림을 다 읽은 뒤에 한 번에 바꾼다: 빈 칸이 번쩍이지 않게
        }).then((got) => {
          if (!got || mine !== pvSeq) return;
          const [r, imgs] = got;
          pending = false; clearTimeout(busyTimer);
          boxes = r.boxes || []; movable = !!r.movable; editBtn.hidden = !movable;
          const old = [...pages.children];
          if (old.length === imgs.length) imgs.forEach((im, i) => old[i].replaceChildren(im));          // 쪽 수가 같으면 쪽 칸은 두고 그림만 바꾼다 (스크롤 자리·높이가 그대로)
          else pages.replaceChildren(...imgs.map((im) => { const pg = el("div", "sp-pg"); pg.appendChild(im); return pg; }));
          if (openAfter != null) { editing = openAfter; openAfter = null; }
          paintHits();
          firstWait.remove(); stage.classList.remove("busy");
          if (/^(미리 보기를|잠시 뒤에 다시)/.test(status.textContent)) status.textContent = "";          // 다시 그려졌으면 지난 실패 알림을 지운다
          if (boxWanted) { boxWanted = false; addBox(); }                              // 기다리던 글상자: 새 배치를 보고 빈 자리에 놓는다
        }).catch((e) => { if (mine !== pvSeq) return; pending = false; clearTimeout(busyTimer); boxWanted = false; firstWait.remove(); stage.classList.remove("busy"); status.textContent = e && e.status === 429 ? "잠시 뒤에 다시 그립니다" : "미리 보기를 그리지 못했습니다"; if (e && e.status === 429) later(); });
      };
      const later = () => {
        unsaved = true; rev++; pending = true;
        if (/^(업로드했습니다|삭제했습니다|미리 보기를)/.test(status.textContent)) status.textContent = "";          // 고치기 시작하면 지난 알림을 지운다 (올린 것처럼 보이던 것)
        clearTimeout(pvTimer); pvTimer = setTimeout(refresh, 500);
      };
      // 아래 단추: 아이콘 옆에 이름을 붙인다 (하은 님 11/28: 아이콘만으로는 무엇을 하는 단추인지 눌러 봐야 알았다. 피드백 3차의 「아이콘만」을 바꿈), 오른쪽 끝에 「업로드」
      const foot = el("div", "sp-foot");
      // 「항목 추가」 (11/28 하은 님): 누르면 바로 위에 글·표·그래프를 고르는 작은 메뉴 (따로 뺀 단추를 두지 않는다). 표·그래프는 하나씩, 원본 스타일로 그릴 때만
      const addText = () => { if (st.points.length >= 16) return; st.points.push({ text: "새 항목", sources: [], keys: [] }); openAfter = { kind: "point", i: st.points.length - 1 }; boxes = []; paintHits(); later(); };
      const addTable = () => { if (st.table) return; st.table = { header: ["구분", "내용"], rows: [["", ""], ["", ""]] }; openAfter = { kind: "table", i: 0 }; later(); };
      const addChart = () => { if (st.chart) return; st.chart = { type: "bar", title: "", labels: ["항목 1", "항목 2", "항목 3"], series: [{ name: "값", values: [1, 2, 3] }], unit: "" }; openAfter = { kind: "chart", i: 0 }; later(); };
      const addMenu = el("div", "sp-addmenu"); addMenu.hidden = true; addMenu.setAttribute("role", "menu");
      const closeAdd = () => { addMenu.hidden = true; addBtn.classList.remove("on"); document.removeEventListener("click", outsideAdd, true); };
      const outsideAdd = (e) => { if (!addMenu.contains(e.target) && e.target !== addBtn && !addBtn.contains(e.target)) closeAdd(); };
      const addBtn = button("항목 추가", () => {
        if (!addMenu.hidden) { closeAdd(); return; }
        const opt = (label, icon, fn, ok, why) => { const b = el("button", "sp-addopt"); b.type = "button"; b.setAttribute("role", "menuitem"); b.append(SMI(icon, 15), el("span", null, label)); if (!ok) { b.disabled = true; b.title = why; } b.addEventListener("click", () => { closeAdd(); fn(); }); return b; };
        addMenu.replaceChildren(
          opt("텍스트", "list", addText, st.points.length < 16, "항목이 너무 많습니다"),
          opt("표", "table", addTable, movable && !st.table, st.table ? "표는 하나만 넣습니다" : "이 강의는 표를 그릴 수 없습니다"),
          opt("그래프", "chart", addChart, movable && !st.chart, st.chart ? "그래프는 하나만 넣습니다" : "이 강의는 그래프를 그릴 수 없습니다"));
        addMenu.hidden = false; addBtn.classList.add("on");
        setTimeout(() => document.addEventListener("click", outsideAdd, true), 0);
      }, "ghost", "plus");
      // 편집 모드: PPT처럼 끌어서 옮기고 모서리로 크기를 바꾸고 글상자를 더한다(두 번 누르면 글 고치기). 원본 스타일로 그릴 때만 된다
      const addBox = () => {                                                // 빈 자리에: 마지막 내용 아래가 남는 첫 쪽, 없으면 새 쪽 (첫 쪽 아래에 억지로 겹쳐 넣던 것)
        if (st.boxes.length >= 10) return;
        if (pending) { boxWanted = true; return; }                          // 지우거나 더한 직후: 지난 배치로 자리를 잡으면 내용 위나 같은 자리에 겹쳤다. 새 미리 보기가 오면 놓는다
        const used = boxes.filter((x) => x.kind !== "title").concat(st.boxes);
        const n = Math.max(1, ...used.map((x) => x.page + 1));
        const lastOf = (pg) => Math.max(0.16, ...used.filter((x) => x.page === pg).map((x) => x.rect[3]));
        let page = [...Array(n).keys()].find((pg) => lastOf(pg) <= 0.8);
        if (page == null) page = Math.min(7, n);
        const y0 = Math.min(0.86, page < n ? lastOf(page) + 0.02 : 0.2);          // 여덟 쪽이 모두 찼어도 쪽 밖으로 나가지 않는다
        st.boxes.push({ text: "글상자", page, rect: [0.12, y0, 0.7, y0 + 0.07] }); openAfter = { kind: "box", i: st.boxes.length - 1 }; later();
      };
      const boxBtn = button("글상자 추가", addBox, "ghost", "plus");
      const autoBtn = button("자동 배치로", () => { st.layout = {}; selected = null; later(); }, "ghost", "align");          // 새로 고침 아이콘은 「다시 만들기」처럼 보였다 (피드백 7차)
      const editBtn = button("편집", () => {
        editMode = !editMode; selected = null; editing = null;
        box.classList.toggle("editing", editMode); editBtn.classList.toggle("on", editMode);
        editBtn.title = editMode ? "편집 끝내기" : "편집"; editBtn.setAttribute("aria-label", editBtn.title); editBtn.lastChild.textContent = editBtn.title;
        addBtn.hidden = editMode; boxBtn.hidden = !editMode; autoBtn.hidden = !editMode;
        paintHits();
      }, "ghost", "move");
      editBtn.hidden = true; boxBtn.hidden = true; autoBtn.hidden = true;
      let dropArmed = 0, dropAt = 0;
      const dropBtn = button("삭제", () => {          // 올린 보충 자료를 학생 화면에서 지운다 (이름은 「내리기」였다. 하은 님 11/28: 「삭제」가 더 바로 읽힌다. 「보충 자료 삭제」는 길었다)
        if (box.classList.contains("remaking")) return;
        if (!dropArmed) {                                                    // 한 번 더 눌러야 내린다 (본 학생·북마크·관련 질문이 함께 지워진다, 피드백 7차 점검)
          dropAt = Date.now();
          dropArmed = setTimeout(() => { dropArmed = 0; dropBtn.classList.remove("armed"); if (status.textContent === "한 번 더 누르면 삭제합니다") status.textContent = ""; }, 4000);
          dropBtn.classList.add("armed"); status.textContent = "한 번 더 누르면 삭제합니다"; return;
        }
        if (Date.now() - dropAt < 700) return;                                // 빠르게 두 번 누른 것(더블 클릭)은 한 번으로 본다: 안내를 읽기도 전에 내려갔다
        clearTimeout(dropArmed); dropArmed = 0; dropBtn.classList.remove("armed");
        LOADER.supplementDelete(d.id).then((r) => { if (r && r.removed === false) throw new Error("gone"); unsaved = false; status.textContent = "삭제했습니다"; onChange(null); d.id = null; curId = null; save.textContent = "업로드"; sync(); }).catch(() => { status.textContent = "삭제하지 못했습니다"; });
      }, "ghost danger", "trash");          // 다른 아이콘과 같은 색 (하은 님 11/27), 한 번 누르면 빨갛게 채워 한 번 더 누르게
      const save = button(d.id ? "다시 업로드" : "업로드", () => {
        if (box.classList.contains("remaking")) return;                      // 새 초안을 기다리는 중: 지금 것을 올리면 올린 것과 화면이 어긋난다
        if (editing && live && live.kind === editing.kind && live.i === editing.i) { const it = item(editing.kind, editing.i); if (it) it.set(live.value); editing = null; live = null; paintHits(); }          // 열린 칸에 쓰던 글도 올린다 (완료를 누르지 않고 올리면 예전 글이 올라가던 것)
        const b = body();
        if (!b.points.length || !b.title) { status.textContent = "내용이 비었습니다"; return; }
        const open_ = st.points.some((p) => p.flag === "unsupported") || ((st.table || {}).flags || []).includes("unsupported");
        if (open_) {
          const f = pages.querySelector(".sp-hit.flag-unsupported");
          if (f) { status.textContent = "확인이 필요한 항목이 있습니다"; f.scrollIntoView({ block: "center", behavior: "smooth" }); return; }
          // 미리 보기에 누를 자리가 없는 항목이 판정에 걸렸다: 찾을 수 없어 영영 올리지 못하던 것. 그 항목을 이름으로 보이고 여기서 확인한다
          const hidden = st.points.map((p, i) => (p.flag === "unsupported" ? i : -1)).filter((i) => i >= 0);
          const what = hidden.length ? st.points[hidden[0]].text : "표";
          const ok = button("확인", () => {
            hidden.forEach((i) => { st.points[i].flag = null; });
            if (st.table && st.table.flags) st.table.flags = st.table.flags.map((x) => (x === "unsupported" ? null : x));
            status.textContent = ""; paintHits();
          }, "ghost quiet", null);
          status.replaceChildren("확인이 필요한 항목이 있습니다: ", el("b", null, `「${what.length > 24 ? what.slice(0, 24) + "…" : what}」`), " ", ok);
          return;
        }          // 근거에서 확인되지 않은 항목은 교수자가 눌러 확인(완료)하거나 고치거나 지워야 올라간다
        save.disabled = true;
        const at = rev;
        LOADER.supplementSave(videoId, chosenFor(d), { ...b, hints: chosenFor(d).map((l) => hintFor(l, d)) })          // 다룬 주제의 질문도 함께: 다시 열 때 지금 이름으로 잇는다
          .then((r) => {
            d.topics = chosenFor(d).map((l) => hintFor(l, d)); d.label = chosenFor(d).join(" · ");
            d.id = r.id; curId = r.id; save.textContent = "다시 업로드"; sync(); onChange({ id: r.id, label: chosenFor(d).join(" · "), labels_now: chosenFor(d).slice(), topics: d.topics, views: r.views || 0, ...JSON.parse(JSON.stringify(b)) });
            if (rev !== at) { status.textContent = "업로드했습니다. 그 뒤에 고친 내용은 다시 올려야 합니다"; return; }          // 올리는 사이에 고쳤다: 닫지 않는다 (고친 내용이 말없이 사라지던 것)
            unsaved = false; status.textContent = "업로드했습니다";
            setTimeout(() => {
              if (rev !== at) return;
              clearTimeout(pvTimer);
              const bk = box.closest(".sheet-back"); if (bk && bk.closeSheet) bk.closeSheet(); else closeSheets();          // 이 시트만 닫는다
              flash("보충 자료를 올렸습니다");
            }, 400);
          })          // 복사본을 넘긴다: 올린 뒤의 고침이 올린 것처럼 보이지 않게
          .catch(() => { status.textContent = "업로드하지 못했습니다"; })
          .finally(() => { save.disabled = false; });
      }, "primary", null);
      const sync = () => { dropBtn.hidden = !d.id; };
      [editBtn, boxBtn, autoBtn, addBtn, dropBtn].forEach(named);
      const addWrap = el("span", "sp-addwrap"); addWrap.append(addMenu, addBtn);
      foot.append(status, el("span", "grow"), editBtn, boxBtn, autoBtn, addWrap, dropBtn, save);
      sync();
      box.append(topicRow, stage, foot);
      refresh();
    };
    // 고를 수 있는 주제: 리포트의 「많이 나온 주제」와 같은 상위 5개 (11/28 하은 님) 중 질문이 둘 이상인 것, 그리고 이미 고른 것 (한 명만 물은 주제는 내밀지 않는다, 피드백 4차)
    const topicChoices = (chosen) => { const top = clusters.slice(0, SHOW_TOPICS).filter((t) => (t.size || 0) >= 2); return [...top, ...clusters.filter((t) => chosen.includes(t.label) && !top.includes(t))].sort((a, b) => (b.size || 0) - (a.size || 0)); };          // 질문이 많은 순 (11/28 하은 님: 이미 고른 주제가 뒤에 붙어 순서의 기준이 보이지 않았다)
    // 1단계 (피드백 7차): 주제를 먼저 정하고, 「초안 만들기」를 눌러야 모델이 초안을 쓴다 (주제를 바꿀 때마다 크레딧이 들지 않게)
    const pick = (initial) => {
      const sel = initial.filter((l) => clusters.some((c) => c.label === l));
      const row = el("div", "sp-topics sp-pick"), go = button("초안 만들기", () => make(sel.slice()), "primary", null);
      const paint = () => {
        const chips = el("div", "sp-chips"); row.replaceChildren(el("span", "sp-k", "다룰 주제"), chips);
        topicChoices(sel).forEach((t) => {
          const on = sel.includes(t.label);
          const chip = el("button", "sp-tchip" + (on ? " on" : ""), `${t.label} ${t.size}`); chip.type = "button";
          chip.addEventListener("click", () => { if (on) sel.splice(sel.indexOf(t.label), 1); else sel.push(t.label); paint(); });
          chips.appendChild(chip);
        });
        go.disabled = !sel.length;
      };
      paint();
      const foot = el("div", "sp-foot"); foot.append(el("span", "grow"), go);
      box.replaceChildren(row, foot);
    };
    const make = (labels) => {
      const want = (labels || picks).slice(0, SHOW_TOPICS);
      const use = want.length ? want : clusters.slice(0, 2).map((c) => c.label);          // 이름이 바뀐 주제도 그대로 보낸다: 서버가 고를 때의 질문으로 지금 묶음을 찾는다 (예전에는 빼고, 하나도 안 남으면 말없이 위의 두 주제로 만들었다)
      const prevD = box.querySelector(".sp-stage") ? lastD : null;
      const kept = !!box.querySelector(".sp-stage");                              // 다시 만들 때는 지금 시트를 두고 기다린다: 실패해도 고친 초안이 사라지지 않는다
      const st0 = box.querySelector(".sp-status");
      const STEPS = ["질문과 근거를 모으는 중", "보충 자료를 쓰는 중", "근거와 맞는지 확인하는 중", "강의자료 모양으로 그리는 중"];
      let over = null;
      if (kept) {                                                                     // 다시 만들 때도 처음과 같은 큰 그림: 미리 보기 자리를 덮고 강의자료 쪽에 줄이 써진다 (11/28 하은 님: 작은 카드는 재미가 없었다)
        box.classList.add("remaking"); if (st0) st0.textContent = "";
        over = loading(STEPS, "lg", "page", 6000); over.classList.add("sp-over", "big");
        const stg = box.querySelector(".sp-stage");
        if (stg) Object.assign(over.style, { top: `${stg.offsetTop}px`, left: `${stg.offsetLeft}px`, width: `${stg.offsetWidth}px`, height: `${stg.offsetHeight}px` });
        box.appendChild(over);
      }          // 다시 만들 때도 마스코트와 단계 (상태 줄 한 마디로는 어디까지 왔는지 몰랐다)
      else box.replaceChildren(loading(STEPS, "lg", "page", 6000));          // 미리 보기와 같은 크기의 쪽 그림 (피드백 7차: 작은 그림은 크기가 애매했다)
      making = true;
      const settle = () => { making = false; const bk = box.closest(".sheet-back"); if (bk && bk.unask) bk.unask(); };
      LOADER.supplementDraft(videoId, use, use.map((l) => hintFor(l, prevD))).then((d) => {
        settle();
        if (!box.isConnected) return;                                               // 기다리다 닫았다: 떼어 낸 시트에 그리지 않는다 (미리 보기 요청도 나가지 않게)
        box.classList.remove("remaking"); status.textContent = ""; form({ ...d, id: curId }); unsaved = true;
        status.title = "";
        if (d.missing && d.missing.length) status.textContent = `「${d.missing.join("」, 「")}」 주제는 질문이 다시 묶여 찾지 못했습니다`;          // 빠진 주제를 말없이 넘기지 않는다
        // 강의에서 다루지 않은 질문(초안에 쓰지 않은 것)은 알리지 않는다 (11/28 하은 님: 개수만 보여서 왜 있는지 알 수 없었다)
      }).catch((e) => {
        settle();
        if (e && e.status === 404 && box.isConnected) {                            // 고른 주제를 하나도 찾지 못했다 (질문이 다시 묶였다): 지금 주제에서 다시 고르게
          if (over) over.remove();
          box.classList.remove("remaking");
          if (!kept) { pick([]); status.textContent = "고른 주제를 찾지 못했습니다. 다시 골라 주세요"; box.querySelector(".sp-foot").prepend(status); return; }
          if (st0) st0.textContent = "고른 주제를 찾지 못했습니다. 다시 골라 주세요";
          return;
        }
        if (over) over.remove();          // 상태 줄은 시트 내내 같은 요소다: 다시 만들기가 끝나면 「새 초안을 만드는 중」을 지운다
        box.classList.remove("remaking");
        if (kept) { if (st0) st0.textContent = "만들지 못했습니다"; return; }
        box.replaceChildren(el("p", "empty", "만들지 못했습니다"), button("다시 만들기", () => make(use), "ghost", null));
      });
    };
    if (saved) form({ ...saved, labels: savedLabels(saved) }); else pick(picks);
    openSheet("보충 자료", box, "wide", () => (making ? ["초안을 만드는 중입니다", "기다리기"] : unsaved || !!box.querySelector(".sp-pop, .sp-inl")));          // 열린 고치는 칸의 글도 아직 반영 전이다
  }

  // 올린 보충 자료: 주차 · 주제 · 제목 · 연 학생 수 (학기말 리포트). 주차가 같으면 주차는 한 번만.
  function supplementCard(list) {
    const card = el("section", "card");
    card.appendChild(headRow("올린 보충 자료", null));
    list.forEach((s) => {
      const r = el("div", "sup-row");
      r.append(el("span", "sup-wk", s.week != null ? `${s.week}주` : ""), el("span", "sup-nm", s.title), el("span", "sup-tp", s.label));          // 연 학생 수는 쓰지 않는다 (피드백 3차)
      card.appendChild(r);
    });
    return card;
  }

  // 강의 밖 질문: 강의 자료에 없어 일반 설명으로 답한(또는 Q&A로 안내한) 질문만 주제별로. 첫 화면에 두지 않고 「많이 나온 주제」 머리의 작은 단추로 연다.
  // 보충 자료 분석: 마스코트 말풍선의 「분석 보기」가 여는 팝업 (숫자 칸, 관련 질문, 자료 열기).
  // 본 학생·북마크·관련 질문, 올리기 전과 뒤(교수 대응 뒤의 변화, A-3: 관찰이지 이해도의 증명이 아니다), 관련 질문 목록, 자료 열기
  function metricsSheet(p) {
    const box = el("div", "mx");
    const strip = statStrip([["본 학생", String(p.views || 0), "명", true], ["북마크", String(p.saves || 0), "개"], ["관련 질문", String(p.related || (p.questions || []).length), "건"]]);
    strip.classList.add("mx-strip");
    box.appendChild(strip);
    const qs = p.questions || [];
    if (qs.length) {
      const card = el("section", "card mx-card");
      card.appendChild(headRow("관련 질문", el("span", "chart-unit", `${qs.length}건`)));
      const list = el("div", "td-body");
      qs.forEach((q) => list.appendChild(el("div", "tq", q.text)));
      card.appendChild(list);
      box.appendChild(card);
    }
    if (OPEN_SUP) {
      const foot = el("div", "mx-foot"), open = OPEN_SUP;
      foot.appendChild(button("자료 열기", () => { closeSheets(); open(); }, "", "file"));
      box.appendChild(foot);
    }
    openSheet(`「${p.title}」 분석`, box);
  }

  function outsideSheet(list, videoId) {
    const box = el("div", "all-list out");
    list.forEach((c) => {
      const r = el("div", "all-row"), top = el("div", "all-top");
      top.append(el("b", null, c.label), el("span", "all-n", `${c.size}건`));
      r.appendChild(top);
      c.examples.forEach((q) => r.appendChild(el("div", "all-q", q)));
      box.appendChild(r);
    });
    openSheet(`강의 외 질문 ${list.reduce((n, c) => n + c.size, 0)}`, box, "drawer");          // 「전체 보기」와 같은 자리에서 (같은 종류의 목록인데 이것만 가운데 창이었다)
  }

  // 리포트를 PDF로 저장: 보이지 않는 틀 안에 대시보드와 같은 모양의 인쇄용 문서(A4 한 장)를 만들고 인쇄 창을 연다(「PDF로 저장」을 고르면 된다). 서버나 라이브러리가 필요 없다.
  // 인쇄용 틀: 글꼴·A4 여백·공통 모양(머리글, 숫자 칸, 카드, 막대)을 넣은 보이지 않는 문서. 주간 리포트와 학기말 리포트가 같이 쓴다.
  // 학기말 리포트의 주제 칸 (화면·PDF가 같이 쓴다): 상위 5개 주제와 그 주제의 실제 학생 질문(topic_details).
  // 분석·제안 문장은 주제에 떼어 붙이지 않고 「학기 리포트」에 모두 보인다 (11/28 하은 님: 분석이 중요한데 한 줄 요약만 남았다)
  function semesterTopics(d) {
    const det = Object.fromEntries((d.topic_details || []).map((t) => [t.label, t]));
    const tx = d.text || {};
    return { top: (d.topics || []).slice(0, SHOW_TOPICS).map((t) => ({ ...t, asked: (det[t.label] || {}).asked || [], titles: (det[t.label] || {}).titles || [] })),
      rep: new Set((d.repeat_topics || []).map((t) => t.label)), summary: tx.summary || "",
      rows: (tx.topics || []).length ? tx.topics.map((t) => ({ label: t.topic, asked: t.asked, sg: t.suggestion })) : semesterRows(tx.analysis || [], tx.suggestions || []).map((r) => ({ ...r, asked: r.asked + (r.want ? ` ${r.want}` : "") })) };          // 서버가 주제마다 나눠 준 것(SEMESTER_VERSION 7), 예전 저장분은 문장에서 나눈다
  }

  // 분석·제안 줄글을 주제 | 물은 것 | 제안 표로 (11/28 하은 님: 줄글 나열은 한눈에 안 들어온다). 문장은 버리지 않는다:
  // 분석 「주제: X — 물은 것. 원한 것.」, 제안 「「X」은 …」에서 주제 이름을 떼어 같은 이름끼리 한 줄에 둔다. 이름을 못 찾은 문장은 주제 칸을 비운 줄로.
  function semesterRows(analysis, suggestions) {
    const key = (x) => String(x || "").replace(/\s+/g, "");
    const rows = [];
    analysis.forEach((line) => {
      const m = String(line).match(/^\s*(?:주제\s*[:：]\s*)?(.{1,30}?)\s*[—–]\s*(.+)$/);
      const body = m ? m[2] : String(line), cut = body.search(/[.?!]\s/);
      rows.push({ label: m ? m[1].replace(/[.。]$/, "") : "", asked: cut > 0 ? body.slice(0, cut + 1) : body, want: cut > 0 ? body.slice(cut + 2).trim() : "", sg: "" });
    });
    suggestions.forEach((line) => {
      const m = String(line).match(/^\s*「([^」]{1,30})」\s*(?:은|는|을|를|의|에서|에)?\s*(.+)$/);
      const hit = m && rows.find((r) => !r.sg && key(r.label) === key(m[1]));
      if (hit) hit.sg = m[2];
      else rows.push({ label: m ? m[1] : "", asked: "", want: "", sg: m ? m[2] : String(line) });
    });
    return rows;
  }

  // 「이번 주 리포트」 카드 (11/28 하은 님: 화면과 PDF가 달랐다): PDF와 같은 내용(요약, 복습 구간, 수업에서 다룰 것, 토의 질문)을 화면에도 둔다.
  // 리포트 글은 서버가 질문 묶음마다 한 번 만들고 저장해 둔다(report.cached): 처음 한 번만 몇 초 걸리고 그다음은 바로 나온다.
  function weekReportCard(loader, videoId, isLive) {
    const card = el("section", "card wrep");
    card.append(el("h2", "h2", "이번 주 리포트"), loading(["질문을 읽는 중", "요약을 쓰는 중", "토의 질문을 고르는 중"], "sm"));
    const draw = (r, sugg) => {
      const parts = [el("h2", "h2", "이번 주 리포트")];
      const tx = (r && r.text) || {};
      if (tx.summary) parts.push(el("p", "wr-lead", tx.summary));
      const row = (k, content) => { const rw = el("div", "wr-row"); rw.append(el("div", "wr-k", k), content); parts.push(rw); };
      const items = sugg && sugg.items ? sugg.items.slice(0, 3) : [];
      if (items.length) {
        const box = el("div", "wr-wins");
        items.forEach((it) => { const w = el("div", "wr-win"); w.append(el("b", null, it.window), el("span", null, `${it.count}건 · ${it.topics.slice(0, 2).join(", ")}${it.pages && it.pages.length ? ` · 슬라이드 ${it.pages.join(", ")}쪽` : ""}`)); box.appendChild(w); });
        row("복습 구간", box);
      }
      const concepts = ((tx.prep || {}).concepts || []).slice(0, 4);
      if (concepts.length) { const box = el("div", "wr-chips"); concepts.forEach((t) => box.appendChild(el("span", "chip", t))); row("수업에서 다룰 것", box); }
      const disc = ((tx.prep || {}).discussion || []).slice(0, 3);
      if (disc.length) { const ol = el("ol", "wr-qs"); disc.forEach((t) => ol.appendChild(el("li", null, t))); row("토의 질문", ol); }
      card.replaceChildren(...parts);
    };
    const go = () => {
      card.replaceChildren(el("h2", "h2", "이번 주 리포트"), loading(["질문을 읽는 중", "요약을 쓰는 중", "토의 질문을 고르는 중"], "sm"));
      Promise.all([loader.report(videoId), loader.suggestions(videoId).catch(() => null)])
        .then(([r, sugg]) => { if (isLive()) { draw(r, sugg); card.dataset.ready = "1"; weekReportCard.last = { videoId, r, sugg }; } })
        .catch((e) => { if (isLive()) card.replaceChildren(el("h2", "h2", "이번 주 리포트"), failed(e, go)); });
    };
    if (loader.report && loader.suggestions) go(); else card.hidden = true;
    return card;
  }

  function printFrame(docTitle) {
    const f = document.createElement("iframe");
    f.setAttribute("data-sm-print", "1");
    f.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden";
    document.body.appendChild(f);
    const d = f.contentDocument;
    d.open(); d.write("<!doctype html><meta charset='utf-8'><title></title>"); d.close();
    d.title = docTitle;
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
      .axis { position: relative; height: 12pt; margin-top: 3pt; font-size: 8.5pt; color: #697284; } .axis span { position: absolute; transform: translateX(-50%); white-space: nowrap; } .axis span:first-child { transform: none; }
      .trow { display: grid; grid-template-columns: 34% 1fr 36pt; gap: 10pt; align-items: center; padding: 3.5pt 0; }
      .trow .nm { font-weight: 600; font-size: 10pt; }
      .trow.sup { grid-template-columns: 1fr 40%; } .trow.plain { grid-template-columns: 1fr 36pt; } .trow .tp { font-size: 9.5pt; color: #4a5262; }
      .trow .bar { height: 6pt; border-radius: 3pt; background: #eef1f5; overflow: hidden; } .trow .bar i { display: block; height: 100%; background: #0b63d9; border-radius: 3pt; }
      .trow .ct { text-align: right; font-size: 9.5pt; color: #4a5262; font-variant-numeric: tabular-nums; }
      .lead { margin: 0 0 4pt; font-size: 11pt; line-height: 1.65; }
      .rrow { display: grid; grid-template-columns: 78pt 1fr; gap: 12pt; padding: 8pt 0; border-top: 1px solid #e3e8ee; }
      .rrow .k { font-size: 9pt; font-weight: 700; color: #697284; padding-top: 1pt; }
      .win { display: flex; gap: 10pt; align-items: baseline; padding: 1.5pt 0; font-size: 9.5pt; color: #4a5262; } .win b { color: #0a4fb0; font-size: 10pt; min-width: 62pt; font-variant-numeric: tabular-nums; }
      .chips { display: flex; flex-wrap: wrap; gap: 5pt; } .chip { padding: 2pt 9pt; border-radius: 99pt; background: rgba(11,99,217,.09); color: #0a4fb0; font-weight: 600; font-size: 9.5pt; }
      .qs { margin: 0; padding: 0; list-style: none; counter-reset: q; } .qs li { counter-increment: q; position: relative; padding: 1.5pt 0 1.5pt 16pt; font-size: 9.5pt; color: #4a5262; }
      .qs li::before { content: counter(q); position: absolute; left: 0; top: 2.5pt; width: 11pt; height: 11pt; border-radius: 50%; background: #eef1f5; color: #697284; font-size: 7.5pt; font-weight: 700; text-align: center; line-height: 11pt; }
      .tchips { display: flex; flex-wrap: wrap; gap: 5pt; } .tchip { padding: 2pt 9pt; border-radius: 99pt; background: #f4f6f9; font-size: 9.5pt; font-weight: 600; } .tchip.rep { background: rgba(11,99,217,.09); color: #0a4fb0; } .tchip b { margin-left: 4pt; font-weight: 700; color: #697284; }
      .tnote { margin: 0 0 3pt; padding-left: 12pt; font-size: 9.5pt; color: #4a5262; line-height: 1.5; } .tnote.sg { color: #0a4fb0; }
      .bul { margin: 0; padding-left: 14pt; } .bul li { margin: 3pt 0; font-size: 10pt; }
      .srt-r { display: grid; grid-template-columns: 70pt 1fr 10pt 1fr; gap: 9pt; padding: 6pt 0; border-top: 1px solid #e3e8ee; font-size: 9.5pt; line-height: 1.5; color: #1a2233; }
      .srt-h { font-size: 8.5pt; font-weight: 700; color: #697284; padding: 5pt 0 3pt; } .srt-t { font-weight: 700; } .srt-a b { font-weight: 700; }
      .srt-arr { color: #a0a8b8; } .srt-s { color: #4a5262; } .srt-s b { color: #0a4fb0; font-weight: 700; }
`;
    d.head.appendChild(st);
    const mk = (tag, cls, text, parent) => { const e = d.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; (parent || d.body).appendChild(e); return e; };
    const img = d.createElement("img"); img.src = `${ASSET}img/mascot-prof.png`; img.alt = "";
    const header = (title, sub, synthetic) => {                            // 마스코트 · SNOW:MATE · 제목 · 종류와 날짜 (· 가상 데이터)
      const head = mk("div", "head"); head.appendChild(img);
      const hb = mk("div", null, null, head);
      mk("div", "eyebrow", "SNOW:MATE", hb); mk("h1", null, title, hb);
      mk("div", "sub", `${sub} · ${new Date().toLocaleDateString("ko-KR", { year: "numeric", month: "long", day: "numeric" })}`, hb);
      mk("span", "grow", null, head);
      if (synthetic) mk("span", "tag", "가상 데이터", head);
    };
    const tilesOf = (items) => {
      const tiles = mk("div", "tiles");
      items.forEach(([l, n, u, main]) => { const t = mk("div", "tile" + (main ? " main" : ""), null, tiles); mk("div", "l", l, t); const nn = mk("div", "n", n, t); mk("small", null, u, nn); });
      return tiles;
    };
    const finish = () => {
      const done = () => { try { f.remove(); } catch (e) { /* 이미 지워짐 */ } };
      f.contentWindow.addEventListener("afterprint", done);
      const go = () => { f.contentWindow.focus(); f.contentWindow.print(); };
      const imgReady = img.decode ? img.decode().catch(() => {}) : Promise.resolve();
      const fit = () => {                                                   // 인쇄 폭(A4에서 여백을 뺀 약 688px)으로 높이를 재서, 한 장(약 1000px)보다 길면 그만큼 줄인다
        f.style.width = "688px"; f.style.height = "1200px";
        const h = d.body.offsetHeight;
        if (h > 1000) d.body.style.zoom = String(Math.max(0.6, 1000 / h));
      };
      Promise.all([d.fonts && d.fonts.ready ? d.fonts.ready : Promise.resolve(), imgReady]).then(() => { fit(); setTimeout(go, 150); });          // 글꼴과 그림이 준비된 뒤에 연다 (아니면 빠진 채 인쇄된다)
      setTimeout(done, 120000);
    };
    return { d, mk, header, tilesOf, finish };
  }

  // 인쇄용 「올린 보충 자료」 칸: 제목 · 주제 (학기말이면 주차도). 연 학생 수는 화면과 같이 쓰지 않는다
  function supRows(mk, list, withWeek) {
    const c = mk("div", "card"); mk("h2", null, "올린 보충 자료", c);
    list.forEach((s) => {
      const row = mk("div", "trow sup", null, c);
      mk("span", "nm", `${withWeek && s.week != null ? `${s.week}주 · ` : ""}${s.title}`, row);
      mk("span", "tp", s.label, row);
    });
  }

  function printReport(meta, data, sugg, r, sups) {
    const { d, mk, header, tilesOf, finish } = printFrame("학생 질문 리포트");
    const rate = data.total ? Math.round((data.answered / data.total) * 100) : 0;
    header(meta.title || "학생 질문 리포트", "학생 질문 리포트", data.synthetic);
    tilesOf([["질문", String(data.total), "건", true], ["강의에서 답한 비율", String(rate), "%"], ["Q&A에 남긴 질문", String(meta.forwarded), "건"]]);          // 보충 자료 칸은 없다 (피드백 4차: 분석은 마스코트의 「분석 보기」에서)

    if (data.heatmap.length) {                                            // 질문이 몰린 구간: 대시보드와 같은 막대 그래프 (상위 3개는 건수 표시)
      const c = mk("div", "card"); mk("h2", null, "질문이 몰린 구간", c);
      const bin = data.bin_sec, byStart = Object.fromEntries(data.heatmap.map((b) => [b.start, b.count]));
      const last = data.heatmap[data.heatmap.length - 1].start, duration = Math.max(data.duration_sec || 0, last + bin), max = Math.max(...data.heatmap.map((b) => b.count));
      const ranked = [...data.heatmap].sort((a, b) => b.count - a.count || a.start - b.start), cut = (ranked[2] || {}).count;
      const top = ranked.filter((b, i) => i < 3 || (cut && b.count === cut)).slice(0, 5).map((b) => b.start);          // 3위와 같은 건수는 함께 진하게 (같은 높이인데 하나만 연하면 틀려 보인다)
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
      const ax = mk("div", "axis", null, c); ticks(n * bin).forEach((t) => { const s = mk("span", null, fmt(t), ax); s.style.left = `${((t / bin) * (bw + gap) / W) * 100}%`; });
    }

    if (data.clusters.length) {                                           // 많이 나온 주제
      const c = mk("div", "card"); mk("h2", null, "많이 나온 주제", c);
      data.clusters.slice(0, SHOW_TOPICS).forEach((x) => {                // 화면과 같이 막대 없이 이름과 건수, 화면에 보이는 수만큼 (하은 님 11/27·28)
        const row = mk("div", "trow plain", null, c); mk("span", "nm", x.label, row);
        mk("span", "ct", `${x.size}건`, row);
      });
    }

    if (sups && sups.length) supRows(mk, sups, false);                       // 이 강의에 올린 보충 자료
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
    finish();
  }

  // 학기말 리포트를 PDF로: 화면과 같은 순서(숫자, 주차별 질문, 질문이 많았던 영상, 주제, 분석, 제안)로 A4 한 장. 이미 받은 데이터만 쓴다(모델을 부르지 않는다).
  function printSemester(sd, courseTitle, titleOf) {
    const { d, mk, header, tilesOf, finish } = printFrame("학기말 리포트");
    header(courseTitle || "학기말 리포트", "학기말 리포트", sd.synthetic);
    tilesOf([["질문", String(sd.questions), "건", true], ["강의에서 답한 비율", String(sd.rate), "%"], ["질문이 있었던 영상", String(sd.videos.length), `/ ${sd.videos_total}개`]]);
    if (sd.weeks && sd.weeks.length) {                                    // 주차별 질문: 진한 파랑은 답함, 위쪽 연한 파랑은 강의 밖
      const c = mk("div", "card"); mk("h2", null, "주차별 질문", c);
      const n = sd.weeks.length, W = 700, H = 96, PT = 16, slot = W / n, bw = Math.min(56, slot - 8), max = Math.max(...sd.weeks.map((w) => w.questions));          // 주차 칸은 폭 전체에 고르게, 막대는 칸 가운데 (주차가 적어도 막대가 넓어지지 않게)
      const NS = "http://www.w3.org/2000/svg", svg = d.createElementNS(NS, "svg");
      svg.setAttribute("viewBox", `0 0 ${W} ${H + 14}`); svg.setAttribute("width", "100%"); svg.style.display = "block";
      const node = (tag, attrs, text) => { const e = d.createElementNS(NS, tag); Object.entries(attrs).forEach(([k, v]) => e.setAttribute(k, String(v))); if (text != null) e.textContent = text; svg.appendChild(e); };
      sd.weeks.forEach((w, i) => {
        const x = i * slot + (slot - bw) / 2, h = Math.max(4, (w.questions / max) * (H - PT)), uh = w.questions ? h * (w.unanswered / w.questions) : 0;
        node("rect", { x, y: H - h, width: bw, height: h, rx: 3, fill: "#0b63d9" });
        if (uh) node("rect", { x, y: H - h, width: bw, height: uh, rx: 3, fill: "#8fb4ee" });
        node("text", { x: x + bw / 2, y: H - h - 4, "text-anchor": "middle", "font-size": 10, "font-weight": 700, fill: "#0a4fb0" }, String(w.questions));
        node("text", { x: x + bw / 2, y: H + 12, "text-anchor": "middle", "font-size": 9, fill: "#697284" }, `${w.week}주`);
      });
      c.appendChild(svg);
    }
    const st = semesterTopics(sd);
    if (st.top.length) {                                                  // 화면과 같이 상위 5개 주제와 그 주제의 분석·제안
      const c = mk("div", "card"); mk("h2", null, "학기 전체에서 많이 나온 주제", c);
      st.top.forEach((t, k) => {
        const row = mk("div", "trow plain", null, c); mk("span", "nm", `${k + 1}. ${t.label}${st.rep.has(t.label) ? " · 여러 영상에서 반복" : ""}`, row); mk("span", "ct", `${t.size}건`, row);
        if (t.asked[0]) mk("div", "tnote", `「${t.asked[0]}」`, c);
      });
    }
    const vc = mk("div", "card"); mk("h2", null, "질문이 많았던 영상", vc);
    const vmax = Math.max(...sd.videos.map((v) => v.questions));
    sd.videos.slice(0, 6).forEach((v) => {
      const row = mk("div", "trow", null, vc); mk("span", "nm", titleOf(v), row);
      const bar = mk("div", "bar", null, row); const fill = d.createElement("i"); fill.style.width = `${Math.max(6, Math.round((v.questions / vmax) * 100))}%`; bar.appendChild(fill);
      mk("span", "ct", `${v.questions}건`, row);
    });
    if (sd.supplements && sd.supplements.length) supRows(mk, sd.supplements, true);
    if (st.summary || st.rows.length) {
      const c = mk("div", "card"); mk("h2", null, "학기 리포트", c);
      if (st.summary) mk("p", "lead", st.summary, c);
      if (st.rows.length) {                                                // 화면과 같은 표: 주제 | 학생들이 물은 것 | 제안
        const tb = mk("div", "srt", null, c), hd = mk("div", "srt-r srt-h", null, tb);
        ["주제", "학생들이 물은 것", "", "제안"].forEach((x) => mk("div", null, x, hd));
        st.rows.forEach((r) => {
          const rw = mk("div", "srt-r", null, tb); mk("div", "srt-t", r.label, rw);
          mk("div", "srt-a", String(r.asked || "").replace(/\*\*/g, ""), rw);
          mk("div", "srt-arr", r.sg ? "→" : "", rw); richInto(mk("div", "srt-s", null, rw), r.sg, d);
        });
      }
    }
    finish();
  }

  // 「PDF 저장」: 누르면 그때 이번 주 리포트(요약 문단, 복습 구간, 토의 질문)를 만들어 바로 PDF 저장 창을 연다. 화면에 따로 리포트를 띄우지 않는다: 이 화면 자체가 리포트다.
  function savePdf(btn, loader, videoId, meta, data) {
    const kids = [...btn.childNodes];
    btn.disabled = true; btn.replaceChildren(el("span", null, "만드는 중"));
    const restore = () => { btn.replaceChildren(...kids); btn.disabled = false; };
    const got = weekReportCard.last && weekReportCard.last.videoId === videoId ? weekReportCard.last : null;          // 화면의 「이번 주 리포트」가 이미 받은 글 (같은 것을 PDF에)
    Promise.all([got ? got.r : loader.report(videoId), got ? got.sugg : loader.suggestions(videoId).catch(() => null), loader.supplements ? loader.supplements(videoId).catch(() => []) : Promise.resolve([])])
      .then(([r, sugg, sups]) => { restore(); printReport(meta, data, sugg, r, (sups || []).map((s) => ({ title: s.title, label: s.label }))); })
      .catch(() => { btn.replaceChildren(el("span", null, "만들지 못했습니다")); setTimeout(restore, 2500); });
  }

  // root: 그릴 곳(ShadowRoot 또는 요소). loader: {videos(), insights(id), forwards(id), report(id), suggestions(id)} 각각 Promise.
  // opts: {assetBase: 화면 코드·글꼴·이미지가 있는 주소(끝에 /)}
  // 「확인 필요」: AI 답이 근거에 충실한지 모델 판정이 엇갈린 것만 올라온다. 없으면 보이지 않는다. 교수자는 「맞아요」「틀렸어요」만 누른다 (T62, ADR-0016).
  function reviewCard(items, loader, done) {
    const card = el("section", "card review");
    const list = items;                                                            // 칩을 다시 눌러도 이미 정한 항목이 돌아오지 않게 같은 목록을 고친다
    let at = 0;
    const draw = () => {
      card.replaceChildren();
      if (!list.length) return;
      at = Math.min(Math.max(at, 0), list.length - 1);
      const nav = el("div", "rv-nav"), go = (d, icon, label) => { const b = el("button", "rv-step"); b.type = "button"; b.title = label; b.setAttribute("aria-label", label); b.appendChild(SMI(icon, 16)); b.disabled = at + d < 0 || at + d >= list.length; b.addEventListener("click", () => { at += d; draw(); }); return b; };
      nav.append(el("span", "rv-count", `${at + 1} / ${list.length}`), go(-1, "arrow-left", "이전"), go(1, "right", "다음"));
      card.append(nav, one(list[at]));
    };
    const one = (it) => {
      const row = el("div", "rv-item");
      const text = el("div", "rv-text");
      text.append(el("div", "rv-q", it.question), el("div", "rv-a", it.answer.replace(/\s*\[S\d+\]/g, "")));          // 질문과 답만 본다 (근거 쪽 칩은 뺐다)
      const acts = el("div", "rv-acts");
      const decide = (verdict, b) => {
        acts.querySelectorAll("button").forEach((x) => { x.disabled = true; });
        loader.review(it.id, verdict).then(() => { list.splice(list.indexOf(it), 1); done(); draw(); })
          .catch(() => { acts.querySelectorAll("button").forEach((x) => { x.disabled = false; }); b.title = "저장하지 못했습니다. 다시 눌러 주세요"; b.classList.add("failed"); });          // 실패하면 다시 누를 수 있게 둔다 (조용히 넘어가지 않는다)
      };
      const mk = (cls, icon, label, verdict) => { const b = el("button", "rv-btn " + cls, label); b.type = "button"; b.prepend(SMI(icon, 14)); b.addEventListener("click", () => decide(verdict, b)); return b; };
      acts.append(mk("ok", "check", "맞아요", "ok"), mk("no", "x", "틀렸어요", "wrong"));
      row.append(text, acts);
      return row;
    };
    draw();
    return card;
  }

  async function mount(root, loader, opts) {
    const base = (opts && opts.assetBase) || "/ext/";
    ASSET = base;
    ensureFont(base);
    const wrap = el("div", "dash-root"), dash = el("div", "dash");
    wrap.appendChild(dash);
    SHEET_HOST = dash;
    LOADER = loader;
    root.appendChild(wrap);
    let videoId = null;

    const top = el("header", "top");
    const mascot = el("img");
    mascot.src = `${base}img/mascot-prof.png`; mascot.alt = ""; mascot.width = 44; mascot.height = 41;
    const badge = el("span", "badge", "가상 데이터");
    badge.hidden = true;
    badge.title = "시연용 가상 질문";
    const sel = el("select", "select");
    sel.setAttribute("aria-label", "강의 선택");
    const rvChip = el("button", "btn rv-chip");
    rvChip.type = "button"; rvChip.hidden = true;
    let current = null, semData = null;                              // 지금 보는 영상의 집계 / 학기말 리포트 데이터 (PDF를 만들 때 쓴다)
    const reportBtn = button("PDF 저장", () => {
      if (semData) printSemester(semData.d, semData.courseTitle, semData.titleOf);
      else if (current) savePdf(reportBtn, loader, videoId, current.meta, current.data);
    }, "", "download");
    reportBtn.disabled = true;
    const h1 = el("div", "h1", "학생 질문 리포트");
    top.append(mascot, h1, badge, el("span", "grow"), rvChip, reportBtn, sel);
    const body = el("div", "body");
    const rvBox = el("div", "rv-box");
    top.appendChild(rvBox);                                        // 칩 아래에 뜨는 작은 목록 (본문을 밀어내지 않는다)
    dash.append(top, body);
    body.addEventListener("click", () => rvBox.replaceChildren());
    if (mount.onKey) document.removeEventListener("keydown", mount.onKey);          // 화면을 다시 그릴 때마다(시연 모드 전환, 다시 시도) 듣기가 하나씩 쌓이던 것
    mount.onKey = (e) => { if (e.key === "Escape" && rvBox.isConnected && rvBox.firstChild && !(SHEET_HOST && SHEET_HOST.querySelector(".sheet-back"))) rvBox.replaceChildren(); };          // 「확인 필요」 목록도 Esc로 닫는다
    document.addEventListener("keydown", mount.onKey);
    let rvCount = 0;
    const rvLabel = () => { rvChip.replaceChildren(el("i", "rv-dot"), `확인 필요 ${rvCount}`); };
    let rvItems = [];
    const rvUpdate = () => {
      rvCount = Math.max(0, rvCount - 1); rvLabel();
      if (!rvCount) { rvChip.hidden = true; rvBox.replaceChildren(); }
      else if (!rvItems.length) loadReviews();                                       // 보이던 몇 개를 다 정했는데 더 남았다: 다음 묶음을 불러온다 (빈 상자 위에 「확인 필요 N」만 남던 것)
    };
    async function loadReviews() {                                      // 판정이 엇갈린 답이 있을 때만 작은 칩이 생긴다. 실패해도 화면은 그대로다
      rvBox.replaceChildren(); rvChip.hidden = true;
      if (!loader.reviews || !videoId) return;
      const tok = renderToken;                                                       // 그사이 다른 영상이나 학기말 화면으로 바뀌었으면 칩을 띄우지 않는다
      try {
        const d = await loader.reviews(videoId);
        if (tok !== renderToken || !d || !d.count) return;
        rvCount = d.count; rvItems = d.items || []; rvLabel(); rvChip.hidden = false;
        rvChip.onclick = () => { rvBox.firstChild ? rvBox.replaceChildren() : rvBox.replaceChildren(reviewCard(rvItems, loader, rvUpdate)); };
      } catch (e) {}
    }

    let renderToken = 0;
    async function render() {
      const mine = ++renderToken;                                     // 영상을 빠르게 바꿨을 때 늦게 온 이전 영상의 결과가 덮어쓰지 않게
      current = null; semData = null; reportBtn.disabled = true; reportBtn.hidden = false;
      h1.textContent = "학생 질문 리포트";
      loadReviews();
      body.replaceChildren(loading(["질문을 불러오는 중", "구간을 계산하는 중"], "lg", "chart"));
      try {
        // 숫자와 히트맵은 AI 없이 바로 나오므로 먼저 그리고, 주제 묶음(AI)은 이어서 채운다 (답답함을 줄인다: 처음 열 때 묶음까지 기다리면 몇 초 걸린다).
        const fullP = loader.insights(videoId), fwP = loader.forwards(videoId);
        fullP.catch(() => {});
        let shown = null;                                                            // 숫자·그래프를 먼저 그렸으면 주제가 올 때 그 자리만 채운다 (두 번 그려 깜빡이고 요청이 겹치던 것)
        if (loader.insightsLight) {
          const [light, fw0] = await Promise.all([loader.insightsLight(videoId).catch(() => null), fwP]);
          if (mine !== renderToken) return;
          if (light) {
            badge.hidden = !light.synthetic;
            const wait = el("section", "card topics");
            wait.append(el("h2", "h2", "많이 나온 주제"), loading(["질문을 읽는 중", "비슷한 질문을 묶는 중", "주제 이름을 정하는 중"], "sm"));
            const grid0 = el("div", "grid single");
            grid0.append(wait);
            const chart0 = chartCard(light);
            body.replaceChildren(tiles(light, fw0.length, videoId), chart0, grid0);
            shown = { light, grid0, chart0, wait };
          }
        }
        const needWatch = !shown || !shown.light.total;                               // 「다시 본 구간」은 질문이 없는 영상에서만 보인다
        const wmP = (needWatch && loader.watchmap ? loader.watchmap(videoId) : Promise.resolve(null)).catch(() => null);
        let data, fw, wm;
        try { [data, fw, wm] = await Promise.all([fullP, fwP, wmP]); }
        catch (e) {
          if (mine !== renderToken) return;
          if (shown && String(e && e.message) !== "401") { shown.wait.replaceChildren(el("h2", "h2", "많이 나온 주제"), failed(e, render)); return; }          // 주제만 못 불러왔다: 이미 보인 숫자·그래프는 그대로 둔다
          throw e;
        }
        if (mine !== renderToken) return;
        badge.hidden = !data.synthetic;
        const meta = { title: (sel.selectedOptions[0] || {}).textContent || "", forwarded: fw.length };
        current = { meta, data }; reportBtn.disabled = false;
        const live = () => mine === renderToken;
        if (shown && shown.light.total === data.total && data.total > 0) {
          shown.grid0.replaceChildren(topicsCard(data));
          if (data.total > 0) body.appendChild(weekReportCard(loader, videoId, live));
        } else {
          const grid = el("div", "grid single");
          grid.append(topicsCard(data));
          body.replaceChildren(tiles(data, fw.length, videoId), chartBlock(data, wm), grid, ...(data.total > 0 ? [weekReportCard(loader, videoId, live)] : []));          // Q&A에 남긴 질문은 글로 두지 않는다 (머리 칸에서 게시판으로)
        }
      } catch (e) {
        if (mine !== renderToken) return;
        body.replaceChildren(failed(e, render));
      }
    }
    const notReady = () => (videos.find((v) => v.video_id === videoId) || {}).ready === false;
    const SEM = "__semester__";
    let course = null;
    sel.addEventListener("change", () => { sel.title = (sel.selectedOptions[0] || {}).textContent || ""; if (sel.value === SEM) { renderSemester(); return; } videoId = sel.value; start(); });

    // 학기말 리포트 (R18): 한 강좌의 학기 전체 총정리. 「학생 질문 리포트」(영상 하나)과 다른 화면이라 제목도 바뀐다. 숫자는 코드가 합산하고, 총정리 문단만 모델이 쓴다.
    async function renderSemester() {
      const mine = ++renderToken;
      current = null; semData = null; reportBtn.hidden = false; reportBtn.disabled = true; rvChip.hidden = true; rvBox.replaceChildren(); badge.hidden = true;          // 학기말 리포트도 「PDF 저장」 (데이터가 오면 켜진다)
      h1.textContent = "학기말 리포트";
      body.replaceChildren(loading(["질문을 모으는 중", "주제를 합치는 중", "총정리를 쓰는 중"], "lg", "paper"));
      try {
        const d = await loader.semester(course);
        if (mine !== renderToken) return;
        badge.hidden = !d.synthetic;
        if (!d.videos.length) { body.replaceChildren(blank("질문이 아직 없습니다")); return; }
        const title = (v) => {                                                      // 서버가 단원 정리 PDF와 같은 규칙으로 만든 이름(「7주차(1) 주식결제형 보상 · …」, 11/28). 없으면 예전처럼
          if (v.name) return v.name;
          const t = cleanTitle((videos.find((x) => x.video_id === v.video_id) || {}).title || v.title); return v.week != null && !t.startsWith(`${v.week}주차`) ? `${v.week}주차 ${t}` : t;          // 이름이 이미 「N주차」로 시작하면 다시 붙이지 않는다
        };
        const row = statStrip([["질문", String(d.questions), "건", true], ["강의에서 답한 비율", String(d.rate), "%"], ["질문이 있었던 영상", String(d.videos.length), `/ ${d.videos_total}개`]]);
        // 운영 문의(강좌 홈의 시험·평가 일정 질문)는 리포트에 두지 않는다 (피드백 3차, 서버는 계속 센다)          // 강좌 홈의 시험·평가·과제 일정 질문: 글 없이 개수만 (질문 수에는 넣지 않는다, ADR-0046)
        const parts = [row];
        if (d.weeks && d.weeks.length) parts.push(weekChart(d.weeks));          // 주차별 질문: 학생 질문 리포트의 「질문이 몰린 구간」과 같은 그래프
        const vc = el("section", "card");                                         // 질문이 많았던 영상: 누르면 그 영상의 화면으로
        vc.appendChild(headRow("질문이 많았던 영상", null));
        const vmax = Math.max(...d.videos.map((v) => v.questions)), vlist = el("div", "vlist");
        d.videos.slice(0, 6).forEach((v) => {
          const r = el("button", "vrow"); r.type = "button";
          const bar = el("div", "vbar"), a = el("i", "va"), u = el("i", "vu");
          bar.style.width = `${Math.max(8, Math.round((v.questions / vmax) * 100))}%`;
          a.style.flex = String(v.answered); u.style.flex = String(v.unanswered); bar.append(a, u);
          const meta = el("span", "vmeta"); meta.append(`${v.questions}건`);
          if (v.unanswered) meta.append(el("em", null, ` · 강의 외 ${v.unanswered}`));
          const barBox = el("div", "vbarbox"); barBox.appendChild(bar);
          r.append(el("span", "vname", title(v)), barBox, meta);
          r.title = v.top_start != null ? `가장 몰린 구간 ${range(v.top_start, v.top_start + v.bin_sec)} (${v.top_count}건)` : "";
          r.addEventListener("click", () => { sel.value = v.video_id; videoId = v.video_id; start(); });
          vlist.appendChild(r);
        });
        vc.appendChild(vlist);          // 질문 리포트와 같은 순서: 그래프 다음에 주제, 그 뒤에 영상 목록
        // 많이 나온 주제 (학생 질문 리포트와 같은 모양): 왼쪽에 상위 5개, 오른쪽에 고른 주제의 학생 질문 (semesterTopics)
        const { top, rep, summary, rows: srows } = semesterTopics(d);
        if (d.topics.length) {
          const tc = el("section", "card topics sem");
          tc.appendChild(headRow("학기 전체에서 많이 나온 주제", null));          // 「여러 영상에서 반복」은 고른 주제의 알약으로
          const tl = el("div", "tlist"), detail = el("div", "tdetail"), rows = [];
          tl.setAttribute("role", "listbox");
          const show = (t, row) => {
            rows.forEach((r) => r.setAttribute("aria-selected", "false")); row.setAttribute("aria-selected", "true");
            const head = el("div", "td-head"); head.append(el("b", "td-title", t.label), el("span", "td-count", `${t.size}건 · ${t.videos}개 영상`));
            if (rep.has(t.label)) { const pills = el("span", "td-need"); pills.appendChild(el("span", "pill need", "여러 영상에서 반복")); head.appendChild(pills); }
            const bd = el("div", "td-body");
            t.asked.slice(0, 3).forEach((q) => bd.appendChild(el("div", "tq", q)));
            if (!bd.children.length) bd.appendChild(el("div", "tq", `${t.videos}개 영상에서 ${t.size}건의 질문이 나왔습니다.`));
            detail.replaceChildren(head, bd);
            detail.classList.remove("swap"); void detail.offsetWidth; detail.classList.add("swap");
          };
          top.forEach((t, k) => {
            const row = el("button", "trow"); row.type = "button"; row.setAttribute("role", "option"); row.setAttribute("aria-selected", "false");
            row.append(el("span", "trank", String(k + 1)), el("span", "tname", t.label), el("span", "tcount", `${t.size}건`));
            row.addEventListener("click", () => show(t, row));
            rows.push(row); tl.appendChild(row);
          });
          const tg = el("div", "tgrid"); tg.append(tl, detail); tc.appendChild(tg);
          show(top[0], rows[0]);
          parts.push(tc);
        }
        parts.push(vc);
        if (d.supplements && d.supplements.length) parts.push(supplementCard(d.supplements));          // 학기 동안 올린 보충 자료와 연 학생 수
        if (summary || srows.length) {                                              // 학기 리포트: 요약 한 문단 + 주제마다 한 줄(물은 것 | 제안). 분석·제안 문장은 모두 보인다
          const rc = el("section", "card wrep");
          rc.appendChild(el("h2", "h2", "학기 리포트"));
          if (summary) rc.appendChild(el("p", "wr-lead", summary));
          if (srows.length) {
            const tb = el("div", "srt"), hd = el("div", "srt-r srt-h");
            ["주제", "학생들이 물은 것", "", "제안"].forEach((x) => hd.appendChild(el("div", null, x)));
            tb.appendChild(hd);
            srows.forEach((r) => {                                                  // 물은 것(사실, 핵심 굵게) → 제안. 해석 줄은 뺐다 (11/28 하은 님: 당연한 말이었다)
              const rw = el("div", "srt-r"), a = el("div", "srt-a", String(r.asked || "").replace(/\*\*/g, "")), arr = el("div", "srt-arr");          // 물은 것은 굵게 없이 (11/28 하은 님: 몇 줄만 굵으면 어색하다). 굵게는 제안의 핵심 구절만
              if (r.sg) arr.appendChild(SMI("arrow-right", 15));
              rw.append(el("div", "srt-t", r.label), a, arr, richInto(el("div", "srt-s"), r.sg));
              tb.appendChild(rw);
            });
            rc.appendChild(tb);
          }
          parts.push(rc);
        }
        body.replaceChildren(...parts);
        semData = { d, courseTitle: ((videos.find((x) => x.course === course && x.course_title) || {}).course_title) || "", titleOf: title };
        reportBtn.disabled = false;
      } catch (e) {
        if (mine !== renderToken) return;
        body.replaceChildren(failed(e, renderSemester));
      }
    }

    let videos = [];
    body.replaceChildren(loading(["리포트를 불러오는 중", "질문을 모으는 중"], "lg", "chart"));          // 영상 목록을 받는 동안에도 기다림 그림 (빈 화면이라 서버가 멈춘 줄 알았다, 하은 님 11/27)
    try { videos = (await loader.videos()).filter((v) => v.ready !== false); }          // 강의 내용이 준비된 영상만 고르게 한다 (12/01 하은 님: 「준비 안 됨」이 섞여 목록이 복잡했다)
    catch (e) { body.replaceChildren(failed(e, () => { wrap.remove(); mount(root, loader, opts); })); return; }          // 영상 목록부터 못 받았다: 이 화면을 걷고 처음부터 다시
    if (!videos.length) { body.replaceChildren(blank("영상이 없습니다")); return; }
    const courses = [...new Set(videos.map((v) => v.course).filter(Boolean))];
    if (loader.semester && courses.length === 1 && videos.filter((v) => (v.questions || 0) > 0).length >= 1) {          // 강좌가 하나로 정해지고 질문이 있을 때만 「학기 전체」를 보인다
      course = courses[0];
      const o = el("option", null, "학기 전체"); o.value = SEM; sel.appendChild(o);
    }
    videos.forEach((v) => { const o = el("option", null, v.name || cleanTitle(v.title) || v.video_id); o.value = v.video_id; sel.appendChild(o); });          // 이름은 서버가 학기말·단원 정리와 같은 규칙으로 만든 것
    if (sel.value === SEM && videos.length) sel.selectedIndex = 1;                    // 처음에는 영상 하나를 연다 (학기 전체는 고르면 열린다)
    const wanted = (opts && opts.videoId) || (new URLSearchParams(location.search)).get("video_id");
    const firstReady = videos.filter((v) => v.ready !== false).sort((a, b) => (b.questions || 0) - (a.questions || 0))[0];   // 처음 열 때는 내용이 있고 질문이 가장 많은 영상부터 (강좌 페이지 순서의 첫 영상이 준비 안 됨이면 빈 화면만 보였다)
    if (wanted && videos.some((v) => v.video_id === wanted)) sel.value = wanted;
    else if (firstReady) sel.value = firstReady.video_id;
    videoId = sel.value;
    // 강의 내용이 올라가지 않은 영상은 질문도 없다: 서버에 물어 오류를 만들지 않고 알려 준다
    function start() {
      renderToken++; current = null; reportBtn.disabled = true;
      if (notReady()) { rvChip.hidden = true; rvBox.replaceChildren(); badge.hidden = true; body.replaceChildren(blank("강의 내용이 아직 준비되지 않았습니다")); return; }
      render();
    }
    start();
  }

  window.SnowmateDashboard = { mount };
})();
