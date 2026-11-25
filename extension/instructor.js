// 교수자 화면 재현 (강의 페이지 course/view.php). 교수자 역할(F9)일 때만 실제 강의 페이지 위에 교수자에게만 있는 요소를 얹는다.
// 근거는 공식 교수자 매뉴얼(facts F48, F49)과 학생 화면의 실제 구조다. 실제 교수자 화면을 본 것은 아니다 (매뉴얼에 있는 요소만 쓰고 다른 것은 더하지 않는다).
// 매뉴얼의 자료/활동 등록 흐름을 따른다: [추가](또는 + 버튼, 편집 모드의 [+ 자료 및 활동 추가]) → 주차/토픽 → 「새 콘텐츠메이커 추가하기」 → 콘텐츠 선택 팝업(등록 → 목록에서 [선택]) → 진도 관리 → 저장.
// 톱니바퀴 메뉴(설정 편집, 삭제, 들여쓰기, 학생에게 비공개, 복제)와 왼쪽 위치 이동 메뉴, 「학생 화면 보기」도 동작한다. 메뉴 이름과 주차 영역의 추가 단추는 교수님이 실제 화면과 비교해 주신 피드백(11/18)을 따랐다. 화면 위의 재현이라 SNOWBOARD에는 아무것도 저장하지 않는다. 주차에 추가한 영상 항목과 콘텐츠 목록의 업로드 기록만 이 브라우저에 강좌별로 남아 학생 화면에서도 보이고(11/24 결정), 나머지 편집은 학생 화면으로 돌아가면 사라진다.
// 서버에는 교수자가 확인하고 동의한 뒤에만 강의 준비를 요청한다 (spec 4).
(() => {
  if (window !== window.top || window.__snowmateIns) return;
  window.__snowmateIns = true;

  const alive = () => { try { return !!chrome.runtime.id; } catch (e) { return false; } };
  const assetBase = () => chrome.runtime.getURL("");
  const api = (path, method, body) => new Promise((resolve) => {
    if (!alive()) return resolve(null);
    chrome.runtime.sendMessage({ type: "api", path, method, body }, (res) => resolve(chrome.runtime.lastError ? null : res));
  });
  const setRole = (role) => { if (alive()) chrome.storage.local.set({ snowmateRole: role }); };

  const el = (tag, props = {}, ...kids) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (k === "class") e.className = v;
      else if (k === "style") e.style.cssText = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else if (v === true) e.setAttribute(k, "");
      else if (v !== false && v != null) e.setAttribute(k, v);
    }
    kids.flat().forEach((c) => e.append(c && c.nodeType ? c : document.createTextNode(String(c == null ? "" : c))));
    return e;
  };

  const PAGE_CSS = `
.snowmate-fabs{position:fixed;right:22px;bottom:22px;z-index:2147483000;display:flex;flex-direction:column;gap:10px}
.snowmate-fab{width:46px;height:46px;border-radius:50%;border:0;padding:0;display:flex;align-items:center;justify-content:center;color:#fff;cursor:pointer;box-shadow:0 3px 10px rgba(0,0,0,.25)}
.snowmate-fab.on{outline:3px solid rgba(11,99,217,.4)}
body:has(#snowmate-dashboard) .snowmate-fabs{display:none}      /* 피드백 화면에서는 편집 버튼이 내용을 가리지 않게 */
.snowmate-gear{display:none;align-items:center;justify-content:center;margin-left:8px;padding:0;border:1px solid rgba(20,35,60,.2);background:#fff;border-radius:6px;width:28px;height:28px;cursor:pointer;vertical-align:middle;color:#4a5262}
.snowmate-gear:hover{color:#0b63d9;border-color:#0b63d9}
body.snowmate-edit .snowmate-gear{display:inline-flex}
.snowmate-tile{position:relative}
.snowmate-tile .snowmate-move{position:absolute;left:2px;top:22px;margin:0}
body.snowmate-edit .snowmate-tile .snowmate-gear{display:flex;margin:6px auto 0}
body.snowmate-ins li.activity .actions{display:none !important}          /* 학생의 학습 완료 표시는 교수자 화면에 없다 */
.snowmate-menu,.snowmate-menu *,.snowmate-pop,.snowmate-pop *,.snowmate-studentbtn,.snowmate-qtile,.snowmate-qtile *,.snowmate-addmore,.snowmate-addrow,.snowmate-addrow *,.snowmate-addchip,.snowmate-badge,.snowmate-fabs,.snowmate-fabs *,.snowmate-weekadd,.snowmate-weekadd *{font-family:Pretendard,sans-serif}
.snowmate-menu{position:fixed;z-index:2147483001;min-width:130px;background:#fff;border:1px solid rgba(20,35,60,.18);border-radius:8px;box-shadow:0 8px 24px rgba(0,0,0,.18);padding:4px;font:14px/1.4 Pretendard,sans-serif}
.snowmate-menu button{display:flex;align-items:center;width:100%;text-align:left;padding:7px 12px;border:0;background:none;cursor:pointer;border-radius:6px;font:inherit;color:#1c2230}
.snowmate-menu button:hover{background:#eef1f5}
.snowmate-studentbtn{display:block;width:calc(100% - 24px);margin:10px 12px 12px;padding:7px 10px;border:1px solid #0b63d9;border-radius:6px;background:#fff;color:#0b63d9;font:600 13px/1.3 Pretendard,"Malgun Gothic",sans-serif;cursor:pointer}
.snowmate-studentbtn:hover{background:#0b63d9;color:#fff}
.snowmate-addrow{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 4px;font:400 14px/1.4 Pretendard,"Malgun Gothic",sans-serif;list-style:none}
.snowmate-addrow span{display:flex;align-items:center;gap:8px}
.snowmate-addrow i{display:inline-block;width:14px;height:14px;border-radius:50%}
.snowmate-pop{position:fixed;z-index:2147483001;width:260px;background:#fff;border:1px solid rgba(20,35,60,.18);border-radius:8px;box-shadow:0 8px 24px rgba(0,0,0,.18);padding:6px;font:14px/1.4 Pretendard,sans-serif;color:#1c2230;max-height:70vh;overflow:auto}
.snowmate-pop-title{padding:6px 10px;font-weight:600;color:#1f5ea8;display:flex;gap:8px;align-items:center}
.snowmate-pop-title button{display:inline-flex;align-items:center;border:0;background:none;cursor:pointer;line-height:1;color:#1f5ea8;padding:0}
.snowmate-pop-item{display:flex;align-items:center;gap:8px;width:100%;text-align:left;padding:8px 10px;border:0;background:none;border-radius:6px;cursor:pointer;font:inherit;color:inherit}
.snowmate-pop-item:hover{background:#eef1f5}
.snowmate-pop-item i{display:inline-block;width:12px;height:12px;border-radius:50%}
.snowmate-weekadd{display:none;padding:6px 12px 12px}
body.snowmate-edit .snowmate-weekadd{display:block}
.snowmate-quick{width:218px;margin-left:auto;padding:10px;background:#eceff1;border-radius:4px}
.snowmate-qrow{display:flex;gap:1px;background:#d9dee2;border:1px solid #d9dee2}
.snowmate-qtile{flex:1;min-width:0;display:flex;flex-direction:column;align-items:center;gap:4px;padding:8px 2px 6px;border:0;background:#fff;cursor:pointer;font:11px/1.2 Pretendard,"Malgun Gothic",sans-serif;color:#1f5ea8}
.snowmate-qtile:hover{background:#eef4fb}
.snowmate-qtile i{display:flex;align-items:center;justify-content:center;width:26px;height:26px;border-radius:50%;color:#fff;font-style:normal}
.snowmate-qtile span{display:block;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.snowmate-addmore{display:flex;align-items:center;justify-content:center;gap:6px;width:100%;margin-top:8px;padding:9px 0;border:0;border-radius:2px;background:#8dbb3f;color:#fff;font:600 14px/1.2 Pretendard,"Malgun Gothic",sans-serif;cursor:pointer}
.snowmate-addmore:hover{background:#7aa832}
.snowmate-move{display:none;align-items:center;justify-content:center;width:24px;height:24px;margin-right:6px;border:0;background:none;color:#6b7685;cursor:move;padding:0;vertical-align:middle;border-radius:4px}
body.snowmate-edit .snowmate-move{display:inline-flex}
.snowmate-move:hover{color:#0b63d9}
.snowmate-badge{display:inline-block;margin-right:8px;padding:1px 8px;border-radius:3px;background:#6b7685;color:#fff;font:600 12px/1.5 Pretendard,"Malgun Gothic",sans-serif;vertical-align:middle}
.snowmate-mi{display:inline-flex;vertical-align:middle;width:20px;margin-right:8px;font-style:normal;color:#4a5262;justify-content:center}
.snowmate-addchip{border:0;border-radius:999px;background:#2db37a;color:#fff;font:600 12px/1.2 Pretendard,"Malgun Gothic",sans-serif;padding:3px 10px;cursor:default}
`;

  const ACTIVITY_TYPES = [["과제", "#e8685c"], ["퀴즈", "#8e5ac8"], ["화상강의", "#2f7fd8"], ["토론", "#f0a030"], ["게시판", "#f08a3c"], ["설문조사", "#6b7685"], ["위키", "#7a5cc8"], ["채팅", "#17a2b8"], ["투표", "#3b8fdc"]];
  const RESOURCE_TYPES = [["파일", "#e8685c"], ["콘텐츠메이커", "#2f7fd8"], ["URL링크", "#2db37a"], ["웹문서", "#f0a030"], ["폴더", "#f0c040"], ["개요", "#6b7685"]];
  const GEAR_ITEMS = [["설정 편집", "settings"], ["삭제", "trash"], ["들여쓰기", "indent"], ["학생에게 비공개", "eye-off"], ["복제", "copy"]];      // 실제 화면의 이름과 순서 (교수님 피드백 11/18). 비공개로 바꾸면 "학생에게 공개"가 된다
  const QUICK_ADD = [["콘텐츠메이커", "play", "#7b8088"], ["화상수업", "video", "#2f80ed"], ["파일", "paperclip", "#4a90e2"], ["과제", "file", "#e8685c"]];      // 주차 영역 오른쪽 아래의 기본 추가 단추 네 가지 (실제 화면)

  let mounted = false, observer = null, timer = 0;
  const added = [];                                    // 우리가 만든 요소: 학생 화면으로 돌아가면 모두 걷어낸다
  const hiddenOriginals = [];                          // 숨겨 둔 원래 목록 항목

  // ---- 화면에 얹는 것들 -------------------------------------------------------------------------
  function ensureStyle() {
    if (document.getElementById("snowmate-ins-style")) return;
    const s = el("style", { id: "snowmate-ins-style" });
    s.textContent = PAGE_CSS;
    (document.head || document.documentElement).append(s);
  }

  // 매뉴얼: 강의실 홈 메뉴의 [학생화면 보기] 버튼. 누르면 학생 화면으로 돌아간다 (F9와 같다).
  function ensureStudentButton() {
    if (document.getElementById("snowmate-studentbtn")) return;
    const title = [...document.querySelectorAll(".card-title, h5, .block-title")].find((e) => e.textContent.trim() === "강의실 홈");
    const card = title && title.closest(".card, .block");
    const body = card && (card.querySelector(".card-body") || card);
    if (!body) return;
    const b = el("button", { id: "snowmate-studentbtn", class: "snowmate-studentbtn", type: "button", onclick: () => setRole("student") }, "학생 화면 보기");
    body.append(b); added.push(b);
  }

  // 학습활동·강의자료 패널: 교수자에게는 모든 유형이 [추가]와 함께 보인다(매뉴얼 ③). 겉모습만 같고 눌러도 아무 일이 없다.
  // 원래 목록은 숨겨 두고 학생 화면으로 돌아가면 되살린다.
  function rebuildActivityLists() {
    for (const [sel, types] of [["#module-activities", ACTIVITY_TYPES], ["#module-resources", RESOURCE_TYPES]]) {
      const ul = document.querySelector(`${sel} ul.activities`);
      if (!ul || ul.querySelector(".snowmate-addrow")) continue;
      [...ul.children].forEach((li) => { hiddenOriginals.push([li, li.style.display]); li.style.display = "none"; });
      for (const [label, color] of types) {
        const row = el("li", { class: "snowmate-addrow" },
          el("span", {}, el("i", { style: `background:${color}` }), label),
          el("button", { class: "snowmate-addchip", type: "button", style: label === "콘텐츠메이커" ? "cursor:pointer" : "", onclick: label === "콘텐츠메이커" ? (e) => { e.stopPropagation(); chooseWeek(e.currentTarget); } : null }, "추가"));
        ul.append(row); added.push(row);
      }
    }
  }

  // 매뉴얼 ④: 학습활동 아래의 「고급 설정」 패널 (겉모습만)
  function ensureAdvancedPanel() {
    if (document.getElementById("snowmate-advanced")) return;
    const act = document.querySelector(".block-coursemos-activity");
    if (!act) return;
    const card = el("div", { id: "snowmate-advanced", class: "block block-coursemos card" },
      el("div", { class: "card-header" }, el("h5", { class: "card-title" }, "고급 설정")),
      el("div", { class: "card-body" }, el("div", { style: "font-size:13px;padding:2px 4px;color:#4a5262" }, "› 고급 강좌 관리")));
    act.after(card); added.push(card);
  }

  // 주차 이름: 우리가 앞에 붙인 이동 핸들은 이름이 아니다
  const secName = (s) => { const h = s && s.querySelector(".sectionname"); if (!h) return ""; const c = h.cloneNode(true); c.querySelectorAll(".snowmate-move, .snowmate-badge").forEach((e) => e.remove()); return c.textContent.trim(); };
  const undo = [];                                     // 화면에서 바꾼 것을 되돌리는 함수들 (학생 화면으로 돌아갈 때)

  // ---- 남겨 두는 것 (11/24 결정): 주차에 추가한 영상 항목과 콘텐츠 목록의 업로드 기록 ------------------------------
  // 이 브라우저(chrome.storage.local)에 강좌별로 둔다. SNOWBOARD에는 저장하지 않으므로 다른 사람에게는 보이지 않는다. 확장 팝업의 「기록 초기화」가 지운다.
  // {강좌 번호: {items: [{id, sec: 주차 영역 id, src: 원본 영상 항목 id, title, video}], uploads: [{id, name, size, title, kind, stamp, src}]}}
  const SAVE_KEY = "snowmateInsSaved";
  const savedEls = [];                                 // 화면에 그린 남겨 둔 항목: 역할을 바꿔도 걷어내지 않는다
  const courseId = () => { const id = new URLSearchParams(location.search).get("id"); return /^\d+$/.test(id || "") ? id : null; };
  async function loadSaved() {
    const cid = courseId();
    if (!cid || !alive()) return { items: [], uploads: [] };
    try { const s = ((await chrome.storage.local.get(SAVE_KEY))[SAVE_KEY] || {})[cid] || {}; return { items: s.items || [], uploads: s.uploads || [] }; } catch (e) { return { items: [], uploads: [] }; }
  }
  let saveChain = Promise.resolve();
  const editSaved = (fn) => (saveChain = saveChain.then(async () => {          // 읽고 고쳐 쓰기를 차례로 (연달아 바꿔도 앞의 것을 덮지 않게)
    const cid = courseId();
    if (!cid || !alive()) return;
    const all = (await chrome.storage.local.get(SAVE_KEY))[SAVE_KEY] || {};
    const s = { items: [], uploads: [], ...(all[cid] || {}) };
    fn(s); all[cid] = s;
    await chrome.storage.local.set({ [SAVE_KEY]: all });
  }).catch(() => {}));
  let rendering = null;
  const renderSaved = () => (rendering = (rendering || Promise.resolve()).then(drawSaved));          // 겹쳐 불려도 같은 항목을 두 번 그리지 않게 차례로
  async function drawSaved() {
    const { items } = await loadSaved();
    for (const it of items) {
      if (document.querySelector(`[data-sm-saved="${CSS.escape(it.id)}"]`)) continue;
      const src = it.src && document.getElementById(it.src), sec = it.sec && document.getElementById(it.sec), list = sec && sec.querySelector("ul.section");
      if (!src || !list) continue;                                                // 원본 영상이나 주차가 페이지에 없으면 그리지 않는다
      const li = cloneItem(src, it.title, true);
      li.dataset.smSaved = it.id; li.dataset.smVideo = it.video || "";
      if (!it.video) videoIdOf(src).then((id) => { li.dataset.smVideo = id || ""; });
      list.append(li); savedEls.push(li);
    }
    if (mounted) ensureGears();
  }
  // ---- 보충 자료 (ADR-0043): 교수자가 올린 보충 자료는 그 주차 칸 끝에 PDF 항목으로 보인다 (교수님들이 보충 자료를 올리는 방식, F104) ----
  // 서버에 올린 것이 원본이라 교수자·학생 화면 모두 같다. 모양은 이 페이지의 실제 PDF 항목을 본떠 만들고, 누르면 그 PDF를 새 탭으로 연다.
  const supEls = [];
  async function drawSupplements() {
    const cid = courseId();
    if (!cid) return;
    const res = await api(`/supplements/course?course=${cid}`, "GET");
    const items = (res && res.ok && res.data && res.data.items) || [];
    supEls.splice(0).forEach((e) => e.remove());
    const pdfLi = [...document.querySelectorAll("li[id^=module-].modtype_ubfile")].find((x) => !x.dataset.smNew);
    const sections = [...document.querySelectorAll("li.section")];
    for (const it of items) {
      const sec = sections.find((s) => new RegExp(`^${it.week}\\s*주차`).test(secName(s)));
      const list = sec && sec.querySelector("ul.section");
      if (!list) continue;
      const name = `${it.title} 보충 자료`;
      let li;
      if (pdfLi) {
        li = cloneItem(pdfLi, name, false);
        li.querySelectorAll(".badge-completion-auto-y, .badge-completion-auto-n").forEach((b) => b.remove());
      } else {
        li = el("li", { class: "activity modtype_ubfile" }, el("div", { class: "activityinstance" }, el("a", { class: "aalink", href: "#" }, el("span", { class: "instancename" }, name))));
      }
      li.dataset.smSup = String(it.id);
      li.querySelectorAll("a").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); if (alive()) chrome.runtime.sendMessage({ type: "open-pdf", id: it.id }); }));
      list.append(li); supEls.push(li);
    }
  }
  document.addEventListener("snowmate-supplements-changed", () => drawSupplements());          // 교수자 화면에서 올리거나 내리면 바로 다시 그린다
  const saveUpload = (c) => { c.id = c.id || `u${Date.now().toString(36)}`; const u = { id: c.id, name: c.name, size: c.size, title: c.title, kind: c.kind, stamp: c.stamp, src: (c.videoLi && c.videoLi.id) || "" }; editSaved((s) => { s.uploads = [u, ...s.uploads.filter((x) => x.id !== u.id)].slice(0, 30); }); };
  const dropUpload = (c) => { if (c.id) editSaved((s) => { s.uploads = s.uploads.filter((x) => x.id !== c.id); }); };
  async function restoreUploads() {
    const { uploads } = await loadSaved();
    if (!mounted) return;
    uploads.filter((u) => !uploaded.some((x) => x.id === u.id)).forEach((u) => uploaded.push({ ...u, videoLi: (u.src && document.getElementById(u.src)) || null, dur: "" }));
  }
  // 매뉴얼 「자료/활동 편집(공통)」(실제 이름은 설정 편집, 학생에게 비공개 — 교수님 피드백 11/18): 설정은 등록한 것의 설정을 바꾸고, 삭제는 지우고, 들여쓰기는 오른쪽으로 들여 쓰고, 감추기는 학습자에게 보이지 않게 하고, 복제는 같은 것을 만든다.
  function cloneItem(src, title, keepLinks = false) {          // keepLinks: 남겨 두는 추가 항목은 누르면 연결한 영상으로 간다
    const li = src.cloneNode(true);
    li.removeAttribute("id"); li.dataset.smNew = "1"; li.dataset.smVideo = "";
    li.querySelectorAll("[id]").forEach((e) => e.removeAttribute("id"));
    li.querySelectorAll(".snowmate-gear, .snowmate-move, .snowmate-badge").forEach((e) => e.remove());
    li.style.opacity = ""; li.style.paddingLeft = ""; li.style.display = ""; delete li.dataset.smHide; delete li.dataset.smIndent;
    if (!keepLinks) li.querySelectorAll("a").forEach((a) => { a.setAttribute("href", "#"); a.addEventListener("click", (e) => e.preventDefault()); });
    const nm = li.querySelector(".instancename");
    if (nm && title != null) { [...nm.childNodes].forEach((n) => { if (n.nodeType === 3) n.nodeValue = ""; }); nm.insertBefore(document.createTextNode(title), nm.firstChild); }
    if (keepLinks) {                                                                         // 남겨 두는 항목은 옆 항목들처럼 보이게: 날짜·길이는 연결한 영상의 것을 두고, 학습 완료 표시는 「아직 안 함」으로
      const notYet = document.querySelector("li[id^=module-] .badge-completion-auto-n");
      li.querySelectorAll(".badge-completion-auto-y").forEach((b) => { if (notYet) b.replaceWith(notYet.cloneNode(true)); else b.remove(); });
    } else li.querySelectorAll(".displayoptions, .actions").forEach((e) => e.remove());          // 화면에서만 잠깐 있는 새 항목에는 날짜·길이와 학생의 학습 완료 표시가 없다
    return li;
  }
  function gearAction(name, li, isVideo) {
    if (name === "설정 편집") { if (isVideo) openAddPage({ edit: li }); return; }
    if (name === "삭제" && li.dataset.smSaved) { const id = li.dataset.smSaved; li.remove(); savedEls.splice(savedEls.indexOf(li), 1); editSaved((s) => { s.items = s.items.filter((x) => x.id !== id); }); return; }          // 남겨 둔 추가 항목은 정말 지운다
    if (name === "삭제") { const d = li.style.display; li.style.display = "none"; undo.push(() => { li.style.display = d; }); return; }
    if (name === "들여쓰기") { const p = li.style.paddingLeft; const on = li.dataset.smIndent === "1"; li.style.paddingLeft = on ? p : "32px"; li.dataset.smIndent = on ? "" : "1"; undo.push(() => { li.style.paddingLeft = ""; li.dataset.smIndent = ""; }); return; }
    if (name === "학생에게 비공개" || name === "학생에게 공개") {
      const on = li.dataset.smHide === "1";                                  // 이미 비공개면 공개로 돌린다
      li.style.opacity = on ? "" : ".45"; li.dataset.smHide = on ? "" : "1";
      const old = li.querySelector(".snowmate-badge");
      if (on) { if (old) old.remove(); } else if (!old) { const b = el("span", { class: "snowmate-badge" }, "비공개"); (li.querySelector(".activityinstance") || li).prepend(b); }
      undo.push(() => { li.style.opacity = ""; li.dataset.smHide = ""; const b = li.querySelector(".snowmate-badge"); if (b) b.remove(); });
      return;
    }
    if (name === "복제") { const c = cloneItem(li, null); li.after(c); added.push(c); ensureGears(); if (li.dataset.smVideo) c.dataset.smVideo = li.dataset.smVideo; else videoIdOf(li).then((id) => { c.dataset.smVideo = id || ""; }); }
  }
  // 편집 모드: 주차 영역마다 [+ 자료 및 활동 추가] (매뉴얼 등록 방법 3)
  function ensureWeekAdders() {
    const weeks = sections();
    document.querySelectorAll("li.section").forEach((s) => {                          // 「이번주 강의」의 복사본에도 단추를 둔다 (이름으로 주차를 찾는다)
      if (s.querySelector(".snowmate-weekadd")) return;
      const name = secName(s);
      const i = weeks.findIndex((x) => x.name === name);
      const ul = s.querySelector("ul.section");
      if (i < 0 || !ul) return;
      const tiles = QUICK_ADD.map(([label, glyph, color]) => el("button", { type: "button", class: "snowmate-qtile", title: label, onclick: (e) => {
        e.stopPropagation(); closePop();
        if (label === "콘텐츠메이커") openAddPage({ week: i });               // 나머지 셋은 겉모습만 같다
      } }, el("i", { style: `background:${color}` }, SMI(glyph, 14)), el("span", {}, label)));
      const more = el("button", { type: "button", class: "snowmate-addmore", onclick: (e) => { e.stopPropagation(); chooseAll(e.currentTarget, i); } }, [SMI("plus", 15), "자료 및 활동 추가"]);
      const w = el("div", { class: "snowmate-weekadd" }, el("div", { class: "snowmate-quick" }, el("div", { class: "snowmate-qrow" }, tiles), more));
      ul.after(w); added.push(w);
    });
  }


  // 학생 화면의 바탕을 매뉴얼 「강의실 홈」(2. 강의실 홈 ①~⑤)의 교수자 화면에 맞춘다: 왼쪽 메뉴는 접힌 네 항목, 강의 개요는 공지사항 → Q&A 순서,
  // 매뉴얼에 없는 학생용 요소(과목공지 상자, 학습 완료 표시, 진도 표시)는 가린다. 학생 화면으로 돌아가면 모두 되돌린다 (undo).
  function ensureManualHome() {
    document.body.classList.add("snowmate-ins");
    document.querySelectorAll(".block-coursemos-menu ul.topmenu > li.expand").forEach((li) => {         // 하위 메뉴를 접는다 (매뉴얼: 강의정보 ▴ 성적/출석관리 ▴ 수강생 알림 ▴ 강좌 관리 ▴)
      li.classList.remove("expand"); undo.push(() => li.classList.add("expand"));
    });
    const hide = (e) => { if (e && e.style.display !== "none") { e.style.display = "none"; undo.push(() => { e.style.display = ""; }); } };
    hide(document.querySelector(".course-announcement"));                                                // 과목공지 상자는 매뉴얼에 없다
    const prog = [...document.querySelectorAll("#page-content *")].find((e) => e.children.length <= 1 && /^진도\s*\??$/.test(e.textContent.trim()));          // 본문 안에서만 찾는다 (페이지가 바뀔 때마다 문서 전체를 훑지 않게)
    hide(prog);
    // 강의 개요의 아이콘 순서: 공지사항, Q&A
    const boards = [...document.querySelectorAll("#section-0 ul.section > li.activity.ubboard")];
    const notice = boards.find((e) => /공지사항/.test(e.textContent)), qna = boards.find((e) => /Q\s*&\s*A/i.test(e.textContent));
    if (notice && qna && qna.compareDocumentPosition(notice) & Node.DOCUMENT_POSITION_FOLLOWING) {
      qna.parentElement.insertBefore(notice, qna); undo.push(() => notice.parentElement && notice.parentElement.insertBefore(qna, notice));
    }
  }

  function closeMenus() { document.querySelectorAll(".snowmate-menu, .snowmate-pop").forEach((m) => m.remove()); }          // 열려 있는 메뉴·목록을 모두 닫는다

  // 편집 모드의 톱니바퀴: 모든 항목에 달고 메뉴는 매뉴얼의 다섯 개를 보인다. 시연 경로인 영상(콘텐츠메이커)의 「설정」만 동작한다.
  // 아이콘 위에 이름이 놓이는 타일형 목록이면 이동 핸들은 아이콘 옆 가운데, 톱니바퀴는 이름 아래 가운데에 맞춘다
  const tileOf = (holder) => { const img = holder.querySelector("img.activityicon"); if (img && img.offsetHeight >= 40) holder.classList.add("snowmate-tile"); };
  function ensureGears() {
    document.querySelectorAll("li.activity").forEach((li) => {
      if (li.querySelector(".snowmate-gear")) return;
      const holder = li.querySelector(".activityinstance");
      if (!holder) return;
      const isVideo = li.classList.contains("modtype_xncommons");
      const gear = el("button", { class: "snowmate-gear", type: "button", title: "편집", "aria-label": "편집", onclick: (e) => {
        e.preventDefault(); e.stopPropagation(); closeMenus();
        const r = gear.getBoundingClientRect();
        const menu = el("div", { class: "snowmate-menu", style: `left:${Math.max(8, Math.min(r.left - 90, window.innerWidth - 150))}px;top:${Math.min(r.bottom + 4, window.innerHeight - 190)}px` },
          GEAR_ITEMS.map(([name, icon]) => { const shown = name === "학생에게 비공개" && li.dataset.smHide === "1"; const label = shown ? "학생에게 공개" : name; return el("button", { type: "button", onclick: () => { closeMenus(); gearAction(label, li, isVideo); } }, el("i", { class: "snowmate-mi" }, SMI(shown ? "eye" : icon, 16)), label); }));
        document.body.append(menu);
      } }, SMI("settings", 16));
      holder.append(gear); added.push(gear); tileOf(holder);
    });
  }

  // 편집 모드의 왼쪽 이동 핸들: 항목이나 주차를 바로 옮길 수 있는 메뉴 (실제 화면, 교수님 피드백 11/18). 위로·아래로, 그리고 다른 주차로.
  function moveMenu(anchor, node, isSection) {
    closeMenus();
    const r = anchor.getBoundingClientRect();
    const place = (fn) => { const parent = node.parentElement, next = node.nextSibling; fn(); undo.push(() => parent && parent.insertBefore(node, next)); };
    const shown = (x) => x.style.display !== "none";                                   // 「삭제」로 숨긴 항목과는 자리를 바꾸지 않는다 (바꿔도 화면에서는 아무 일도 없어 보인다)
    const up = () => { let p = node.previousElementSibling; while (p && !shown(p)) p = p.previousElementSibling; if (p) place(() => p.before(node)); };
    const down = () => { let n = node.nextElementSibling; while (n && !shown(n)) n = n.nextElementSibling; if (n) place(() => n.after(node)); };
    const items = [["위로 이동", up], ["아래로 이동", down]];
    if (!isSection) sections().forEach((x) => { const ul = x.s && x.s.querySelector("ul.section"); if (ul) items.push([`${x.name}로 이동`, () => place(() => ul.append(node))]); });
    const menu = el("div", { class: "snowmate-menu", style: `left:${Math.max(8, Math.min(r.right + 6, window.innerWidth - 260))}px;top:${Math.max(8, Math.min(r.top, window.innerHeight - 40 - items.length * 34))}px;max-height:60vh;overflow:auto` },
      items.map(([label, fn]) => el("button", { type: "button", onclick: () => { closeMenus(); fn(); } }, label)));
    document.body.append(menu);
  }
  function ensureMoveHandles() {
    const make = (node, isSection) => el("button", { class: "snowmate-move", type: "button", title: "위치 이동", "aria-label": "위치 이동", onclick: (e) => { e.preventDefault(); e.stopPropagation(); moveMenu(e.currentTarget, node, isSection); } }, SMI("move", 16));
    document.querySelectorAll("li.activity").forEach((li) => {
      const holder = li.querySelector(".activityinstance");
      if (!holder || holder.querySelector(".snowmate-move")) return;
      const h = make(li, false);
      holder.prepend(h); added.push(h); tileOf(holder);
    });
    document.querySelectorAll("li.section").forEach((s) => {
      const head = s.querySelector(".sectionname");
      if (!head || head.querySelector(".snowmate-move")) return;
      const h = make(s, true);
      head.prepend(h); added.push(h);
    });
  }

  function ensureFabs() {
    if (document.querySelector(".snowmate-fabs")) return;
    const edit = el("button", { class: "snowmate-fab", type: "button", title: "편집 모드", "aria-label": "편집 모드", style: "background:#1e8e5a", onclick: () => {
      const on = document.body.classList.toggle("snowmate-edit");
      edit.classList.toggle("on", on);
    } }, SMI("pencil", 20));
    const plus = el("button", { class: "snowmate-fab", type: "button", title: "자료·활동 추가", "aria-label": "자료·활동 추가", style: "background:#e5484d", onclick: (e) => { e.stopPropagation(); chooseGroup(plus, null); } }, SMI("plus", 22));
    const share = el("button", { class: "snowmate-fab", type: "button", title: "공유", "aria-label": "공유", style: "background:#17a2b8" }, SMI("share", 20));
    const box = el("div", { class: "snowmate-fabs" }, edit, plus, share);
    document.body.append(box); added.push(box);
  }

  function ensureAll() {
    if (!mounted || !alive()) return;
    ensureStyle(); ensureManualHome(); ensureStudentButton(); rebuildActivityLists(); ensureAdvancedPanel(); ensureGears(); ensureMoveHandles(); ensureWeekAdders(); ensureFabs();
    if (savedEls.some((li) => !li.isConnected)) { savedEls.splice(0, savedEls.length, ...savedEls.filter((li) => li.isConnected)); renderSaved(); }          // 페이지가 다시 그려져 빠진 항목만 다시 그린다
    if (supEls.some((li) => !li.isConnected)) drawSupplements();
  }

  // ---- 콘텐츠와 영상 ---------------------------------------------------------------------------------
  const courseVideos = () => [...document.querySelectorAll("li[id^=module-].modtype_xncommons")].filter((x) => !x.dataset.smNew);
  const sections = () => [...document.querySelectorAll("li.section[id^=section-]")]
    .map((s) => ({ s, name: secName(s) }))
    .filter((x) => /주차|토픽/.test(x.name));
  const videoOfWeek = (sec) => (sec && [...sec.querySelectorAll("li.modtype_xncommons")].find((x) => !x.dataset.smNew)) || courseVideos()[0] || null;

  async function videoIdOf(li) {
    if (!li) return null;
    if (li.dataset && li.dataset.smVideo) return li.dataset.smVideo;                  // 새로 추가한 콘텐츠: 적용한 영상의 id를 들고 있다
    const a = li.querySelector("a.aalink");
    const cmid = a && new URL(a.getAttribute("href"), location.href).searchParams.get("id");
    if (!cmid || !/^\d+$/.test(cmid)) return null;
    return window.SnowmateVideoId.resolve(cmid);
  }
  const titleOf = (li) => {
    const n = li.querySelector(".instancename");
    return n ? [...n.childNodes].filter((x) => x.nodeType === 3).map((x) => x.nodeValue).join("").trim() : "";
  };
  const fmtSize = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)}MB` : `${Math.max(1, Math.round(n / 1024))}KB`);
  const pad2 = (n) => String(n).padStart(2, "0");
  const stampOf = (d) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;

  // 매뉴얼 「콘텐츠 선택」의 콘텐츠 등록 방식 카드 (설명은 매뉴얼 캡처의 글)
  const KINDS = [
    ["ReadyStream", "ReadyStream으로 제작한 콘텐츠 파일을 업로드 할 수 있습니다. 기존 저작도구로 만든 SSZ 파일도 업로드할 수 있습니다."],
    ["EverLec", "EverLec으로 제작한 MP4 강의 녹화 영상과 목차 파일을 업로드 할 수 있습니다. 무변환 업로드로 즉시 게시할 수 있습니다."],
    ["LectureDeck", "강의 녹화 자동화 도구인 LectureDeck으로 제작한 영상을 수동 등록이 필요할 때 업로드할 수 있습니다."],
    ["Zoom 녹화 영상", "Zoom 화상강의 녹화 영상 MP4 파일을 업로드 할 수 있습니다. 무변환으로 등록되어 업로드 후 즉시 게시할 수 있습니다."],
    ["MP4 동영상", "MP4 동영상 파일을 업로드할 수 있습니다. 무변환으로 등록되어 업로드 후 즉시 게시할 수 있습니다."],
    ["기타 동영상", "다양한 형식의 동영상 파일을 업로드 할 수 있습니다. 업로드 후 MP4 형식으로 변환 과정을 거치게 됩니다."],
    ["웹링크", "다양한 웹 사이트 주소를 등록할 수 있습니다. 해당 페이지의 제목과 설명을 자동으로 가져옵니다."],
    ["소셜미디어", "다양한 웹 사이트 주소를 등록할 수 있습니다. 해당 페이지의 제목과 설명을 자동으로 가져옵니다."],
  ];
  const KIND_ICON = { ReadyStream: "circle-play", EverLec: "mic", LectureDeck: "layers", "Zoom 녹화 영상": "video", "MP4 동영상": "play", "기타 동영상": "circle-play", 웹링크: "link", 소셜미디어: "share" };
  const uploaded = [];                                  // 이번에 올린 콘텐츠: 「콘텐츠 목록」의 내 콘텐츠에 보인다 (학생 화면으로 돌아가면 사라진다)

  // 영상 항목이 어느 강좌의 몇 주차인지 (강좌 번호는 주소의 id, 주차는 주차 이름의 숫자나 섹션 번호)
  function courseMetaOf(li) {
    const id = new URLSearchParams(location.search).get("id");
    if (!li || !/^\d+$/.test(id || "")) return null;
    const h = document.querySelector(".page-header-headings h1, #page-header h1, h1");
    const sec = li.closest("li.section");
    const m = ((sec && secName(sec)) || "").match(/(\d+)\s*주/) || ((sec && sec.id) || "").match(/section-(\d+)/);
    const n = li.querySelector(".instancename");
    return { title: ((n && n.textContent) || "").replace(/\s*콘텐츠메이커\s*$/, "").trim().slice(0, 120), course: { id, title: ((h && h.textContent) || "").trim().slice(0, 80), week: m ? Number(m[1]) : null } };
  }

  // 「콘텐츠 선택」 팝업. opt: {li: 설정을 바꾸는 영상 항목, getWeek: 지금 고른 주차 영역, onPick: 콘텐츠를 [선택]했을 때}
  let closeModal = null;                                                           // 열린 「콘텐츠 선택」 팝업을 닫는 함수 (진행 확인 타이머와 Esc 처리도 같이 걷는다)
  function openModal(opt = {}) {
    if (closeModal) closeModal();
    const old = document.getElementById("snowmate-ins-modal"); if (old) old.remove();
    const host = el("div", { id: "snowmate-ins-modal" });
    const shadow = host.attachShadow({ mode: "open" });
    shadow.append(el("link", { rel: "stylesheet", href: chrome.runtime.getURL("instructor.css") }));
    let file = null, poll = 0, busy = false, kind = "MP4 동영상", tab = "reg", repaintList = null;          // repaintList: 콘텐츠 목록이 보이는 동안 자동 생성 진행을 그 줄에 다시 그린다
    const targetLi = () => opt.li || videoOfWeek(opt.getWeek ? opt.getWeek() : null);

    const prevOverflow = document.documentElement.style.overflow;
    document.documentElement.style.overflow = "hidden";                 // 팝업이 떠 있는 동안 뒤의 페이지는 스크롤되지 않게
    const close = () => { clearInterval(poll); poll = 0; host.remove(); document.documentElement.style.overflow = prevOverflow; document.removeEventListener("keydown", onKey, true); if (closeModal === close) closeModal = null; };
    closeModal = close;
    const onKey = (e) => { if (e.key === "Escape") close(); };
    document.addEventListener("keydown", onKey, true);

    const root = el("div", { class: "overlay", onclick: (e) => { if (e.target === root) close(); } });
    const dlg = el("div", { class: "dlg", role: "dialog", "aria-modal": "true", "aria-label": "콘텐츠 선택" });
    const head = el("div", { class: "dlg-head" }, el("b", {}, "콘텐츠 선택"), el("button", { class: "x", type: "button", "aria-label": "닫기", onclick: close }, SMI("x", 20)));
    const tabBtn = (id, label) => el("button", { type: "button", class: "tab", "data-tab": id, onclick: () => { if (id === "make") return; clearInterval(poll); poll = 0; tab === id && id === "reg" ? showGrid() : show(id); } }, label);
    const tabs = el("div", { class: "tabs" }, tabBtn("reg", "콘텐츠 등록"), tabBtn("list", "콘텐츠 목록"), tabBtn("make", "콘텐츠 제작"));
    const side = el("div", { class: "side" });
    const main = el("div", { class: "main" });
    const usage = el("div", { class: "usage" }, el("i", {}, SMI("chart", 15)), "사용량");
    dlg.append(head, tabs, el("div", { class: "body" }, el("div", { class: "sidewrap" }, side, usage), main));
    root.append(dlg);
    shadow.append(root);
    document.body.append(host);

    function show(id, selected) {
      tab = id;
      tabs.querySelectorAll(".tab").forEach((b) => b.classList.toggle("on", b.dataset.tab === id));
      repaintList = null;
      if (id === "reg") showGrid(); else if (id === "list") showList(selected); else { side.replaceChildren(); main.replaceChildren(); }
    }

    // ---- 콘텐츠 등록: 전체보기(카드) → 종류별 업로드 화면 → 양식 ----
    function paintKinds(current) {
      side.replaceChildren(el("ul", { class: "kinds" }, [["전체보기", "list"], ...KINDS.map(([k]) => [k, KIND_ICON[k]])].map(([k, ico]) =>
        el("li", { class: k === current ? "on" : "", onclick: () => (k === "전체보기" ? showGrid() : showUpload(k)) }, el("i", {}, SMI(ico, 16)), k))));
    }
    function showGrid() {
      paintKinds("전체보기");
      main.replaceChildren(el("div", { class: "cards" }, KINDS.map(([k, d]) =>
        el("button", { type: "button", class: "kcard", onclick: () => showUpload(k) }, el("b", {}, el("i", {}, SMI(KIND_ICON[k], 16)), k), el("span", {}, d)))));
    }
    const picker = el("input", { type: "file", hidden: true, onchange: () => { if (picker.files && picker.files[0]) { file = picker.files[0]; showForm(); } } });
    function showUpload(k) {
      kind = k;
      paintKinds(k);
      picker.accept = /ReadyStream|웹링크|소셜/.test(k) ? "" : "video/*";
      main.replaceChildren(el("div", { class: "upbox" },
        el("div", { class: "pick-ico" }, k === "ReadyStream" ? "SSZ" : "MP4"),
        el("button", { class: "btn primary big", type: "button", onclick: () => picker.click() }, "저작도구 콘텐츠 업로드"),
        el("p", {}, KINDS.find(([n]) => n === k)[1])), picker);
    }

    // 업로드가 끝난 뒤의 기본 정보 양식 (매뉴얼 (7)) + SNOW:MATE 제안 카드
    function showForm() {
      const name = file ? file.name : "강의 영상.mp4";
      const base = name.replace(/\.[^.]+$/, "");
      const lectureTitle = base;
      let idReady = videoIdOf(targetLi());
      const subChip = el("span", { class: "ftext" }, "선택된 파일 없음"), txtChip = el("span", { class: "ftext" }, "선택된 파일 없음");
      const card = el("div", { class: "sm-card" });
      const card$ = { paint: null };
      const stamp = stampOf(new Date());
      const fbox = (textEl) => el("div", { class: "filebox" }, el("span", { class: "fbtn" }, "파일 선택"), textEl);
      const radios = (nm, items) => items.map(([label, on]) => el("label", { class: "opt" }, el("input", { type: "radio", name: nm, checked: on }), label));
      const titleIn = el("input", { type: "text", value: lectureTitle, "aria-label": "제목" });
      const form = el("div", { class: "form" },
        el("div", { class: "info" },
          el("div", { class: "thumb" }),
          el("dl", {}, el("dt", {}, "유형"), el("dd", {}, kind), el("dt", {}, "등록 일시"), el("dd", {}, stamp),
            el("dt", {}, "용량"), el("dd", {}, file ? fmtSize(file.size) : "-"), el("dt", {}, "저작자"), el("dd", {}, "")),
          el("div", { class: "okbar" }, "콘텐츠 등록이 완료되었습니다.")),
        card,                                                         // 제안은 양식 맨 위에 두어서 스크롤 없이 바로 보이게 한다
        el("div", { class: "sect" }, "기본 정보"),
        el("div", { class: "cols" },
          el("div", { class: "col" },
            el("div", { class: "rowf" }, el("b", {}, "폴더"), el("select", {}, el("option", {}, "미분류"))),
            titleIn,
            el("textarea", { rows: "2", placeholder: "설명", "aria-label": "설명" }),
            el("input", { type: "text", placeholder: "태그(예: 홍길동, 학습, 정규강의)", "aria-label": "태그" }),
            el("div", { class: "fnote flush" }, "※ 태그는 (,) 쉼표로 구분할 수 있습니다."),
            el("div", { class: "rowf" }, el("b", {}, "공개 설정"), radios("pub", [["공개", true], ["비공개", false]]))),
          el("div", { class: "col" },
            el("div", { class: "rowf" }, el("b", {}, "자막"), fbox(subChip)),
            el("div", { class: "fnote" }, "*.vtt, *.smi, *.srt"),
            el("div", { class: "rowf" }, el("b", {}, "시작시 자막표시"), radios("cap", [["자막 ON", false], ["자막 OFF", true]])),
            el("div", { class: "rowf" }, el("b", {}, "스크립트"), fbox(txtChip)),
            el("div", { class: "fnote" }, "*.txt"),
            el("div", { class: "rowf" }, el("b", {}, "기본 인트로"), radios("intro", [["사용", true], ["사용안함", false]])))),
        el("div", { class: "foot" },
          el("button", { class: "btn primary", type: "button", onclick: () => {
            const c = { name, size: file ? file.size : 0, title: titleIn.value.trim() || base, kind, stamp, videoLi: targetLi(), dur: "" };
            uploaded.unshift(c); saveUpload(c);
            card$.c = c;
            if (consent.checked && !card$.started) { showLoading(c); startPrep(); return; }      // 동의했으면 「완료」 한 번으로 자동 생성까지: 마스코트 로딩 화면이 진행을 보여 주고, 끝나면 목록으로 간다
            show("list", c);                                          // 매뉴얼 (8): 완료하면 「콘텐츠 목록」에서 콘텐츠를 골라 [선택]한다
          } }, "완료"),
          el("button", { class: "btn", type: "button", onclick: () => showUpload(kind) }, "취소")));
      main.replaceChildren(form);

      // 제안 카드: offer → running → ready / error
      const consent = el("input", { type: "checkbox", id: "consent" });
      const retryBtn = el("button", { class: "btn primary", type: "button" }, "다시 시도");
      const head2 = (t) => el("div", { class: "sm-head" }, el("img", { src: `${assetBase()}img/mascot-prof.png`, alt: "", width: "28", height: "28" }), el("b", {}, "SNOW:MATE"), el("span", {}, t));
      const bar = (s) => el("div", { class: "prog" }, el("div", { class: "prog-bar", style: `width:${Math.round(s.progress * 100)}%` }));

      card$.paint = (s, msg) => {
        if (card$.load) card$.load(s, msg);                                                  // 마스코트 로딩 화면이 떠 있으면 그 화면을 갱신한다
        if (card$.c) {                                                                      // 목록의 새 항목 줄에 보일 진행 글
          card$.c.prog = msg ? msg : !s ? "" : s.state === "running" ? `${s.stage_label} ${Math.round(s.progress * 100)}%` : s.state === "ready" ? "자막·스크립트 생성 완료" : s.state === "error" ? (s.error || "처리하지 못했습니다.") : "";
          card$.c.progErr = !!msg || (s && s.state === "error");
          if (repaintList) repaintList();
        }
        if (msg) { card$.started = false; card.replaceChildren(head2("자막·스크립트 자동 생성"), el("p", { class: "err" }, msg), el("label", { class: "chk" }, consent, "음성을 SNOWCHAT AI로 처리하는 것에 동의합니다.")); return; }
        if (s && s.state === "running") {
          card.replaceChildren(head2("자막·스크립트 자동 생성"), el("p", {}, `${s.stage_label} ${Math.round(s.progress * 100)}%`), bar(s),
            s.stage === "upload" ? el("p", { class: "note" }, "올리는 중에는 창을 닫지 마세요.") : "");
          return;
        }
        if (s && s.state === "error") {
          card.replaceChildren(head2("자막·스크립트 자동 생성"), el("p", { class: "err" }, s.error || "처리하지 못했습니다."), el("div", { class: "row" }, retryBtn));
          return;
        }
        if (s && s.state === "ready") {
          subChip.textContent = `${base}.srt`; txtChip.textContent = `${base}.txt`;
          if (!card$.filesLoaded) {                                                  // 받아쓴 내용으로 만든 자막·스크립트를 칸의 이름을 눌러 내려받게 한다 (T30g)
            card$.filesLoaded = true;
            const offer = (chip, name, text) => {
              chip.replaceChildren(SMI("download", 14), name); chip.classList.add("dl"); chip.title = "내려받기";
              chip.onclick = () => { const a = el("a", { href: URL.createObjectURL(new Blob(["﻿" + text], { type: "text/plain;charset=utf-8" })), download: name }); document.body.append(a); a.click(); a.remove(); };
            };
            idReady.then(async (id) => {
              const r = id ? await api(`/lecture/${id}/files`, "GET") : null;
              if (r && r.ok && r.data.cues) { offer(subChip, `${base}.srt`, r.data.srt); offer(txtChip, `${base}.txt`, r.data.txt); }
            });
          }
          subChip.parentElement.classList.add("filled"); txtChip.parentElement.classList.add("filled");
          const mins = s.stats && s.stats.audio_sec ? Math.round(s.stats.audio_sec / 60) : 0;
          const skipped = !!(s.stats && s.stats.skipped);
          card.replaceChildren(head2("완료"), el("p", {}, skipped ? "이미 준비된 영상" : `${s.speech}개 구간${mins ? ` · ${mins}분` : ""}`));
          return;
        }
        card.replaceChildren(head2("자막·스크립트 자동 생성"),
          el("label", { class: "chk" }, consent, "음성을 SNOWCHAT AI로 처리하는 것에 동의합니다."));          // 동의 한 줄만: 동의하고 「완료」를 누르면 자동 생성이 시작된다
      };

      // 동의하고 「완료」를 누른 뒤의 마스코트 로딩 화면: 단계와 진행률을 보여 주고, 끝나면 「콘텐츠 목록」으로 넘어간다. 실패하면 이유와 다시 시도
      const showLoading = (c) => {
        repaintList = null;
        const img = el("img", { class: "ld-mascot", src: `${assetBase()}img/mascot-prof.png`, alt: "", width: "84", height: "84" });
        const label = el("div", { class: "ld-text" }, "올리는 중");
        const pct = el("div", { class: "ld-pct" }, "0%");
        const fill = el("div", { class: "prog-bar", style: "width:0%" });
        const note = el("div", { class: "ld-note" }, "올리는 중에는 창을 닫지 마세요.");
        const box = el("div", { class: "ld" }, img, label, el("div", { class: "prog ld-prog" }, fill), pct, note);
        main.replaceChildren(box);
        let n = 0;
        const blink = setInterval(() => { if (!box.isConnected) return clearInterval(blink); n += 1; img.src = `${assetBase()}img/${n % 2 ? "mascot-look" : "mascot-prof"}.png`; }, 2000);      // 번갈아 위를 올려다보며 생각하는 모습 (교수자 피드백 화면의 기다림과 같다)
        card$.load = (st, msg) => {
          if (!box.isConnected) { card$.load = null; return; }
          if (msg || (st && st.state === "error")) {
            card$.load = null;
            box.replaceChildren(el("img", { class: "ld-mascot still", src: `${assetBase()}img/mascot-sad.png`, alt: "", width: "84", height: "84" }),
              el("div", { class: "ld-text err" }, msg || st.error || "처리하지 못했습니다."),
              el("div", { class: "ld-row" }, el("button", { class: "btn", type: "button", onclick: () => show("list", c) }, "목록으로"), el("button", { class: "btn primary", type: "button", onclick: async () => { const id = await idReady; if (id) await api(`/lecture/${id}/reset`, "POST", {}); uploaded.splice(uploaded.indexOf(c), 1); dropUpload(c); card$.started = false; showForm(); } }, "다시 시도")));          // 실패한 진행을 지우고 양식으로 돌아간다 (목록의 같은 항목이 두 번 생기지 않게)
            return;
          }
          if (st && st.state === "ready") { card$.load = null; show("list", c); return; }
          if (st && st.state === "running") {
            label.textContent = st.stage_label; pct.textContent = `${Math.round(st.progress * 100)}%`; fill.style.width = `${Math.round(st.progress * 100)}%`;
            note.hidden = st.stage !== "upload";
          }
        };
      };

      const track = async () => {
        if (!host.isConnected) { clearInterval(poll); poll = 0; return; }
        const id = await idReady;
        if (!id) return;
        const res = await api(`/lecture/${id}/status`, "GET");
        if (!res || !res.ok) return;
        card$.paint(res.data);
        if (["ready", "idle", "error"].includes(res.data.state)) { clearInterval(poll); poll = 0; }
      };

      // 고른 영상 파일을 조각(6MB)으로 잘라 background를 거쳐 서버로 보낸다. 서버는 받는 대로 이어 붙이고, 다 받으면 처리를 시작한다.
      const CHUNK = 6 * 1024 * 1024;
      const readBase64 = (part) => new Promise((resolve, reject) => { const r = new FileReader(); r.onload = () => resolve(String(r.result).split(",")[1] || ""); r.onerror = reject; r.readAsDataURL(part); });
      const sendFile = async (id) => {
        for (let off = 0; off < file.size; off += CHUNK) {
          const b64 = await readBase64(file.slice(off, Math.min(off + CHUNK, file.size)));
          const res = await new Promise((resolve) => { try { chrome.runtime.sendMessage({ type: "lecture-chunk", videoId: id, offset: off, base64: b64 }, (x) => resolve(chrome.runtime.lastError ? null : x)); } catch (e) { resolve(null); } });
          if (!res || !res.ok) throw new Error(res && res.status ? String(res.status) : "network");
        }
      };
      const fail = (msg) => { clearInterval(poll); poll = 0; card$.paint(null, msg); };

      const startPrep = async () => {
        if (busy || !consent.checked) return;
        busy = true; card$.started = true;
        const id = await idReady;
        if (!id) { busy = false; return card$.paint(null, "영상 정보를 읽지 못했습니다. 새로 고침 후 다시 시도하세요."); }
        if (!file) { busy = false; return card$.paint(null, "파일을 찾지 못했습니다. 다시 선택하세요."); }
        const meta = courseMetaOf(targetLi());                      // 어느 강좌의 몇 주차 영상인지 서버에 알린다 (교수자 화면이 강좌별로 나뉘고, 질문이 다른 주차 내용인지 가리는 데 쓴다)
        if (meta) { try { chrome.runtime.sendMessage({ type: "material-meta", videoId: id, title: meta.title, course: meta.course }); } catch (e) { /* 알리지 못해도 올리기는 계속한다 */ } }
        const res = await api(`/lecture/${id}/prepare`, "POST", { filename: name, size: file.size, consent: true });
        busy = false;
        if (!res) return card$.paint(null, "서버에 연결하지 못했습니다.");
        if (res.status === 401 || res.status === 503) return card$.paint(null, "교수자 접근 코드가 필요합니다. 툴바의 SNOW:MATE 아이콘에서 입력하세요.");
        if (res.status === 409) return card$.paint(null, "이미 준비 중입니다.");
        if (!res.ok) return card$.paint(null, "시작하지 못했습니다. 파일 크기를 확인하세요.");
        card$.paint(res.data);
        clearInterval(poll); poll = setInterval(track, 800);
        sendFile(id).catch(() => fail("파일을 올리지 못했습니다."));
      };
      retryBtn.addEventListener("click", async () => {
        const id = await idReady;
        if (id) await api(`/lecture/${id}/reset`, "POST", {});
        consent.checked = false; card$.started = false;
        card$.paint(null);
      });

      card$.paint(null);
      idReady.then((id) => id && api(`/lecture/${id}/status`, "GET").then((res) => {          // 이미 진행 중이거나 준비된 영상이면 그 상태를 이어서 보여 준다
        if (!host.isConnected) return;                                                 // 그 사이에 팝업이 닫혔다
        if (res && res.ok && res.data.state !== "idle") { card$.paint(res.data); if (res.data.state === "running") { clearInterval(poll); poll = setInterval(track, 800); } }
      }));
    }

    // ---- 콘텐츠 목록: 내 콘텐츠에서 콘텐츠를 골라 [선택] (매뉴얼 (8)) ----
    function showList(selected) {
      const tree = (items) => el("ul", { class: "tree" }, items);
      side.replaceChildren(el("div", { class: "treebox" },
        el("div", { class: "tnode root" }, el("span", {}, SMI("down", 14), SMI("list", 14), "내 콘텐츠"), el("b", {}, SMI("plus", 14))),
        el("div", { class: "tnode sub" }, SMI("folder", 14), "미분류"),
        el("div", { class: "tnode root red" }, el("span", {}, SMI("down", 14), SMI("folder", 14), "강의 녹화 분류 (스튜디오)")),
        el("div", { class: "tgroup" }, "콘텐츠 유형 별 모아보기"),
        tree(["저작도구 콘텐츠", "강의녹화 콘텐츠", "동영상", "소셜미디어/웹링크", "최근 등록한 콘텐츠", "최근 수정한 콘텐츠"].map((t) => el("li", {}, t)))));
      const toContent = (li) => {
        const t = li.textContent.replace(/\s+/g, " ");
        const dur = (t.match(/\d{2}:\d{2}:\d{2}/g) || []).slice(-1)[0] || "";
        const date = (t.match(/\d{4}-\d{2}-\d{2}/) || [""])[0];
        return { name: titleOf(li), title: titleOf(li), stamp: date, dur, videoLi: li, existing: true };
      };
      const rows = [...uploaded, ...courseVideos().map(toContent)];
      let checked = selected || null;
      const list = el("div", { class: "clist" });
      const paint = () => list.replaceChildren(...rows.map((c) => {
        const chk = el("input", { type: "checkbox", checked: c === checked, onchange: () => { checked = chk.checked ? c : null; paint(); } });
        return el("div", { class: "crow" + (c === checked ? " on" : "") },
          chk, el("div", { class: "cthumb" }),
          el("div", { class: "cinfo" }, el("b", {}, c.title), el("span", {}, SMI("calendar", 12), c.stamp || "-", c.dur ? [SMI("clock", 12), c.dur] : ""),
            c.prog ? el("span", { class: "cprog" + (c.progErr ? " err" : "") }, c.prog) : ""),          // 자동 생성 진행 (동의하고 완료한 새 항목만)
          el("button", { type: "button", class: "cbtn" }, "미리보기"),
          el("button", { type: "button", class: "cbtn pick", onclick: () => { if (opt.onPick) opt.onPick(c); close(); } }, [SMI("check", 14), "선택"]));
      }));
      paint();
      repaintList = paint;
      main.replaceChildren(
        el("div", { class: "lhead" }, el("b", {}, "내 콘텐츠"), el("div", { class: "lsearch" }, el("input", { type: "text", placeholder: "제목, 등록자, 태그 검색", "aria-label": "콘텐츠 검색" }), el("span", {}, SMI("search", 14)))),
        el("div", { class: "ltool" }, el("span", { class: "lbox" }), el("span", { class: "lbtn" }, SMI("refresh", 13)), el("span", { class: "lbtn w" }, "콘텐츠 유형", SMI("down", 12)), el("span", { class: "lbtn w" }, "정렬", SMI("down", 12)),
          el("span", { class: "lbtn" }, "이동"), el("span", { class: "lbtn" }, "삭제"), el("small", {}, `${rows.length}개 중 1-${rows.length}`)),
        list);
    }

    show("reg");
  }

  // ---- 자료·활동 추가 고르기 (매뉴얼 「등록 방법(공통)」 세 가지) ----------------------------------------------
  // 1) 왼쪽 학습활동/강의자료의 [추가] → 주차/토픽 선택  2) 오른쪽 아래 + → 학습활동/강의자료 → 주차/토픽 선택
  // 3) 오른쪽 아래 편집 → 주차 영역의 [+ 자료 및 활동 추가] → 학습활동/강의자료. 눈에 보이는 모양은 매뉴얼에 없어서 간단한 목록으로 둔다.
  function closePop() { document.querySelectorAll(".snowmate-pop").forEach((p) => p.remove()); }
  function pop(anchor, title, items, onBack) {
    closePop();
    const r = anchor.getBoundingClientRect();
    const box = el("div", { class: "snowmate-pop", style: `left:${Math.max(8, Math.min(r.right + 8, window.innerWidth - 268))}px;top:${Math.max(8, Math.min(r.top, window.innerHeight - 40 - items.length * 38))}px` },
      el("div", { class: "snowmate-pop-title" }, onBack ? el("button", { type: "button", "aria-label": "뒤로", onclick: onBack }, SMI("left", 16)) : "", title),
      items.map((it) => el("button", { type: "button", class: "snowmate-pop-item", onclick: it.onclick }, it.color ? el("i", { style: `background:${it.color}` }) : "", it.label)));
    document.body.append(box);
    return box;
  }
  function chooseWeek(anchor, back) {
    pop(anchor, "주차/토픽 선택", sections().map((x, i) => ({ label: x.name, onclick: () => { closePop(); openAddPage({ week: i }); } })), back);
  }
  function chooseType(anchor, group, weekIdx) {
    const types = group === "활동" ? ACTIVITY_TYPES : RESOURCE_TYPES;
    const back = () => chooseGroup(anchor, weekIdx);
    pop(anchor, group === "활동" ? "학습활동" : "강의자료", types.map(([label, color]) => ({ label, color, onclick: () => {
      if (label !== "콘텐츠메이커") return closePop();
      if (weekIdx != null) { closePop(); openAddPage({ week: weekIdx }); } else chooseWeek(anchor, () => chooseType(anchor, group, weekIdx));
    } })), back);
  }
  // 「+ 자료 및 활동 추가」: 기본 네 가지 말고도 더 많은 항목 중에서 고른다 (실제 화면, 교수님 피드백 11/18)
  function chooseAll(anchor, weekIdx) {
    pop(anchor, "자료 및 활동 추가", [...RESOURCE_TYPES, ...ACTIVITY_TYPES].map(([label, color]) => ({ label, color, onclick: () => {
      if (label !== "콘텐츠메이커") return closePop();
      closePop(); openAddPage({ week: weekIdx });
    } })));
  }
  function chooseGroup(anchor, weekIdx) {
    pop(anchor, "자료/활동 추가", [{ label: "학습활동", onclick: () => chooseType(anchor, "활동", weekIdx) }, { label: "강의자료", onclick: () => chooseType(anchor, "자료", weekIdx) }]);
  }

  // ---- 「새 콘텐츠메이커 추가하기」 / 설정 화면 (매뉴얼 「콘텐츠메이커」 (1)~(10)) --------------------------------------
  // 주차/토픽 선택, 기본(제목·설명), 콘텐츠([선택] → 팝업), 진도 관리, 아래 단추. 저장하면 고른 주차에 새 항목이 생기고, 설정이면 제목이 바뀐다.
  // SNOWBOARD에는 저장하지 않는 화면 위의 재현이다. 새 항목이 적용되는 영상은 그 주차의 기존 영상이다 (새 영상 id는 만들 수 없다).
  let addHost = null, addHidden = [];
  const mainArea = () => document.getElementById("page-content") || document.getElementById("region-main") || document.querySelector("[role=main]");

  function closeAddPage() {
    if (addHost) addHost.remove();
    addHost = null;
    addHidden.splice(0).forEach(([c, d]) => { c.style.display = d; });
  }

  // 자주 나오는 질문 칸 (SNOW:MATE가 더한 칸, 「콘텐츠」와 「진도 관리」 사이): 접혀 있다가 펼치면 고른 콘텐츠(분석이 끝난 영상)로 AI가 만든 질문·답을 보이고,
  // 교수자가 연필로 고치거나 더하거나 지운다. 페이지를 저장하면 목록 전체가 교수님이 확인한 FAQ로 저장되고(다시 만들어도 남는다), 학생에게는 구분 없이 보인다 (server/faq.py)
  function faqSection(getVideoId, getWhere) {          // getWhere: 고른 콘텐츠의 강좌·주차 (영상에 아직 자료가 없으면 서버가 같은 주차의 강의자료로 만든다)
    const sec = el("section", { class: "ap-card" });
    const list = el("div", { class: "faq-list" });
    let rows = null, dirty = false, loadedFor = null;
    const waiting = (t) => el("div", { class: "ld small" }, el("img", { class: "ld-mascot", src: `${assetBase()}img/mascot-prof.png`, alt: "", width: "48", height: "48" }), el("div", { class: "ld-text" }, t));
    let editing = -1;                                                 // 연필을 누른 항목 하나만 입력칸으로 바뀐다 (나머지는 읽기 좋은 목록)
    const iconBtn = (icon, label, onclick) => el("button", { class: "faq-ic", type: "button", title: label, "aria-label": label, onclick }, SMI(icon, 15));
    const paintRows = () => {
      tools.hidden = false;
      list.replaceChildren(...rows.map((r, i) => {
        const n = el("span", { class: "faq-n" }, String(i + 1));
        if (i !== editing) {                                          // 읽기: 번호 · 질문 · 연필 · 삭제, 아래에 답
          return el("div", { class: "faq-v" },
            el("div", { class: "faq-vq" }, n, el("span", { class: "faq-qt" }, r.q || "(질문 없음)"),
              iconBtn("pencil", "수정", () => { editing = i; paintRows(); }),
              iconBtn("x", "삭제", () => { rows.splice(i, 1); editing = -1; dirty = true; paintRows(); })),
            el("div", { class: "faq-va" }, r.a || ""));
        }
        const q = el("input", { type: "text", class: "faq-qin", value: r.q, maxlength: "200", placeholder: "질문", "aria-label": `질문 ${i + 1}` });
        const a = el("textarea", { class: "faq-ain", rows: "3", maxlength: "1500", placeholder: "답", "aria-label": `답 ${i + 1}` }); a.value = r.a;
        const done = () => { r.q = q.value.trim(); r.a = a.value.trim(); dirty = true; editing = -1; if (!r.q && !r.a) rows.splice(i, 1); paintRows(); };
        setTimeout(() => q.focus(), 0);
        return el("div", { class: "faq-v editing" },
          el("div", { class: "faq-vq" }, n, q),
          el("div", { class: "faq-ed-a" }, a),
          el("div", { class: "faq-ed-act" }, el("button", { class: "faq-done", type: "button", onclick: done }, "완료")));
      }), rows.length ? "" : el("p", { class: "faq-empty" }, "아직 질문이 없습니다"));
    };
    const load = async (regen) => {
      const id = await getVideoId();
      tools.hidden = true;                                           // 목록이 생긴 뒤에만 「질문 추가」「다시 만들기」
      if (!id) { rows = null; loadedFor = null; list.replaceChildren(el("p", { class: "faq-empty" }, "콘텐츠를 선택하면 만들어집니다")); return; }
      loadedFor = id;
      list.replaceChildren(waiting(regen ? "질문을 다시 만드는 중" : "질문을 만드는 중"));
      const w = getWhere ? getWhere() : null, qs = w && w.course ? `?course=${encodeURIComponent(w.course)}${Number.isInteger(w.week) ? `&week=${w.week}` : ""}` : "";
      const res = await api(`/lecture/${id}/faq${regen ? "/generate" : ""}${qs}`, regen ? "POST" : "GET", regen ? {} : undefined);
      if (loadedFor !== id) return;
      if (!res || !res.ok) { rows = null; list.replaceChildren(el("p", { class: "faq-empty err" }, res && (res.status === 401 || res.status === 503) ? "교수자 접근 코드가 필요합니다." : "불러오지 못했습니다.")); return; }
      rows = res.data.items.map((x) => ({ q: x.q, a: x.a })); dirty = false; editing = -1;
      paintRows();
    };
    const tools = el("div", { class: "faq-tools" },
      el("button", { class: "faq-ic", type: "button", title: "질문 추가", "aria-label": "질문 추가", onclick: () => { if (!rows) return; rows.push({ q: "", a: "" }); editing = rows.length - 1; dirty = true; paintRows(); } }, SMI("plus", 16)),
      el("button", { class: "faq-ic", type: "button", title: "다시 만들기", "aria-label": "다시 만들기", onclick: () => load(true) }, SMI("refresh", 15)));          // 단추는 아이콘만 (이름은 마우스를 올리면)
    tools.hidden = true;
    const name = [el("img", { class: "sm-mark", src: `${assetBase()}img/mascot-prof.png`, alt: "", width: "18", height: "18" }), "FAQ"];          // 다른 칸과 같은 모양, 우리 칸이라는 표시는 작은 마스코트 하나
    const head = el("div", { class: "ap-sec off tap", onclick: () => { const open = sec.classList.toggle("open"); head.replaceChildren(SMI(open ? "down" : "right", 16), ...name); if (open && !rows) load(false); } }, [SMI("right", 16), ...name]);
    sec.append(head, el("div", { class: "ap-body ap-fold" }, tools, list));          // 아이콘 단추는 목록 오른쪽 위
    return {
      node: sec,
      changed: () => { rows = null; dirty = false; if (sec.classList.contains("open")) load(false); },         // 콘텐츠를 바꿔 고르면 그 영상의 FAQ로
      save: async () => {                                             // 교수님이 펼쳐 보고 페이지를 저장했으면 고치지 않은 항목도 확인을 거친 것이다: 모두 저장한다
        if (!rows || !loadedFor) return true;
        const items = rows.map((r) => ({ q: r.q.trim(), a: r.a.trim() })).filter((r) => r.q && r.a);
        const res = await api(`/lecture/${loadedFor}/faq`, "POST", { items });
        return !!(res && res.ok);
      },
    };
  }

  function openAddPage({ week = 0, edit = null } = {}) {
    const area = mainArea();
    if (!area || (addHost && addHost.isConnected)) return;
    const secs = sections();
    let chosen = edit ? { title: titleOf(edit), videoLi: edit, existing: true } : null;
    addHidden = [...area.children].map((c) => [c, c.style.display]);
    addHidden.forEach(([c]) => { c.style.display = "none"; });
    addHost = el("div", { id: "snowmate-addpage" });
    const shadow = addHost.attachShadow({ mode: "open" });
    shadow.append(el("link", { rel: "stylesheet", href: chrome.runtime.getURL("instructor.css") }));

    const weekSel = el("select", { "aria-label": "주차/토픽 선택" }, secs.map((x) => el("option", {}, x.name)));
    weekSel.selectedIndex = Math.max(0, Math.min(week, secs.length - 1));
    const heading = el("h1", { class: "ap-title" });
    const paintHeading = () => { heading.replaceChildren(el("i", { class: "ap-dot" }), edit ? "콘텐츠메이커 수정하기" : `새 콘텐츠메이커 을/를 ${weekSel.value} 에 추가하기`); };
    weekSel.addEventListener("change", paintHeading); paintHeading();

    const titleIn = el("input", { type: "text", "aria-label": "제목", value: edit ? titleOf(edit) : "" });
    const contentIn = el("input", { type: "text", readonly: true, "aria-label": "콘텐츠 선택", value: chosen ? chosen.title : "" });
    const note = el("div", { class: "ap-note", hidden: true }, "");
    const tool = (t, w) => el("span", { class: "ap-tool", style: w ? `min-width:${w}px` : "" }, t);
    const section = (name, ...kids) => el("section", { class: "ap-card" }, el("div", { class: "ap-sec" }, SMI("down", 16), name), el("div", { class: "ap-body" }, kids));
    const row = (label, field, req) => el("div", { class: "ap-row" }, el("label", {}, label, req ? el("b", { class: "ap-req" }, "!") : ""), el("div", {}, field));
    const folded = (name, body) => {
      const sec = el("section", { class: "ap-card" });
      const head = el("div", { class: "ap-sec off" + (body ? " tap" : ""), onclick: body ? () => { const open = sec.classList.toggle("open"); head.replaceChildren(SMI(open ? "down" : "right", 16), name); } : null }, [SMI("right", 16), name]);
      sec.append(head); if (body) sec.append(el("div", { class: "ap-body ap-fold" }, body));
      return sec;
    };

    titleIn.addEventListener("input", () => { if (titleIn.value.trim()) note.hidden = true; });
    const pick = el("button", { class: "ap-pickbtn", type: "button", onclick: () => openModal({
      li: edit, getWeek: () => (secs[weekSel.selectedIndex] || {}).s,
      onPick: (c) => { chosen = c; contentIn.value = c.title; if (!titleIn.value.trim()) titleIn.value = c.title; note.hidden = true; faq.changed(); },          // 제목을 아직 안 썼으면 콘텐츠 제목으로 채운다
    }) }, "선택");
    const faq = faqSection(() => (chosen && chosen.videoLi ? videoIdOf(chosen.videoLi) : Promise.resolve(null)),
      () => { const m = chosen && chosen.videoLi ? courseMetaOf(chosen.videoLi) : null; return m ? { course: m.course.id, week: m.course.week } : null; });

    const save = async () => {
      if (!titleIn.value.trim()) { note.textContent = "제목을 입력해 주세요."; note.hidden = false; titleIn.focus(); return; }
      if (!chosen) { note.textContent = "콘텐츠를 선택해 주세요."; note.hidden = false; return; }
      const idx = weekSel.selectedIndex, target = secs[idx] && secs[idx].s;
      if (!(await faq.save())) { note.textContent = "FAQ를 저장하지 못했습니다."; note.hidden = false; return; }          // 고친 FAQ는 이때 서버에 저장한다 (항목 자체는 SNOWBOARD에 저장하지 않는 재현이지만 FAQ는 학생에게 실제로 보인다). 실패하면 페이지를 닫지 않아 고친 것을 잃지 않는다
      closeAddPage();
      if (edit && edit.dataset.smSaved) {                                          // 남겨 둔 추가 항목: 바꾼 제목도 남긴다
        const id = edit.dataset.smSaved, title = titleIn.value.trim(), nm = edit.querySelector(".instancename"), t = nm && [...nm.childNodes].find((n) => n.nodeType === 3 && n.nodeValue.trim());
        if (t) t.nodeValue = title;
        editSaved((s) => { const it = s.items.find((x) => x.id === id); if (it) it.title = title; });
        return;
      }
      if (edit) {
        const nm = edit.querySelector(".instancename");
        if (nm) { const t = [...nm.childNodes].find((n) => n.nodeType === 3 && n.nodeValue.trim()); if (t) { undo.push(() => { t.nodeValue = prev; }); const prev = t.nodeValue; t.nodeValue = titleIn.value.trim(); } }
        return;
      }
      const src = chosen.videoLi || courseVideos()[0], list = target && target.querySelector("ul.section");
      if (!src || !list) return;
      if (src.id && target.id && courseId()) {                                     // 주차에 추가한 항목은 남긴다: 학생 화면에서도 보이고 누르면 그 영상으로 간다
        const it = { id: `i${Date.now().toString(36)}`, sec: target.id, src: src.id, title: titleIn.value.trim(), video: (await videoIdOf(src)) || "" };
        await editSaved((s) => { s.items.push(it); });
        await renderSaved();
        const li = document.querySelector(`[data-sm-saved="${CSS.escape(it.id)}"]`);
        if (li) li.scrollIntoView({ block: "center" });
        return;
      }
      const li = cloneItem(src, titleIn.value.trim());
      videoIdOf(chosen.videoLi).then((id) => { li.dataset.smVideo = id || ""; });
      list.append(li); added.push(li);
      li.scrollIntoView({ block: "center" });
    };

    const page = el("div", { class: "ap" },
      el("div", { class: "ap-crumb" }, SMI("home", 14), " / ", ((document.querySelector("h1, .page-header-headings h1") || {}).textContent || "강의").trim()),
      heading,
      el("div", { class: "ap-expand" }, SMI("right", 12), "모두 펼치기"),
      edit ? "" : section("주차/토픽 선택", row("주차/토픽 선택", weekSel)),
      section("기본",
        row("제목", titleIn, true),
        row("설명", el("div", { class: "ap-editor" },
          el("div", { class: "ap-toolbar" }, tool(SMI("return", 14)), tool(["F", SMI("down", 12)], 40), tool(["T", SMI("down", 12)], 40), tool(["A", SMI("down", 12)], 40), tool("B"), tool("I"), tool(SMI("align", 14)), tool(SMI("table", 14)), tool(SMI("link", 14)), tool(SMI("image", 14)), tool(SMI("mic", 14)), tool(SMI("video", 14))),
          el("div", { class: "ap-area", contenteditable: "true", "aria-label": "설명" })))),
      section("콘텐츠", row("콘텐츠 선택", el("div", { class: "ap-pick" }, contentIn, pick), true), note),
      faq.node,
      section("진도 관리",
        row("진도 체크", el("select", {}, el("option", {}, "예"), el("option", {}, "아니오"))),
        row("온라인 출석체크", el("select", {}, el("option", {}, "예"), el("option", {}, "아니오"))),
        el("div", { class: "ap-hint" }, "출석(진도) 설정은 ", el("span", { class: "ap-link" }, "학습진도현황"), " 에서 변경 가능합니다.")),
      folded("성적"), folded("기타 설정"),
      folded("접근 제한", el("button", { class: "ap-btn", type: "button" }, "제한 추가...")),
      el("div", { class: "ap-actions" },
        el("button", { class: "ap-btn primary", type: "button", onclick: save }, "저장 후 강좌로 돌아가기"),
        el("button", { class: "ap-btn primary", type: "button", onclick: save }, "저장 후 확인"),
        el("button", { class: "ap-btn", type: "button", onclick: closeAddPage }, "취소")),
      el("div", { class: "ap-foot" }, "이 양식에는 ", el("b", { class: "ap-req" }, "!"), " 로 표시된 필수 항목이 있습니다."));
    shadow.append(page);
    area.prepend(addHost);
    addHost.scrollIntoView({ block: "start" });
  }

  // ---- 켜고 끄기 -----------------------------------------------------------------------------------
  // 메뉴·목록 바깥을 누르거나 Esc를 누르거나 화면을 스크롤하면 닫는다 (새로 여는 단추의 처리기보다 먼저 돌아서, 열려 있던 것이 먼저 닫힌다)
  const onDocClick = (e) => { if (!(e.target.closest && e.target.closest(".snowmate-menu, .snowmate-pop"))) closeMenus(); };
  const onDocKey = (e) => { if (e.key === "Escape") closeMenus(); };

  function mount() {
    if (mounted) return;
    mounted = true;
    ensureAll();
    restoreUploads(); renderSaved();
    document.addEventListener("click", onDocClick, true);
    document.addEventListener("keydown", onDocKey, true);
    window.addEventListener("scroll", closeMenus, { passive: true });
    observer = new MutationObserver(() => { clearTimeout(timer); timer = setTimeout(ensureAll, 250); });      // 페이지가 다시 그려져도 얹은 것이 유지되게
    observer.observe(document.body, { childList: true, subtree: true });
  }
  function unmount() {
    if (!mounted) return;
    mounted = false;
    if (observer) observer.disconnect(); observer = null; clearTimeout(timer);
    document.removeEventListener("click", onDocClick, true); document.removeEventListener("keydown", onDocKey, true); window.removeEventListener("scroll", closeMenus);
    closeMenus(); closeAddPage(); uploaded.splice(0); undo.splice(0).reverse().forEach((fn) => fn());
    if (closeModal) closeModal();
    const m = document.getElementById("snowmate-ins-modal"); if (m) { m.remove(); document.documentElement.style.overflow = ""; }
    added.splice(0).forEach((e) => e.remove());
    hiddenOriginals.splice(0).forEach(([li, d]) => { li.style.display = d; });
    document.querySelectorAll(".snowmate-gear, #snowmate-ins-style").forEach((e) => e.remove());
    document.body.classList.remove("snowmate-edit", "snowmate-ins");
  }
  // 개발 모드(서버가 SNOWMATE_DEV=1)일 때만: 확장 파일이 바뀌면 스스로 다시 불러온다. 영상 페이지의 content.js와 같은 방식이다.
  let devVersion = null, devDelay = 2000;
  const devPoll = () => {                                  // 서버가 꺼져 있으면 점점 드물게 묻는다 (2초 → 최대 30초)
    if (!alive()) return;
    try {
      chrome.runtime.sendMessage({ type: "dev-version" }, (res) => {
        if (chrome.runtime.lastError || !res) { devDelay = Math.min(devDelay * 2, 30000); setTimeout(devPoll, devDelay); return; }
        if (!res.dev) return;
        devDelay = 2000;
        if (devVersion === null) devVersion = res.v;
        else if (res.v !== devVersion) { chrome.runtime.sendMessage({ type: "dev-reload" }); setTimeout(() => location.reload(), 1000); return; }
        setTimeout(devPoll, devDelay);
      });
    } catch (e) { /* 확장이 다시 불러와졌다면 끝낸다 */ }
  };
  setTimeout(devPoll, devDelay);

  const apply = ({ role }) => { if (role === "instructor") mount(); else { unmount(); renderSaved(); } };          // 남겨 둔 추가 항목은 학생 화면에도 보인다
  SnowmateRole.get().then(apply);
  SnowmateRole.onChange(apply);
  drawSupplements();                                                       // 보충 자료 항목은 역할과 상관없이 (교수자·학생 모두 보인다)
})();
