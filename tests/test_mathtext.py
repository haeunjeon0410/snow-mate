"""모델이 수식을 LaTeX 표기로 쓴 답을 읽을 수 있는 글자로 바꾼다 (ADR-0067).
질문창은 글자만 보이므로 표기가 그대로 드러났고, 표기의 명령(dots, leq)을 검증이 근거 밖 영문 낱말로 보아 그 문장을 뺐다(12/10 주유소 증명 답)."""
import pytest

from conftest import fake_embed
from server import ask as ask_mod
from server import corpus, mathtext


@pytest.mark.parametrize("src, out", [
    (r"출발지를 \(s_0=0\), 목적지를 \(s_{k+1}=L\)이라 두면", "출발지를 s₀=0, 목적지를 sₖ₊₁=L이라 두면"),
    (r"즉 \(k'<k\)입니다.", "즉 k′<k입니다."),
    (r"최적해 \(S'=\{s'_1,\dots,s'_{k'}\}\)가 있다고", "최적해 S′={s′₁,…,s′ₖ′}가 있다고"),
    (r"\(s_{i+2}-s_i>K\)를 만족하므로", "sᵢ₊₂-sᵢ>K를 만족하므로"),
    (r"정렬에 $O(n \log n)$, 반복문에 $O(n)$", "정렬에 O(n log n), 반복문에 O(n)"),
    (r"\(a \leq b\)이고 \(c \ge d\), \(x \neq y\)", "a ≤ b이고 c ≥ d, x ≠ y"),
    (r"\(n^2\)과 \(2^{n}\), \(n^{k+1}\)", "n²과 2ⁿ, nᵏ⁺¹"),
    (r"\(\frac{n}{2}\)번, \(\frac{n(n-1)}{2}\)번", "n/2번, (n(n-1))/2번"),
    (r"\(T(n) = 2T(n/2) + \Theta(n)\)", "T(n) = 2T(n/2) + Θ(n)"),
    (r"\[ \sum_{i=1}^{n} i = \frac{n(n+1)}{2} \]", "Σᵢ₌₁ⁿ i = (n(n+1))/2"),
    (r"\(\text{cost} \times 2\), \(\sqrt{n}\), \(\lfloor n/2 \rfloor\)", "cost × 2, √(n), ⌊ n/2 ⌋"),
    (r"\(x_{\text{max}}\)와 \(a_q\)", "x_(max)와 a_q"),          # 아래 첨자 글자가 없는 문자는 풀어서 쓴다
    ("같은 주유소를 선택한 마지막 인덱스를\n\\[\nj=\\max\\{i : s_i=s'_i\\}\n\\]\n라고 둡니다.", "같은 주유소를 선택한 마지막 인덱스를 j=max{i : sᵢ=s′ᵢ} 라고 둡니다."),      # 줄을 따로 쓴 수식은 그 문장에 붙인다
    ("점화식은 다음과 같습니다.\n\\[ T(n)=2T(n/2)+n \\]\n따라서 정렬 시간이 정해집니다.", "점화식은 다음과 같습니다.\nT(n)=2T(n/2)+n\n따라서 정렬 시간이 정해집니다."),
    ("s_{i+2}-s_i>K는 필요하고 L-s_{k'}>K, n^{2}입니다.", "sᵢ₊₂-sᵢ>K는 필요하고 L-sₖ′>K, n²입니다."),          # 구분 기호 없이 쓴 첨자
])
def test_latex_becomes_readable_text(src, out):
    assert mathtext.plain(src) == out


@pytest.mark.parametrize("text", [
    "정렬에 O(n log n)이 걸리고 반복문은 n번 돕니다. [S1]",
    "변수 my_var와 max_weight를 씁니다.\nfor i in range(n):\n    total += w[i]",
    "가격이 $100이고 환율이 $1에 1,300원입니다.",
    "리스료의 현재가치는 1,000,000원이고 2^10은 쓰지 않습니다.",
    "경로는 C:\\data\\new 입니다.",
    "배열 a_i와 s_1을 씁니다.",                                  # 중괄호 첨자가 없는 글의 밑줄은 변수 이름일 수 있다
])
def test_text_without_latex_is_left_exactly_as_it_was(text):
    assert mathtext.plain(text) == text


def test_an_answer_written_in_latex_keeps_every_step_and_shows_no_markup(tmp_path):
    p = tmp_path / "t.db"
    text = "알고리즘 이 고른 주유소 를 S 라고 하고 최적해 가 더 적게 들른다고 가정 하면 모순 이다"
    ch = corpus.chunk_segments([{"start": i * 10.0, "end": i * 10.0 + 10.0, "text": f"{text} {i}"} for i in range(4)])
    corpus.save_chunks("v1", "주유소", "speech", ch, fake_embed([c["text"] for c in ch]), p)
    reply = (r"출발지를 \(s_0=0\)이라 두겠습니다 [S1]. 알고리즘보다 적게 들르는 최적해 \(S'=\{s'_1,\dots,s'_{k'}\}\)가 있다고 가정하겠습니다 [S1]. "
             r"즉 \(k'<k\)입니다. 그러면 \(s_{i+2}-s_i \leq K\)가 되어 모순입니다 [S1].")
    r = ask_mod.ask("v1", 10.0, "알고리즘 이 고른 주유소 가 최소 임을 증명", embedder=fake_embed, llm=lambda m: reply, db_path=p)
    assert "가정하겠습니다" in r["answer"] and "모순입니다" in r["answer"]          # 표기의 명령 때문에 빠지던 문장
    assert "\\" not in r["answer"] and "s′ₖ′" in r["answer"] and "≤" in r["answer"]
    assert not (r.get("verified") or {}).get("dropped")


def test_math_operator_names_are_notation_not_words_to_verify():
    from server import verify
    kept, dropped = verify.trim("마지막 인덱스를 j=max{i : sᵢ=s′ᵢ} 라고 둡니다. 이것을 Dijkstra 방법이라 해요.", [{"text": "인덱스 주유소"}], "증명")
    assert "max" in kept and dropped == ["dijkstra"]
