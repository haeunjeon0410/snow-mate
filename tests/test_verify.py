"""답의 근거 확인 (T62): 근거에 없는 숫자·영문 낱말이 든 문장만 뺀다. 한글 바꿔 쓰기와 한 자리 숫자는 보지 않는다."""
from server import verify

HITS = [{"text": "이진 탐색은 정렬된 배열에서 중간 원소와 비교해 범위를 절반으로 줄인다. 시간 복잡도는 O(log n)이고 배열 크기가 1,024이면 최대 10번 비교한다."},
        {"text": "Kruskal 알고리즘은 간선을 가중치 순으로 정렬한다."}]


def test_supported_answer_is_unchanged():
    ans = "이진 탐색은 범위를 절반으로 줄여요 [S1]. 크기가 1024이면 최대 10번 비교해요 [S1]."
    assert verify.unsupported(ans, HITS) == []
    assert verify.trim(ans, HITS) == (ans, [])


def test_invented_number_and_name_are_found():
    ans = "이진 탐색은 범위를 절반으로 줄여요 [S1]. 이 방법은 1962년에 Dijkstra가 만들었어요 [S1]."
    assert verify.unsupported(ans, HITS) == ["1962", "dijkstra"]


def test_trim_drops_only_the_sentences_with_unsupported_tokens():
    ans = "이진 탐색은 범위를 절반으로 줄여요 [S1]. 이 방법은 1962년에 만들어졌어요 [S1]. 정렬된 배열에서 써요 [S1]."
    text, bad = verify.trim(ans, HITS)
    assert bad == ["1962"] and "1962" not in text and "절반" in text and "정렬된 배열" in text


def test_everything_unsupported_leaves_nothing():
    text, bad = verify.trim("답은 4242예요 [S1].", HITS)
    assert bad == ["4242"] and text == ""


def test_a_citation_after_the_period_goes_with_its_sentence():
    """「…됩니다. [S2]」처럼 마침표 뒤에 붙은 근거 표시는 그 문장이 빠지면 같이 빠진다. 표시만 남아 답이 「[S2]」로 나간 적이 있다(F164)."""
    text, bad = verify.trim("L 값을 mid + 1로 바꾸면 됩니다. [S2]", [{"text": "큰 쪽으로 옮긴다"}], "L 값은 어떻게 바꾸나요?")
    assert bad == ["mid"] and text == ""
    text, bad = verify.trim("범위를 절반으로 줄여요. [S1] 이 방법은 1962년에 나왔어요. [S1][S2] 정렬된 배열에서 써요. [S1]", HITS)
    assert bad == ["1962"] and text == "범위를 절반으로 줄여요. [S1] 정렬된 배열에서 써요. [S1]"


def test_korean_paraphrase_and_single_digits_are_not_checked():
    ans = "두 배열을 합칠 때 2번 비교하고 3개를 고르는 방식이에요 [S1]."          # 한 자리 숫자는 「두」「세」와 바꿔 쓰는 일이 흔하다
    assert verify.unsupported(ans, HITS) == []


def test_comma_and_spacing_do_not_matter():
    assert verify.unsupported("크기가 1,024이면 O(log n)이에요 [S1].", HITS) == []
    assert verify.unsupported("크기가 1024이면 kruskal을 써요 [S1].", HITS) == []


def test_numbers_and_names_from_the_students_question_may_be_repeated():
    ans = "25919로 나눈 나머지를 구하면 돼요 [S1]. Fermat 방법을 써요 [S1]."
    assert verify.unsupported(ans, HITS) == ["25919", "fermat"]
    assert verify.unsupported(ans, HITS, "25,919로 나머지를 구할 때 Fermat은 어떻게 쓰나요?") == []


def test_word_forms_full_width_digits_and_korean_magnitudes_are_not_flagged():
    """근거에 다른 꼴로 있는 낱말·숫자를 근거 밖으로 보고 맞는 문장을 빼던 것 (11/26 검토)."""
    from server import verify
    ev = lambda t: [{"text": t}]
    assert verify.unsupported("배열(arrays)은 순서가 있다.", ev("array 는 순서")) == []
    assert verify.unsupported("recursive 호출이다.", ev("recursion 은 자기 호출")) == []
    assert verify.unsupported("값은 20이다.", ev("값 ２０")) == []
    assert verify.unsupported("리스료는 100만 원이다.", ev("리스료 1,000,000원")) == []
    assert verify.unsupported("O(n log n)이다.", ev("O(nlogn) 시간")) == []


def test_numbers_are_compared_whole_not_as_pieces_of_other_numbers():
    from server import verify
    assert verify.unsupported("2015년에 바뀌었다.", [{"text": "코드 120150"}]) == ["2015"]
    assert verify.unsupported("10개다.", [{"text": "100개"}]) == ["10"]


def test_trimmed_answers_keep_their_line_breaks():
    from server import verify
    text, bad = verify.trim("1단계 A를 한다.\n2단계 2099를 본다.\n3단계 끝.", [{"text": "A 1 2 3"}])
    assert text == "1단계 A를 한다.\n3단계 끝." and bad == ["2099"]
