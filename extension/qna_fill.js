// SNOWBOARD Q&A 글쓰기 화면(mod/ubboard/write.php): 질문창의 [Q&A에 질문 남기기]로 맡겨 둔 질문을 제목·내용에 채워 준다.
// 질문창에 편하게 쓴 말투 그대로는 게시판 글로 어색해서, 서버가 인사 + 질문(정중한 문장으로 다듬음) + 감사 인사 틀로 만들어 준다 (server/qna.py).
// 서버에 닿지 않으면 원문을 같은 틀에 넣어 채운다. 등록(저장)은 학생이 직접 누른다.
// 학생이 저장했을 때에만 질문이 교수자 화면의 "Q&A에 남긴 질문" 수에 잡힌다 (서버가 개인정보를 가려서 저장).
(() => {
  const alive = () => { try { return !!chrome.runtime.id; } catch (e) { return false; } };
  const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  const esc = (t) => t.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));

  // 서버에서 틀을 받는다. 못 받으면 같은 모양을 여기서 만든다.
  function draft(p) {
    const local = () => ({
      subject: "강의 내용 관련 질문",
      paragraphs: ["안녕하세요, 교수님.", "강의를 듣다가 궁금한 점이 있어 질문드립니다.", p.question.replace(/\s+/g, " ").trim(), "감사합니다."],
    });
    return new Promise((resolve) => {
      if (!alive()) return resolve(local());
      try {
        chrome.runtime.sendMessage({ type: "qna-draft", videoId: p.videoId, t: p.t, question: p.question }, (res) => {
          const d = !chrome.runtime.lastError && res && res.ok && res.data;
          resolve(d && d.subject && Array.isArray(d.paragraphs) ? d : local());
        });
      } catch (e) { resolve(local()); }
    });
  }

  async function run() {
    if (!alive()) return;
    const { snowmatePendingQna: p } = await chrome.storage.local.get("snowmatePendingQna");
    if (!p || Date.now() - p.at > 10 * 60 * 1000) return;                 // 10분 안에 맡긴 것만
    const drafting = draft(p);                                            // 편집기가 뜨기를 기다리는 동안 틀을 받아 둔다
    let subject = null, ce = null, ta = null;
    for (let i = 0; i < 100 && !(subject && ce && ta); i++) {              // 편집기(Atto)가 뜰 때까지 기다린다
      subject = document.querySelector("input[name=subject]");
      ce = document.getElementById("id_contenteditable");
      ta = document.querySelector('textarea[name="content[text]"]');
      if (!(subject && ce && ta)) await wait(100);
    }
    if (!(subject && ce && ta)) return;                                   // 편집기가 안 떴다: 맡긴 것은 그대로 둔다 (새로 고치면 다시 채운다)
    const { snowmatePendingQna: still } = await chrome.storage.local.get("snowmatePendingQna");
    if (!still || still.at !== p.at) return;                              // 그 사이 다른 탭이 채웠다
    await chrome.storage.local.remove("snowmatePendingQna");
    const d = await drafting;
    subject.value = String(d.subject).slice(0, 100);
    subject.dispatchEvent(new Event("input", { bubbles: true }));
    ce.innerHTML = d.paragraphs.map((l) => `<p>${esc(String(l))}</p>`).join("");
    ta.value = ce.innerHTML;
    ["input", "keyup", "change"].forEach((t) => ce.dispatchEvent(new Event(t, { bubbles: true })));
    const form = subject.closest("form");
    let sent = false;
    if (form) form.addEventListener("submit", (e) => {                    // 학생이 저장했을 때만 서버에 알린다 (취소 단추도 이 양식을 보내므로 뺀다)
      const by = e.submitter;
      if (sent || (by && /cancel/i.test(`${by.name || ""} ${by.id || ""}`))) return;
      sent = true;
      if (alive()) chrome.runtime.sendMessage({ type: "forward", payload: { video_id: p.videoId, t: p.t, text: /^course-/.test(String(p.videoId)) ? p.question : `강의 ${fmt(p.t)} 부근에서 질문드립니다.\n${p.question}` } });      // 강좌 홈에서 남긴 질문에는 영상 시점이 없다
    });
  }
  run().catch(() => {});
})();
