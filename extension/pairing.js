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
  const STOP = new Set(["chapter", "chap", "강의", "자료", "강의자료", "pdf", "ppt", "pptx", "lecture", "slide", "slides", "note", "notes", "수업", "파일", "주차", "차시", "week", "ch", "lec", "of", "to", "in", "on", "an", "is", "by", "vs", "pt", "part", "chapter"]);
  function tokens(name) {
    return new Set((norm(name).match(/[a-z]{2,}|[가-힣]{2,}/g) || []).filter((t) => !STOP.has(t)));
  }

  // 점수: 이름 단서가 주된 근거이고(번호가 맞으면 +40, 겹치는 낱말 하나마다 +25), 같은 주차는 보조 근거다(+15). 이름이 닮은 PDF는 영상 이름에 없는 낱말마다 −10.
  // 같은 주차이기만 한 PDF는 다른 주차의 PDF가 이름으로 더 잘 맞을 때 진다 (예: 영상 "2-ER"는 같은 주의 "Relational Model"이 아니라 앞 주의 "ER").
  // 번호가 서로 다르면 후보에서 뺀다. 아무 단서도 없으면 고르지 않는다.
  function pick(pdfs, video) {
    const vch = chapterOf(video.name), vtok = tokens(video.name);
    let best = null, bestScore = 0, bestNamed = false;
    const sameWeek = (pdfs || []).filter((p) => p.week != null && p.week === video.week).length;
    for (const p of pdfs || []) {
      let score = 0, named = false;
      if (p.week != null && p.week === video.week) score += 15;
      const pch = chapterOf(p.name);
      if (vch != null && pch != null) { if (pch !== vch) continue; score += 40; named = true; }
      const ptok = tokens(p.name);
      for (const t of ptok) if (vtok.has(t)) { score += 25; named = true; }
      if (named) for (const t of ptok) if (!vtok.has(t)) score -= 10;      // 이름이 닮은 PDF끼리는 영상 이름에 없는 낱말이 적은 쪽: 같은 주의 「6-NP-hardness_sample_problems」(1쪽)가 앞 주의 「6-NP-hardness」(본 자료)를 이기지 않게 (12/10)
      if (score > bestScore) { best = p; bestScore = score; bestNamed = named; }
    }
    if (best && !bestNamed && sameWeek > 1) return null;          // 같은 주 PDF가 여럿인데 이름 단서가 하나도 없으면 아무거나 고르지 않는다 (엉뚱한 자료를 근거로 쓰는 것보다 낫다)
    return best;
  }

  const api = { pick, chapterOf, tokens };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else window.SnowmatePairing = api;
})();
