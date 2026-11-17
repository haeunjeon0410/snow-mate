// 영상에 맞는 강의자료 PDF를 고른다. SNOWBOARD 강의 페이지는 주차마다 영상과 PDF를 묶어 두므로 「같은 주차」가 가장 믿을 만한 단서다.
// 같은 주차에 PDF가 하나면 그것이고, 여러 개면 이름이 영상과 닮은 것(장 번호나 단원 이름)을 고른다. 같은 주차에 없으면(여러 차시가 PDF 하나를 공유하는 강의)
// 이름이 닮은 다른 주차의 PDF를 쓴다. 닮은 데도 없으면 고르지 않는다 (엉뚱한 자료를 근거로 쓰는 것보다 낫다).
// 화면에 닿지 않는 순수한 규칙이라 node로 시험한다 (tests/pairing_check.js).
(() => {
  const norm = (s) => String(s || "").toLowerCase().replace(/\.[a-z0-9]{2,4}$/, "");
  // 이름에서 뽑는 단서: 장·강 번호("제6장", "6강", "2-recursion"의 2), 그리고 글자 덩어리(영문·한글 2자 이상)
  function chapterOf(name) {
    const s = String(name || "");
    const m = s.match(/제\s*(\d+)\s*[장강]/) || s.match(/(\d+)\s*[장강]/) || s.match(/^\d{4,8}-(\d+)-/) || s.match(/^(\d+)[-_ ]/);
    return m ? Number(m[1]) : null;
  }
  const STOP = new Set(["강의", "자료", "강의자료", "pdf", "ppt", "pptx", "lecture", "slide", "slides", "note", "notes", "수업", "파일"]);
  function tokens(name) {
    return new Set((norm(name).match(/[a-z]{3,}|[가-힣]{2,}/g) || []).filter((t) => !STOP.has(t)));
  }

  // pdfs: [{name, week}], video: {name, week}. 반환: 고른 pdf 항목 또는 null.
  function pick(pdfs, video) {
    const vch = chapterOf(video.name), vtok = tokens(video.name);
    let best = null, bestScore = 0;
    for (const p of pdfs || []) {
      let score = 0;
      const same = p.week != null && p.week === video.week;
      if (same) score += 100;
      const pch = chapterOf(p.name);
      if (vch != null && pch != null) { if (pch !== vch) continue; score += 50; }          // 번호가 서로 다르면 같은 주라도 다른 자료다
      for (const t of tokens(p.name)) if (vtok.has(t)) score += 10;
      // 같은 주차가 아니면 이름이 닮아야만 후보가 된다
      if (!same && score <= 0) continue;
      if (score > bestScore) { best = p; bestScore = score; }
    }
    return best;
  }

  const api = { pick, chapterOf, tokens };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else window.SnowmatePairing = api;
})();
