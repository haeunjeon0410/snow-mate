// SNOWBOARD Q&A 글쓰기 화면(mod/ubboard/write.php): 질문창의 [Q&A에 질문 남기기]로 맡겨 둔 질문을 제목·내용에 채워 준다.
// 등록(저장)은 학생이 직접 누른다. 학생이 저장하면 그때서야 질문이 교수자 화면의 "교수님께 전달" 수에 잡힌다 (서버가 개인정보를 가려서 저장).
(() => {
  const alive = () => { try { return !!chrome.runtime.id; } catch (e) { return false; } };
  const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  const esc = (t) => t.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));

  async function run() {
    if (!alive()) return;
    const { snowmatePendingQna: p } = await chrome.storage.local.get("snowmatePendingQna");
    if (!p || Date.now() - p.at > 10 * 60 * 1000) return;                 // 10분 안에 맡긴 것만
    await chrome.storage.local.remove("snowmatePendingQna");
    let subject = null, ce = null, ta = null;
    for (let i = 0; i < 40 && !(subject && ce && ta); i++) {              // 편집기(Atto)가 뜰 때까지 기다린다
      subject = document.querySelector("input[name=subject]");
      ce = document.getElementById("id_contenteditable");
      ta = document.querySelector('textarea[name="content[text]"]');
      if (!(subject && ce && ta)) await wait(250);
    }
    if (!(subject && ce && ta)) return;
    const head = `강의 ${fmt(p.t)} 부근에서 질문드립니다.`;
    subject.value = p.question.replace(/\s+/g, " ").slice(0, 40);
    subject.dispatchEvent(new Event("input", { bubbles: true }));
    ce.innerHTML = [head, ...p.question.split("\n")].map((l) => `<p>${esc(l)}</p>`).join("");
    ta.value = ce.innerHTML;
    ["input", "keyup", "change"].forEach((t) => ce.dispatchEvent(new Event(t, { bubbles: true })));
    const form = subject.closest("form");
    if (form) form.addEventListener("submit", () => {                     // 학생이 저장했을 때만 서버에 알린다
      if (alive()) chrome.runtime.sendMessage({ type: "forward", payload: { video_id: p.videoId, t: p.t, text: `${head}\n${p.question}` } });
    }, { once: true });
  }
  run().catch(() => {});
})();
