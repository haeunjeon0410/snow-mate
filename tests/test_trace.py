"""질문 단계 추적(server/trace.py): 켜면 질문 → 준비 → 확인 → 기록 단계와 답 호출이 한 질문 아래에 남고, 질문 글은 개인정보를 가린 뒤에만 남는다. 끄면 아무것도 남지 않는다."""
import pytest

pytest.importorskip("opentelemetry.sdk.trace")          # 추적 도구는 requirements-eval.txt로만 들어온다: 없으면 이 파일만 건너뛴다 (없는 PC에서 시험 전체가 모으기 단계에서 멈췄다)
from opentelemetry.sdk.trace import TracerProvider  # noqa: E402
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from conftest import fake_embed
from server import ask as ask_mod
from server import corpus, trace


@pytest.fixture
def db(tmp_path, lecture):
    p = tmp_path / "t.db"
    chunks = corpus.chunk_segments(lecture)
    corpus.save_chunks("v1", "경제학", "speech", chunks, fake_embed([c["text"] for c in chunks]), p)
    return p


@pytest.fixture
def spans(monkeypatch):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(trace, "_tracer", provider.get_tracer("test"))
    monkeypatch.setattr(trace, "_ready", True)
    monkeypatch.setenv("SNOWMATE_NO_RECORD", "1")
    return exporter


def test_a_streamed_question_leaves_its_steps_under_one_trace_with_the_question_masked(db, spans):
    def llm_stream(messages):
        yield from ["한계비용은 ", "추가로 드는 비용이에요 ", "[S1]"]
    ev = list(ask_mod.ask_stream("v1", 60.0, "한계비용 이 뭐야 010-1234-5678", embedder=fake_embed, llm_stream=llm_stream, db_path=db))
    assert ev[-1][0] == "done"
    got = {s.name: s for s in spans.get_finished_spans()}
    assert {"question", "prepare", "check", "record"} <= set(got)
    root = got["question"]
    assert all(s.context.trace_id == root.context.trace_id for s in got.values())                    # 한 질문의 단계는 한 추적에 모인다
    assert "010-1234-5678" not in root.attributes["input.value"] and "[전화]" in root.attributes["input.value"]        # 질문 글은 가린 뒤에만 남긴다
    assert root.attributes["snowmate.insufficient"] is False and root.attributes["snowmate.sources"] >= 1
    assert got["check"].attributes["openinference.span.kind"] == "GUARDRAIL"


def test_with_tracing_off_nothing_is_recorded_and_answers_are_the_same(db, monkeypatch):
    monkeypatch.setattr(trace, "_tracer", None)
    monkeypatch.setattr(trace, "_ready", True)
    monkeypatch.setenv("SNOWMATE_NO_RECORD", "1")
    assert trace.start("question") is None and trace.parent_of(None) is None
    with trace.child(None, "x") as s:
        assert s is None
    out = ask_mod.ask("v1", 60.0, "한계비용 이 뭐야", embedder=fake_embed, llm=lambda m: "추가로 드는 비용이에요 [S1]", db_path=db)
    assert out["insufficient"] is False
