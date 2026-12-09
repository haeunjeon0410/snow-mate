// SNOWBOARD 강의 페이지(course/view.php): 왼쪽 메뉴에 「학생 질문 리포트」를 더하고, 누르면 페이지 이동 없이 본문(#page-content)에 대시보드를 그린다 (spec 0, 8, F27).
// 화면은 shadow DOM 안에 그려서 SNOWBOARD 스타일과 서로 영향을 주지 않는다. 데이터는 background가 서버에서 가져온다.
// 교수자 메뉴 구조는 확인하지 못해서(교수자 계정 없음) 학생 화면의 메뉴 구조에 맞춘다. 실제 도입 때는 교수자 역할일 때만 보이게 한다.
(() => {
  if (window !== window.top || document.getElementById("snowmate-entry")) return;
  const LABEL = "학생 질문 리포트";
  const assetBase = chrome.runtime.getURL("");
  const api = (path, method, body) => new Promise((resolve, reject) => {
    const fail = (status) => { const e = new Error(String(status || "api")); e.status = Number(status) || 0; reject(e); };          // status: 화면이 429(잠시 뒤 다시)와 401(접근 코드)을 가려 쓴다
    const slow = setTimeout(() => fail("timeout"), 240000);          // 서버가 멈췄을 때 기다림 그림이 끝없이 돌지 않게 (가장 긴 호출도 3분 안쪽이다. 45초 걸린 응답은 받는 것을 확인, F123)
    chrome.runtime.sendMessage({ type: "api", path, method, body }, (res) => { clearTimeout(slow); if (chrome.runtime.lastError || !res || !res.ok) fail(res && res.status); else resolve(res.data); });
  });
  const loader = {
    // 지금 보는 강좌의 영상만: 과목이 다르면 교수자도 다르다 (강좌 번호는 주소의 id)
    // 강좌 페이지의 영상을 모두 보이고 서버가 아는 것(질문 수)을 합친다. 서버 목록만 쓰면 자료가 올라간 영상만 나와서 처음 보는 과목은 목록이 비었다.
    videos: async () => {
      const c = new URLSearchParams(location.search).get("id");
      const [server, page] = await Promise.all([          // 서버 목록과 페이지 읽기를 같이 시작한다
        api(/^\d+$/.test(c || "") ? `/videos?course=${c}` : "/videos").then((d) => d.items),
        pageVideos().catch(() => ({ items: [], complete: false })),          // 페이지에서 읽지 못하면 서버 목록만
      ]);
      return window.SnowmateVideoList ? window.SnowmateVideoList.merge(page.items, server, { pageOnly: page.complete }) : server;          // 영상 번호를 다 읽지 못했으면 서버가 아는 강의도 넣는다 (빠지는 강의가 없게)
    },
    insights: (id) => api(`/insights?video_id=${encodeURIComponent(id)}`),
    insightsLight: (id) => api(`/insights?video_id=${encodeURIComponent(id)}&light=true`),          // AI 없이 바로 나오는 숫자와 히트맵
    watchmap: (id) => api(`/watchmap?video_id=${encodeURIComponent(id)}`),
    semester: (course) => api(`/semester?course=${encodeURIComponent(course)}`),
    forwards: (id) => api(`/forwards?video_id=${encodeURIComponent(id)}`).then((d) => d.items),
    report: (id) => api("/report", "POST", { video_id: id }),
    suggestions: (id) => api(`/suggestions?video_id=${encodeURIComponent(id)}`),
    reviews: (id) => api(`/reviews?video_id=${encodeURIComponent(id)}`),
    review: (id, verdict) => api(`/reviews/${id}`, "POST", { verdict }),
    supplements: (id) => api(`/supplements?video_id=${encodeURIComponent(id)}`).then((d) => d.items),
    supplementResult: (id) => api(`/supplements/result?video_id=${encodeURIComponent(id)}`),          // 이 강의에 올린 보충 자료의 성과 (마스코트 말풍선의 「분석 보기」)
    supplementDraft: (id, labels, hints) => api("/supplement/draft", "POST", { video_id: id, labels, hints: hints || [] }),
    supplementSave: (id, labels, body) => api("/supplement", "POST", { video_id: id, labels, ...body }),
    supplementDelete: (sid) => api(`/supplement/${sid}/delete`, "POST", {}),
    supplementEvidence: (id, src) => api(`/supplement/evidence?video_id=${encodeURIComponent(id)}&src=${encodeURIComponent(src)}`),          // 근거 알약을 누르면: 강의안 쪽 그림 또는 그 시점의 교수님 설명
    openVideo: (videoId, sec) => {                                               // 보충 자료 근거의 영상 시점: 질문창과 같이 그 영상을 새 탭으로 열고 그 장면으로 (content.js가 맡겨 둔 장면으로 옮긴다)
      const li = [...document.querySelectorAll("li[id^=module-].modtype_xncommons")].find((x) => {
        const a = x.querySelector("a.aalink"), cmid = a && new URL(a.getAttribute("href"), location.href).searchParams.get("id");
        return cmid && window.SnowmateVideoId && window.SnowmateVideoId.cached(cmid) === String(videoId);
      });
      if (!li) return false;
      const url = new URL(li.querySelector("a.aalink").getAttribute("href"), location.href).href;
      const w = window.open(url, "_blank");
      chrome.storage.local.set({ snowmatePendingSeek: { videoId: String(videoId), t: Math.max(0, Number(sec) || 0), at: Date.now() } }).catch(() => {});
      return !!w;
    },
    openSlide: (videoId, page) => {                                             // 보충 자료 근거의 강의안 쪽: 강의자료 크게 보기 (질문창과 같은 것)
      if (!window.SnowmateSlideViewer) return false;
      window.SnowmateSlideViewer.open(String(videoId), Number(page));
      return true;
    },
    supplementPreview: (id, body) => api("/supplement/preview", "POST", { video_id: id, ...body }).then((d) => ({ images: d.images || [d.image], boxes: d.boxes || [], movable: !!d.movable })),
    qnaBoard: () => {                                                            // 이 강좌의 Q&A 게시판 (리포트 머리의 「Q&A에 남긴 질문」 칸이 연다)
      const a = [...document.querySelectorAll('a[href*="/mod/ubboard/view.php"]')].find((x) => /Q\s*&\s*A/i.test(x.textContent));
      const id = a && new URL(a.getAttribute("href"), location.href).searchParams.get("id");
      return id && /^\d+$/.test(id) ? `https://snowboard.sookmyung.ac.kr/mod/ubboard/view.php?id=${id}` : null;
    },
  };

  // 강좌 페이지의 영상 항목(li.modtype_xncommons)에서 영상 번호를 읽는다: 항목의 보기 주소(viewer.php?id=)를 열어 cmaker 영상 번호를 찾는다. 같은 번호는 한 번만 읽는다.
  const LIST_WAIT_MS = 1200;
  async function pageVideos() {
    const lis = [...document.querySelectorAll("li[id^=module-].modtype_xncommons")].filter((x) => !x.dataset.smNew);
    const rows = lis.map((li) => {
      const a = li.querySelector("a.aalink");
      const n = li.querySelector(".instancename");
      const cmid = a && new URL(a.getAttribute("href"), location.href).searchParams.get("id");
      const title = n ? [...n.childNodes].filter((x) => x.nodeType === 3).map((x) => x.nodeValue).join("").trim() : "";
      return { cmid: /^\d+$/.test(cmid || "") ? cmid : null, title };
    }).filter((r) => r.cmid);
    // 기억해 둔 영상 번호는 바로 쓴다. 처음 보는 항목은 보기 페이지를 읽되(동시에 4개씩만: 학교 서버에 한꺼번에 몰리지 않게) 목록은 LIST_WAIT_MS까지만 기다린다:
    // 다 읽을 때까지 기다리면 처음 여는 브라우저에서 리포트 화면이 10초 가까이 비어 있었다(항목 32개, 12/01). 못 기다린 항목은 뒤에서 마저 읽어 두어 다음부터 바로 쓴다.
    const ids = rows.map((r) => window.SnowmateVideoId.cached(r.cmid));
    const missing = rows.map((r, i) => i).filter((i) => !ids[i]);
    let complete = true;
    if (missing.length) {
      let next = 0;
      const worker = async () => { while (next < missing.length) { const i = missing[next++]; ids[i] = await window.SnowmateVideoId.resolve(rows[i].cmid); } };
      const all = Promise.all([worker(), worker(), worker(), worker()]).then(() => true, () => true);
      complete = await Promise.race([all, new Promise((r) => setTimeout(() => r(false), LIST_WAIT_MS))]);
    }
    return { items: rows.map((r, i) => ({ video_id: ids[i], title: r.title })).filter((v) => v.video_id), complete };
  }

  let hostEl = null, hiddenKids = [];
  const content = () => document.getElementById("page-content") || document.getElementById("region-main") || document.querySelector("[role=main]");

  function openDashboard() {
    const area = content();
    if (!area) return;
    if (hostEl && hostEl.isConnected) return;
    hiddenKids = [...area.children].map((c) => [c, c.style.display]);          // 원래 본문은 지우지 않고 숨겨 둔다
    hiddenKids.forEach(([c]) => { c.style.display = "none"; });
    hostEl = document.createElement("div");
    hostEl.id = "snowmate-dashboard";
    hostEl.style.cssText = "display:block;padding:0 8px;min-height:100vh";           // 내용과 「강의 화면으로」 단추가 같은 가운데 열 안에 놓인다 (양옆 여백).
    // min-height: SNOWBOARD는 스크롤하면 강좌 배너를 접는다. 화면이 창보다 조금만 길면 배너가 접히는 순간 문서가 창보다 짧아져 스크롤이 맨 위로 튕겼다(11/27 실제 페이지에서 확인). 창 높이만큼은 늘 차지하게 해 접힌 뒤에도 내릴 자리가 남는다
    const shadow = hostEl.attachShadow({ mode: "open" });
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = chrome.runtime.getURL("dashboard.css");
    const back = document.createElement("button");
    back.append(SMI("arrow-left", 15), "강의 화면으로");
    back.className = "snowmate-back";
    back.addEventListener("click", closeDashboard);
    const mountPoint = document.createElement("div");
    shadow.append(link, back, mountPoint);
    area.prepend(hostEl);
    window.SnowmateDashboard.mount(mountPoint, loader, { assetBase });
    hostEl.scrollIntoView({ block: "start" });
  }

  function closeDashboard() {
    if (hostEl && window.SnowmateDashboard && window.SnowmateDashboard.closeSheets) window.SnowmateDashboard.closeSheets();          // 열린 창을 먼저 닫는다: 창마다 문서에 걸어 둔 Esc 듣기가 화면이 사라진 뒤에도 남았다
    if (hostEl) hostEl.remove();
    hostEl = null;
    hiddenKids.forEach(([c, d]) => { c.style.display = d; });
    hiddenKids = [];
  }

  chrome.storage.onChanged.addListener((ch) => {                                   // 툴바에서 시연 모드를 바꾸면 열린 교수자 화면을 다시 그린다. 접근 코드가 틀렸다는 화면에서 코드를 넣었을 때도 (되돌아가 다시 열어야 했다)
    if (!hostEl || !hostEl.isConnected) return;
    if (ch.snowmateDemo || (ch.snowmateKey && hostEl.shadowRoot.querySelector("p.error"))) { closeDashboard(); openDashboard(); }
  });

  // 메뉴 항목 하나를 복제해서 쓴다: SNOWBOARD의 모양과 글꼴이 그대로 따라온다.
  function menuAnchor() {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = walker.nextNode())) {
      const t = n.nodeValue.replace(/[\s▾▴▼▲⌄⌃]/g, "");                       // 글자 뒤의 화살표와 공백은 무시한다
      if (t === "성적/출석관리") return n.parentElement;
    }
    return null;
  }

  function addMenu(id = "snowmate-entry", text = LABEL, onClick = () => openDashboard()) {
    const anchor = menuAnchor();
    if (!anchor) return false;
    // 항목의 가장 바깥 칸: 같은 목록 안에서 형제와 같은 모양인 가장 가까운 조상
    let item = anchor;
    const sameKind = (e) => e.parentElement && [...e.parentElement.children].filter((x) => x.tagName === e.tagName).length > 1;
    while (item.parentElement && item.parentElement !== document.body && !sameKind(item)) item = item.parentElement;
    const clone = item.cloneNode(true);
    clone.id = id;
    clone.querySelectorAll("[id]").forEach((e) => e.removeAttribute("id"));
    clone.querySelectorAll("ul, ol, .collapse, [class*=submenu], [class*=children]").forEach((e) => e.remove());      // 아래 하위 메뉴는 복제하지 않는다
    const walker = document.createTreeWalker(clone, NodeFilter.SHOW_TEXT);
    let node, replaced = false;
    while ((node = walker.nextNode())) {
      if (!replaced && node.nodeValue.trim()) { node.nodeValue = text + (/\s$/.test(node.nodeValue) ? " " : ""); replaced = true; }            // 원래 글 뒤의 공백(화살표와의 간격)은 그대로 둔다
      else if (node.nodeValue.trim()) node.nodeValue = "";            // 복사한 메뉴의 나머지 글(원래 메뉴 이름 등)은 지운다
    }
    clone.querySelectorAll("a").forEach((a) => { a.setAttribute("href", "#"); a.removeAttribute("target"); a.removeAttribute("data-toggle"); a.removeAttribute("aria-expanded"); });
    clone.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); onClick(); }, true);
    item.after(clone);
    return true;
  }

  // 메뉴를 못 찾으면(다른 구조, 교수자 화면 등) 구석의 작은 버튼으로 대신한다.
  function addFloating(id = "snowmate-entry", text = LABEL, onClick = () => openDashboard(), slot = 0) {
    const b = document.createElement("button");
    b.id = id;
    b.textContent = text;
    b.style.cssText = "position:fixed;left:16px;bottom:" + (16 + slot * 44) + "px;z-index:2147483000;border:1px solid rgba(20,35,60,.2);border-radius:999px;background:#fff;color:#0a4fb0;font:600 13px Pretendard,sans-serif;padding:8px 14px;cursor:pointer;box-shadow:0 2px 8px rgba(20,35,60,.15)";
    b.addEventListener("click", onClick);
    document.body.appendChild(b);
  }

  // 다른 화면(학생의 「내 학습 기록」, mylog.js)도 같은 방식으로 왼쪽 메뉴에 항목을 더한다
  window.SnowmateMenu = {
    add(id, text, onClick, slot = 0) { if (!document.getElementById(id) && !addMenu(id, text, onClick)) addFloating(id, text, onClick, slot); },
    remove(id) { const e = document.getElementById(id); if (e) e.remove(); },
  };
  const start = () => { if (!document.getElementById("snowmate-entry") && !addMenu()) addFloating(); };
  // 교수자 화면에서만 메뉴를 만든다. 학생 화면에는 나타나지 않는다 (role.js). 데이터는 서버가 접근 코드로 다시 한 번 막는다.
  const stop = () => { if (observer) observer.disconnect(); observer = null; const e = document.getElementById("snowmate-entry"); if (e) e.remove(); closeDashboard(); };
  const apply = ({ role }) => {
    if (role !== "instructor") { stop(); return; }
    start();
    if (!observer) { observer = new MutationObserver(() => { if (!document.getElementById("snowmate-entry")) start(); }); observer.observe(document.body, { childList: true, subtree: true }); }
  };
  let observer = null;
  SnowmateRole.get().then(apply);
  SnowmateRole.onChange(apply);
})();
