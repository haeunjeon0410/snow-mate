// 교수자 화면의 영상 목록: 강좌 페이지에 있는 영상을 모두 보이고, 서버가 아는 것(질문 수, 자료 준비 여부)을 합친다.
// 서버 목록만 쓰면 학생이 열어 자료가 올라간 영상만 나와서, 처음 보는 과목은 목록이 비었다.
(() => {
  /** pageItems: 강좌 페이지 순서의 [{video_id, title}], serverItems: 서버의 [{video_id, title, questions, ...}]. 반환: 강좌 페이지 순서 + 서버에만 있는 것. ready:false는 서버에 내용이 없는 영상. */
  function merge(pageItems, serverItems) {
    const byId = new Map((serverItems || []).map((v) => [v.video_id, v]));
    const seen = new Set(), out = [];
    for (const p of pageItems || []) {
      if (!p || !p.video_id || seen.has(p.video_id)) continue;
      seen.add(p.video_id);
      const s = byId.get(p.video_id);
      out.push(s ? { ...s, title: s.title || p.title, ready: true } : { video_id: p.video_id, title: p.title, questions: 0, ready: false });
    }
    for (const s of serverItems || []) if (!seen.has(s.video_id)) { seen.add(s.video_id); out.push({ ...s, ready: true }); }
    return out;
  }
  const api = { merge };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else window.SnowmateVideoList = api;
})();
