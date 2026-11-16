// 교수자 화면 재현 (강의 페이지 course/view.php). 교수자 역할(F9)일 때만 실제 강의 페이지 위에 교수자에게만 있는 요소를 얹는다.
// 근거는 공식 교수자 매뉴얼(facts F48, F49)과 학생 화면의 실제 구조다. 실제 교수자 화면을 본 것은 아니라서 화면에 "매뉴얼 기준 재현"을 표시한다.
// 만드는 것: 「학생 화면 보기」 버튼, 학습활동·강의자료의 [추가] 목록, 우측 하단 편집·추가·공유 버튼, 편집 모드의 톱니바퀴 메뉴,
//          그리고 영상 항목의 「설정」에서 여는 「콘텐츠 선택」 팝업(MP4 동영상 업로드 → 기본 정보 양식 → 자막·스크립트 자동 생성 제안).
// 원칙: 겉모습은 매뉴얼과 같게 보이되, 동작하는 것은 시연 경로(편집 → ⚙ → 설정 → 팝업, 학생 화면 보기)뿐이다. 나머지는 눌러도 아무 일이 없다.
// 이 화면은 SNOWBOARD에 아무것도 저장하지 않는다. 서버에는 교수자가 확인한 뒤에만 강의 준비를 요청한다 (spec 4).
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
#snowmate-ins-ribbon{position:fixed;left:50%;top:12px;transform:translateX(-50%);z-index:2147483000;padding:5px 14px;border-radius:999px;background:rgba(28,34,48,.86);color:#fff;font:600 12px/1.4 Pretendard,"Malgun Gothic",sans-serif;pointer-events:none;letter-spacing:-.01em}
.snowmate-fabs{position:fixed;right:22px;bottom:22px;z-index:2147483000;display:flex;flex-direction:column;gap:10px}
.snowmate-fab{width:46px;height:46px;border-radius:50%;border:0;color:#fff;font:600 20px/1 sans-serif;cursor:pointer;box-shadow:0 3px 10px rgba(0,0,0,.25)}
.snowmate-fab.on{outline:3px solid rgba(11,99,217,.4)}
.snowmate-gear{display:none;margin-left:8px;border:1px solid rgba(20,35,60,.2);background:#fff;border-radius:6px;width:28px;height:26px;cursor:pointer;vertical-align:middle;font-size:14px;line-height:1;color:#1c2230}
body.snowmate-edit .snowmate-gear{display:inline-block}
.snowmate-menu{position:absolute;z-index:2147483001;min-width:130px;background:#fff;border:1px solid rgba(20,35,60,.18);border-radius:8px;box-shadow:0 8px 24px rgba(0,0,0,.18);padding:4px;font:14px/1.4 Pretendard,"Malgun Gothic",sans-serif}
.snowmate-menu button{display:block;width:100%;text-align:left;padding:7px 12px;border:0;background:none;cursor:pointer;border-radius:6px;font:inherit;color:#1c2230}
.snowmate-menu button:hover{background:#eef1f5}
.snowmate-toast{position:fixed;left:50%;bottom:34px;transform:translateX(-50%);z-index:2147483002;max-width:min(520px,90vw);padding:10px 18px;border-radius:12px;background:rgba(28,34,48,.94);color:#fff;font:500 14px/1.5 Pretendard,"Malgun Gothic",sans-serif;box-shadow:0 8px 24px rgba(0,0,0,.28)}
.snowmate-studentbtn{display:block;width:calc(100% - 24px);margin:10px 12px 12px;padding:7px 10px;border:1px solid #0b63d9;border-radius:6px;background:#fff;color:#0b63d9;font:600 13px/1.3 Pretendard,"Malgun Gothic",sans-serif;cursor:pointer}
.snowmate-studentbtn:hover{background:#0b63d9;color:#fff}
.snowmate-addrow{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 4px;font-size:14px;list-style:none}
.snowmate-addrow span{display:flex;align-items:center;gap:8px}
.snowmate-addrow i{display:inline-block;width:14px;height:14px;border-radius:50%}
.snowmate-addchip{border:0;border-radius:999px;background:#2db37a;color:#fff;font:600 12px/1.2 Pretendard,"Malgun Gothic",sans-serif;padding:3px 10px;cursor:default}
`;

  const ACTIVITY_TYPES = [["과제", "#e8685c"], ["퀴즈", "#8e5ac8"], ["화상강의", "#2f7fd8"], ["토론", "#f0a030"], ["게시판", "#f08a3c"], ["설문조사", "#6b7685"], ["위키", "#7a5cc8"], ["채팅", "#17a2b8"], ["투표", "#3b8fdc"]];
  const RESOURCE_TYPES = [["파일", "#e8685c"], ["콘텐츠메이커", "#2f7fd8"], ["URL링크", "#2db37a"], ["웹문서", "#f0a030"], ["폴더", "#f0c040"], ["개요", "#6b7685"]];
  const GEAR_ITEMS = ["설정", "삭제", "들여쓰기", "감추기", "복제"];

  let mounted = false, observer = null, timer = 0;
  const added = [];                                    // 우리가 만든 요소: 학생 화면으로 돌아가면 모두 걷어낸다
  const hiddenOriginals = [];                          // 숨겨 둔 원래 목록 항목

  function toast(text, ms = 3200) {
    document.querySelectorAll(".snowmate-toast").forEach((t) => t.remove());
    const t = el("div", { class: "snowmate-toast", role: "status" }, text);
    document.body.append(t);
    setTimeout(() => t.remove(), ms);
  }

  // ---- 화면에 얹는 것들 -------------------------------------------------------------------------
  function ensureStyle() {
    if (document.getElementById("snowmate-ins-style")) return;
    const s = el("style", { id: "snowmate-ins-style" });
    s.textContent = PAGE_CSS;
    (document.head || document.documentElement).append(s);
  }

  function ensureRibbon() {
    if (document.getElementById("snowmate-ins-ribbon")) return;
    const r = el("div", { id: "snowmate-ins-ribbon" }, "교수자 화면 · 매뉴얼 기준 재현");
    document.body.append(r); added.push(r);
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
          el("button", { class: "snowmate-addchip", type: "button" }, "추가"));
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

  function closeMenus() { document.querySelectorAll(".snowmate-menu").forEach((m) => m.remove()); }

  // 편집 모드의 톱니바퀴: 모든 항목에 달고 메뉴는 매뉴얼의 다섯 개를 보인다. 시연 경로인 영상(콘텐츠메이커)의 「설정」만 동작한다.
  function ensureGears() {
    document.querySelectorAll("li[id^=module-].activity").forEach((li) => {
      if (li.querySelector(".snowmate-gear")) return;
      const holder = li.querySelector(".activityinstance");
      if (!holder) return;
      const isVideo = li.classList.contains("modtype_xncommons");
      const gear = el("button", { class: "snowmate-gear", type: "button", title: "편집", "aria-label": "편집", onclick: (e) => {
        e.preventDefault(); e.stopPropagation(); closeMenus();
        const r = gear.getBoundingClientRect();
        const menu = el("div", { class: "snowmate-menu", style: `left:${r.left + window.scrollX - 90}px;top:${r.bottom + window.scrollY + 4}px` },
          GEAR_ITEMS.map((name) => el("button", { type: "button", onclick: () => { closeMenus(); if (name === "설정" && isVideo) openModal(li); } }, name)));
        document.body.append(menu);
      } }, "⚙");
      holder.append(gear); added.push(gear);
    });
  }

  function ensureFabs() {
    if (document.querySelector(".snowmate-fabs")) return;
    const edit = el("button", { class: "snowmate-fab", type: "button", title: "편집 모드", "aria-label": "편집 모드", style: "background:#1e8e5a", onclick: () => {
      const on = document.body.classList.toggle("snowmate-edit");
      edit.classList.toggle("on", on);
      toast(on ? "편집 모드예요. 영상 항목 옆의 ⚙에서 설정을 열 수 있어요." : "편집 모드를 껐어요.");
    } }, "✎");
    const plus = el("button", { class: "snowmate-fab", type: "button", title: "자료·활동 추가", "aria-label": "자료·활동 추가", style: "background:#e5484d" }, "+");
    const share = el("button", { class: "snowmate-fab", type: "button", title: "공유", "aria-label": "공유", style: "background:#17a2b8" }, "⤴");
    const box = el("div", { class: "snowmate-fabs" }, edit, plus, share);
    document.body.append(box); added.push(box);
  }

  function ensureAll() {
    if (!mounted || !alive()) return;
    ensureStyle(); ensureRibbon(); ensureStudentButton(); rebuildActivityLists(); ensureAdvancedPanel(); ensureGears(); ensureFabs();
  }

  // ---- 「콘텐츠 선택」 팝업 --------------------------------------------------------------------------
  const videoIdCache = new Map();
  async function videoIdOf(li) {
    const a = li.querySelector("a.aalink");
    const cmid = a && new URL(a.getAttribute("href"), location.href).searchParams.get("id");
    if (!cmid || !/^\d+$/.test(cmid)) return null;
    if (videoIdCache.has(cmid)) return videoIdCache.get(cmid);
    try {
      const html = await (await fetch(`/mod/xncommons/viewer.php?id=${encodeURIComponent(cmid)}`, { credentials: "include" })).text();
      const id = (html.match(/cmaker\.sookmyung\.ac\.kr\/em\/([A-Za-z0-9_-]{1,64})/) || [])[1] || null;
      videoIdCache.set(cmid, id);
      return id;
    } catch (e) { return null; }
  }
  const titleOf = (li) => {
    const n = li.querySelector(".instancename");
    return n ? [...n.childNodes].filter((x) => x.nodeType === 3).map((x) => x.nodeValue).join("").trim() : "";
  };
  const fmtSize = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)}MB` : `${Math.max(1, Math.round(n / 1024))}KB`);

  function openModal(li) {
    const old = document.getElementById("snowmate-ins-modal"); if (old) old.remove();
    const host = el("div", { id: "snowmate-ins-modal" });
    const shadow = host.attachShadow({ mode: "open" });
    shadow.append(el("link", { rel: "stylesheet", href: chrome.runtime.getURL("instructor.css") }));
    let file = null, videoId = null, poll = 0, busy = false;
    const lectureTitle = titleOf(li);
    const idReady = videoIdOf(li).then((id) => { videoId = id; return id; });

    const close = () => { clearInterval(poll); host.remove(); document.removeEventListener("keydown", onKey, true); };
    const onKey = (e) => { if (e.key === "Escape") close(); };
    document.addEventListener("keydown", onKey, true);

    const root = el("div", { class: "overlay", onclick: (e) => { if (e.target === root) close(); } });
    const dlg = el("div", { class: "dlg", role: "dialog", "aria-modal": "true", "aria-label": "콘텐츠 선택" });
    const head = el("div", { class: "dlg-head" }, el("b", {}, "콘텐츠 선택"), el("button", { class: "x", type: "button", "aria-label": "닫기", onclick: close }, "×"));
    // 매뉴얼의 팝업 구조는 그대로 보이되, 시연 경로(콘텐츠 등록 → MP4 동영상) 밖의 것은 흐리게 비활성으로 둔다.
    const tabs = el("div", { class: "tabs" },
      el("button", { type: "button", class: "tab on" }, "콘텐츠 등록"),
      el("button", { type: "button", class: "tab", disabled: true, "aria-disabled": "true" }, "콘텐츠 목록"),
      el("button", { type: "button", class: "tab", disabled: true, "aria-disabled": "true" }, "콘텐츠 제작"));
    const kinds = ["전체보기", "ReadyStream", "EverLec", "LectureDeck", "Zoom 녹화 영상", "MP4 동영상", "기타 동영상", "웹링크", "소셜미디어"];
    const side = el("ul", { class: "side" }, kinds.map((k) => el("li", { class: k === "MP4 동영상" ? "on" : "off", "aria-disabled": k === "MP4 동영상" ? null : "true" }, k)));
    const main = el("div", { class: "main" });
    dlg.append(head, tabs, el("div", { class: "body" }, side, main));
    root.append(dlg);
    shadow.append(root);
    document.body.append(host);

    // 1단계: 파일 고르기
    const picker = el("input", { type: "file", accept: "video/mp4,video/*", hidden: true, onchange: () => { if (picker.files && picker.files[0]) { file = picker.files[0]; showForm(); } } });
    function showPick() {
      main.replaceChildren(
        el("div", { class: "pick" },
          el("div", { class: "pick-ico" }, "MP4"),
          el("button", { class: "btn primary big", type: "button", onclick: () => picker.click() }, "저작도구 콘텐츠 업로드"),
          el("p", {}, "MP4 형식의 영상 파일을 올립니다. 올린 영상은 콘텐츠 목록에 등록돼요."),
          el("p", { class: "note" }, "이 화면은 매뉴얼 기준으로 재현한 것이라, 고른 파일은 SNOWBOARD로 올라가지 않아요.")),
        picker);
    }

    // 2단계: 기본 정보 양식 (자막·스크립트 칸이 있다, F49) + SNOW:MATE 제안
    function showForm(resume) {
      const name = file ? file.name : (resume && resume.filename) || "강의 영상.mp4";
      const base = name.replace(/\.[^.]+$/, "");
      const chip = (id, text) => el("span", { class: "file-chip", id }, text);
      const subChip = chip("subChip", "선택된 파일 없음"), txtChip = chip("txtChip", "선택된 파일 없음");
      const card = el("div", { class: "sm-card" });
      const card$ = { paint: null };

      const form = el("div", { class: "form" },
        el("div", { class: "info" },
          el("div", { class: "thumb" }),
          el("dl", {}, el("dt", {}, "유형"), el("dd", {}, "MP4 동영상"), el("dt", {}, "파일"), el("dd", {}, name),
            el("dt", {}, "용량"), el("dd", {}, file ? fmtSize(file.size) : "-")),
          el("div", { class: "okbar" }, "콘텐츠 등록이 완료되었습니다. (재현)")),
        card,                                                         // 제안은 양식 맨 위에 두어서 스크롤 없이 바로 보이게 한다
        el("div", { class: "cols" },
          el("div", { class: "col" },
            el("label", {}, "폴더", el("select", {}, el("option", {}, "미분류"))),
            el("label", {}, "제목", el("input", { type: "text", value: lectureTitle || base })),
            el("label", {}, "설명", el("textarea", { rows: "2" })),
            el("label", {}, "태그", el("input", { type: "text", placeholder: "쉼표로 구분" })),
            el("div", { class: "radio" }, "공개 설정", el("label", {}, el("input", { type: "radio", name: "pub", checked: true }), "공개"), el("label", {}, el("input", { type: "radio", name: "pub" }), "비공개"))),
          el("div", { class: "col" },
            el("div", { class: "frow" }, el("b", {}, "자막"), el("span", { class: "hint" }, ".vtt .smi .srt"), subChip),
            el("div", { class: "frow" }, el("b", {}, "스크립트"), el("span", { class: "hint" }, ".txt"), txtChip),
            el("div", { class: "radio" }, "기본 인트로", el("label", {}, el("input", { type: "radio", name: "intro", checked: true }), "사용"), el("label", {}, el("input", { type: "radio", name: "intro" }), "사용 안 함")))),
        el("div", { class: "foot" },
          el("button", { class: "btn primary", type: "button", onclick: () => { close(); toast("재현 화면이라 SNOWBOARD에는 저장되지 않았어요. 학생 화면(F9)에서 같은 영상을 열어 보세요."); } }, "완료"),
          el("button", { class: "btn", type: "button", onclick: close }, "취소")));
      main.replaceChildren(form);

      // 제안 카드: offer → running → ready / error
      const consent = el("input", { type: "checkbox", id: "consent" });
      const startBtn = el("button", { class: "btn primary", type: "button", disabled: true }, "자동 생성 시작");
      const retryBtn = el("button", { class: "btn primary", type: "button" }, "다시 시도");
      consent.addEventListener("change", () => { startBtn.disabled = !consent.checked || busy; });
      const head2 = (t) => el("div", { class: "sm-head" }, el("img", { src: `${assetBase()}img/mascot-prof.png`, alt: "", width: "28", height: "28" }), el("b", {}, "SNOW:MATE"), el("span", {}, t));
      const bar = (s) => el("div", { class: "prog" }, el("div", { class: "prog-bar", style: `width:${Math.round(s.progress * 100)}%` }));

      card$.paint = (s, msg) => {
        if (msg) { card.replaceChildren(head2("자막·스크립트 자동 생성"), el("p", { class: "err" }, msg), el("div", { class: "row" }, startBtn)); return; }
        if (s && s.state === "running") {
          card.replaceChildren(head2("자막·스크립트 자동 생성"), el("p", {}, `${s.stage_label} ${Math.round(s.progress * 100)}%`), bar(s),
            el("p", { class: "note" }, s.stage === "upload" ? "올리는 동안에는 이 창과 페이지를 닫지 마세요." : "창을 닫아도 계속 진행돼요. 긴 영상은 몇 분 걸릴 수 있어요."));
          return;
        }
        if (s && s.state === "error") {
          card.replaceChildren(head2("자막·스크립트 자동 생성"), el("p", { class: "err" }, s.error || "처리하지 못했어요."), el("div", { class: "row" }, retryBtn));
          return;
        }
        if (s && s.state === "ready") {
          subChip.textContent = `${base}.srt`; txtChip.textContent = `${base}.txt`;
          subChip.classList.add("filled"); txtChip.classList.add("filled");
          const mins = s.stats && s.stats.audio_sec ? Math.round(s.stats.audio_sec / 60) : 0;
          const skipped = !!(s.stats && s.stats.skipped);
          card.replaceChildren(head2("준비됐어요"),
            el("p", {}, skipped ? `같은 영상이 이미 준비돼 있어서 다시 받아쓰지 않았어요(교수님 설명 ${s.speech}개 구간). 자막과 스크립트 칸을 채웠어요.`
              : `교수님 설명 ${s.speech}개 구간${mins ? `(영상 ${mins}분)` : ""}을 받아썼어요. 자막과 스크립트 칸을 채웠어요.`),
            el("p", { class: "note" }, "이제 학생 화면(F9)의 같은 영상에서 교수님 설명을 근거로 질문할 수 있어요."));
          return;
        }
        card.replaceChildren(head2("자막·스크립트를 자동으로 만들까요?"),
          el("p", {}, "이 영상의 음성을 받아써서 자막(.srt)과 스크립트(.txt)를 만들고, 학생이 질문할 때 교수님 설명을 근거로 답하도록 준비합니다."),
          el("p", { class: "note" }, "시작하면 음성은 학교가 대회에 제공한 SNOWCHAT AI로 처리돼요. 받아쓴 내용은 확인하고 고칠 수 있어요."),
          el("label", { class: "chk" }, consent, "위 내용을 확인했고, 이 영상을 학생 질문 답변에 쓰는 데 동의합니다."),
          el("div", { class: "row" }, startBtn, el("button", { class: "btn", type: "button", onclick: () => toast("나중에 다시 올려서 만들 수 있어요.") }, "나중에")));
      };

      const track = async () => {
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

      startBtn.addEventListener("click", async () => {
        if (busy || !consent.checked) return;
        busy = true; startBtn.disabled = true;
        const id = await idReady;
        if (!id) { busy = false; return card$.paint(null, "이 영상의 정보를 읽지 못했어요. 강의 페이지를 새로 고친 뒤 다시 시도해 주세요."); }
        if (!file) { busy = false; return card$.paint(null, "올릴 파일을 찾지 못했어요. 파일을 다시 골라 주세요."); }
        const res = await api(`/lecture/${id}/prepare`, "POST", { filename: name, size: file.size, consent: true });
        busy = false;
        if (!res) return card$.paint(null, "서버에 연결하지 못했어요. 서버가 켜져 있는지 확인해 주세요.");
        if (res.status === 401 || res.status === 503) return card$.paint(null, "교수자 접근 코드가 필요해요. 툴바의 SNOW:MATE 아이콘에서 입력해 주세요.");
        if (res.status === 409) return card$.paint(null, "이미 준비 중인 영상이에요. 끝날 때까지 기다려 주세요.");
        if (!res.ok) return card$.paint(null, "시작하지 못했어요. 파일 크기를 확인하고 다시 시도해 주세요.");
        card$.paint(res.data);
        clearInterval(poll); poll = setInterval(track, 800);
        sendFile(id).catch(() => fail("파일을 올리지 못했어요. 서버 연결을 확인하고 다시 시도해 주세요."));
      });
      retryBtn.addEventListener("click", async () => {
        const id = await idReady;
        if (id) await api(`/lecture/${id}/reset`, "POST", {});
        consent.checked = false; startBtn.disabled = true;
        card$.paint(null);
      });

      card$.paint(null);
      idReady.then((id) => id && api(`/lecture/${id}/status`, "GET").then((res) => {          // 이미 진행 중이거나 준비된 영상이면 그 상태를 이어서 보여 준다
        if (res && res.ok && res.data.state !== "idle") { card$.paint(res.data); if (res.data.state === "running") poll = setInterval(track, 800); }
      }));
    }

    // 이미 진행 중이면 바로 양식으로 (다시 열었을 때 이어 보기)
    showPick();
    idReady.then((id) => id && api(`/lecture/${id}/status`, "GET").then((res) => {
      if (res && res.ok && res.data.state === "running" && !file) showForm({ filename: res.data.filename });
    }));
  }

  // ---- 켜고 끄기 -----------------------------------------------------------------------------------
  function mount() {
    if (mounted) return;
    mounted = true;
    ensureAll();
    observer = new MutationObserver(() => { clearTimeout(timer); timer = setTimeout(ensureAll, 250); });      // 페이지가 다시 그려져도 얹은 것이 유지되게
    observer.observe(document.body, { childList: true, subtree: true });
  }
  function unmount() {
    if (!mounted) return;
    mounted = false;
    if (observer) observer.disconnect(); observer = null; clearTimeout(timer);
    closeMenus();
    const m = document.getElementById("snowmate-ins-modal"); if (m) m.remove();
    added.splice(0).forEach((e) => e.remove());
    hiddenOriginals.splice(0).forEach(([li, d]) => { li.style.display = d; });
    document.querySelectorAll(".snowmate-gear, .snowmate-toast, #snowmate-ins-style").forEach((e) => e.remove());
    document.body.classList.remove("snowmate-edit");
  }
  // 개발 모드(서버가 SNOWMATE_DEV=1)일 때만: 확장 파일이 바뀌면 스스로 다시 불러온다. 영상 페이지의 content.js와 같은 방식이다.
  let devVersion = null;
  const devTimer = setInterval(() => {
    if (!alive()) { clearInterval(devTimer); return; }
    try {
      chrome.runtime.sendMessage({ type: "dev-version" }, (res) => {
        if (chrome.runtime.lastError || !res) return;
        if (!res.dev) { clearInterval(devTimer); return; }
        if (devVersion === null) { devVersion = res.v; return; }
        if (res.v !== devVersion) {
          clearInterval(devTimer);
          chrome.runtime.sendMessage({ type: "dev-reload" });
          setTimeout(() => location.reload(), 1000);
        }
      });
    } catch (e) { clearInterval(devTimer); }
  }, 2000);

  const apply = ({ role }) => { if (role === "instructor") mount(); else unmount(); };
  SnowmateRole.get().then(apply);
  SnowmateRole.onChange(apply);
})();
