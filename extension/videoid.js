// 강좌 페이지의 영상 항목 번호(cmid) → cmaker 영상 번호. 항목의 보기 페이지(viewer.php)를 열어 읽는다.
// 세 곳(교수자 영상 목록, 학생 화면의 체크 아이콘, 교수자 화면의 콘텐츠 선택)이 같은 읽기와 같은 기억을 쓴다: 같은 번호는 이 브라우저에 기억하고(영상 번호는 바뀌지 않는다),
// 같은 번호를 동시에 여러 곳이 물으면 한 번만 읽는다. 찾지 못한 것은 기억하지 않는다. 보기 페이지를 여는 횟수가 SNOWBOARD 조회 기록에 남을 수 있어(확인 못 함) 읽는 곳을 한 곳으로 모았다.
(() => {
  const KEY = "snowmate-cmid-video";
  const mem = new Map(), flight = new Map();
  try { Object.entries(JSON.parse(localStorage.getItem(KEY) || "{}")).forEach(([k, v]) => { if (v) mem.set(k, v); }); } catch (e) { /* 저장소를 못 읽으면 매번 읽는다 */ }
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(Object.fromEntries(mem))); } catch (e) { /* 저장 실패는 무시 */ } };

  /** 기억해 둔 영상 번호 (없으면 null, 서버나 페이지를 부르지 않는다) */
  const cached = (cmid) => mem.get(String(cmid)) || null;

  /** 영상 번호. 기억에 없으면 보기 페이지를 한 번 읽는다. 못 찾으면 null. */
  function resolve(cmid) {
    const k = String(cmid);
    if (!/^\d+$/.test(k)) return Promise.resolve(null);
    if (mem.has(k)) return Promise.resolve(mem.get(k));
    if (flight.has(k)) return flight.get(k);
    const p = (async () => {
      try {
        const html = await (await fetch(`/mod/xncommons/viewer.php?id=${encodeURIComponent(k)}`, { credentials: "include" })).text();
        const id = (html.match(/cmaker\.sookmyung\.ac\.kr\/em\/([A-Za-z0-9_-]{1,64})/) || [])[1] || null;
        if (id) { mem.set(k, id); save(); }
        return id;
      } catch (e) { return null; }
      finally { flight.delete(k); }
    })();
    flight.set(k, p);
    return p;
  }

  const api = { resolve, cached };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else window.SnowmateVideoId = api;
})();
