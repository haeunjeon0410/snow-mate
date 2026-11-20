// 교수자 화면의 영상 목록: 강좌 페이지에 있는 영상을 모두 보이고, 서버가 아는 것(질문 수, 자료 준비 여부)을 합친다.
// 서버 목록만 쓰면 학생이 열어 자료가 올라간 영상만 나와서, 처음 보는 과목은 목록이 비었다.
(() => {
  /** pageItems: 강좌 페이지 순서의 [{video_id, title}], serverItems: 서버의 [{video_id, title, questions, ...}]. 반환: 강좌 페이지 순서 + 서버에만 있는 것. ready:false는 서버에 내용이 없는 영상. */
  function merge(pageItems, serverItems, opts = {}) {
    const byId = new Map((serverItems || []).map((v) => [v.video_id, v]));
    const seen = new Set(), out = [];
    for (const p of pageItems || []) {
      if (!p || !p.video_id || seen.has(p.video_id)) continue;
      seen.add(p.video_id);
      const s = byId.get(p.video_id);
      out.push(s ? { ...s, title: p.title || s.title, ready: true } : { video_id: p.video_id, title: p.title, questions: 0, ready: false });
    }
    // 이름은 강좌 화면의 것을 쓴다: 서버에는 올라온 자료의 제목(「제1장 강의자료」)으로 저장된 영상이 있어 드롭다운에 PDF 이름처럼 보였다.
    // 강좌 화면 안에서는 화면에 있는 영상만 보인다: 서버에는 예전에 올린 자료나 다른 화면의 항목(「제1장 강의자료」 같은 슬라이드뿐인 것)이 남아 있어 드롭다운에 과제·교재 파일처럼 섞여 보였다. 화면을 못 읽었을 때만 서버 목록을 쓴다.
    if (opts.pageOnly && out.length) return out;
    for (const s of serverItems || []) if (!seen.has(s.video_id)) { seen.add(s.video_id); out.push({ ...s, ready: true }); }
    return out;
  }
  const api = { merge };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else window.SnowmateVideoList = api;
})();
