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
