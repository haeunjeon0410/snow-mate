// 내 북마크와 저장한 답 (R13): 이 브라우저(chrome.storage.local)에만 둔다. 자리(영상 번호 또는 강좌 홈 「course-<강좌 번호>」)마다 60개, 자리 100개까지.
// 영상 위의 질문창(content.js)과 강좌 홈 질문창(coursechat.js)이 같이 쓴다. 「내 학습 기록」(mylog.js)이 이것을 읽어 모은다.
(() => {
  if (window.SnowmateMarks) return;
  const KEY = "snowmateMarks", PLACE = /^[A-Za-z0-9_-]{1,64}$/;
  let chain = Promise.resolve();
  const op = (d) => (chain = chain.then(() => run(d), () => run(d)));          // 차례로: 두 번 누르거나 질문창·단원 정리에서 같이 저장해도 서로 덮어쓰지 않는다
  async function run(d) {
    const vid = String(d.videoId || "");
    if (!PLACE.test(vid)) return null;
    const all = (await chrome.storage.local.get(KEY))[KEY] || {};
    const rec = all[vid] || { items: [] };
    if (d.op === "list") return { items: rec.items };
    if (d.op === "add") {
      const t = Number(d.t);
      if (!Number.isFinite(t) || t < 0 || (d.kind !== "b" && d.kind !== "q")) return null;
      const item = { id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6), kind: d.kind, t, at: Date.now(), text: String(d.text || "").slice(0, 200) };
      if (d.kind === "q") { item.answer = String(d.answer || "").slice(0, 1500); item.sources = Array.isArray(d.sources) ? d.sources.slice(0, 6).map((x) => String(x).slice(0, 30)) : []; }
      if (d.kind === "b") { item.src = "s"; item.answer = String(d.answer || "").slice(0, 300); if (d.detail && typeof d.detail === "object") { try { if (JSON.stringify(d.detail).length <= 9000) item.detail = d.detail; } catch (e) { /* 저장하지 않는다 */ } } }                // 북마크는 단원 정리(s)에서 누른 것만 있다 (장면 북마크는 없앴다)
      rec.items.push(item);
      if (rec.items.length > 60) rec.items.sort((a, b) => a.at - b.at).splice(0, rec.items.length - 60);
      rec.updated = Date.now();
      all[vid] = rec;
      const ids = Object.keys(all);
      if (ids.length > 100) ids.sort((a, b) => (all[a].updated || 0) - (all[b].updated || 0)).slice(0, ids.length - 100).forEach((k) => delete all[k]);
      await chrome.storage.local.set({ [KEY]: all });
      return { id: item.id };
    }
    if (d.op === "remove") {
      rec.items = rec.items.filter((x) => x.id !== d.mark);          // d.id는 요청 번호다
      rec.updated = Date.now();
      all[vid] = rec;
      await chrome.storage.local.set({ [KEY]: all });
      return { ok: true };
    }
    return null;
  }
  window.SnowmateMarks = { op };
})();
