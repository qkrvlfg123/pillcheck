"""모델을 내려받지 않고도 돌아가는 단위 테스트입니다.

임베딩과 검색 품질은 evaluate.py 가 재고, 여기서는 그 앞뒤 단계가
약속한 대로 동작하는지만 확인합니다.

    python -m pytest
"""

import pytest

import config
from rag import generate
from rag.chunk import chunk_documents, chunk_text, split_sentences
from rag.ingest import clean_text, load_documents


# --- ingest -------------------------------------------------------------------

def test_clean_text_정규화와_공백_정리():
    decomposed = "한"  # '한'을 자모로 풀어 쓴 형태(NFD)
    raw = "﻿제목  \r\n\r\n\r\n\r\n본문\t 입니다. " + decomposed
    assert clean_text(raw) == "제목\n\n본문 입니다. 한"


def test_load_documents_샘플_문서를_모두_읽는다():
    documents = load_documents(config.ROOT / "data")
    assert len(documents) == 8
    assert documents[0]["doc_id"] == "01_diabetes_type2"
    assert documents[0]["title"] == "제2형 당뇨병 개요"
    # 폴더 설명 파일은 색인 대상이 아닙니다.
    assert all(not d["source"].lower().startswith("readme") for d in documents)


def test_load_documents_폴더가_없으면_오류():
    with pytest.raises(FileNotFoundError):
        load_documents(config.ROOT / "없는_폴더")


# --- chunk --------------------------------------------------------------------

def test_split_sentences_소수점에서는_자르지_않는다():
    sentences = split_sentences("당화혈색소가 6.5% 이상입니다. 다음 문장입니다.")
    assert sentences == ["당화혈색소가 6.5% 이상입니다.", "다음 문장입니다."]


def test_split_sentences_소제목은_다음_문장에_붙는다():
    sentences = split_sentences("앞 문장입니다.\n\n진단 기준\n기준은 이렇습니다.")
    assert sentences == ["앞 문장입니다.", "진단 기준\n기준은 이렇습니다."]


def test_chunk_text_크기를_넘지_않고_문장을_깨지_않는다():
    text = " ".join(f"이것은 {i}번째 문장입니다." for i in range(40))
    chunks = chunk_text(text, chunk_size=100, overlap=30)
    assert len(chunks) > 1
    assert all(len(c) <= 100 for c in chunks)
    assert all(c.endswith("문장입니다.") for c in chunks)


def test_chunk_text_이웃_청크는_끝_문장을_겹쳐_담는다():
    text = " ".join(f"이것은 {i}번째 문장입니다." for i in range(40))
    chunks = chunk_text(text, chunk_size=100, overlap=30)
    for before, after in zip(chunks, chunks[1:]):
        # 뒤 청크의 앞부분 가운데 앞 청크의 끝과 똑같은 가장 긴 구간이 겹친 분량입니다.
        shared = max(n for n in range(len(after) + 1) if before.endswith(after[:n]))
        assert 0 < shared <= 30
        assert after[:shared].endswith("문장입니다.")  # 문장 단위로 겹칩니다.


def test_chunk_text_겹침이_0이면_겹치지_않는다():
    text = " ".join(f"이것은 {i}번째 문장입니다." for i in range(40))
    chunks = chunk_text(text, chunk_size=100, overlap=0)
    assert " ".join(chunks) == text


def test_chunk_text_청크보다_긴_문장도_빠뜨리지_않는다():
    long_sentence = "가" * 250 + "."
    chunks = chunk_text(long_sentence, chunk_size=100, overlap=20)
    assert all(len(c) <= 100 for c in chunks)
    assert chunks[0][:100] == "가" * 100
    assert chunks[-1].endswith(".")


def test_chunk_text_겹침이_크기_이상이면_오류():
    with pytest.raises(ValueError):
        chunk_text("문장입니다.", chunk_size=100, overlap=100)


def test_chunk_documents_본문을_빠짐없이_담는다():
    documents = load_documents(config.ROOT / "data")
    chunks = chunk_documents(documents, config.CHUNK_SIZE, config.CHUNK_OVERLAP)
    assert len({c["chunk_id"] for c in chunks}) == len(chunks)  # id 가 겹치지 않습니다.
    for doc in documents:
        joined = " ".join(c["text"] for c in chunks if c["doc_id"] == doc["doc_id"])
        for sentence in split_sentences(doc["text"]):
            assert sentence in joined


# --- generate -----------------------------------------------------------------

CHUNKS = [
    {"title": "문서 A", "text": "첫 번째 근거입니다.", "source": "a.txt", "chunk_index": 0, "score": 0.7},
    {"title": "문서 B", "text": "두 번째 근거입니다.", "source": "b.txt", "chunk_index": 3, "score": 0.5},
]


def test_프롬프트에_근거와_질문이_번호와_함께_들어간다():
    prompt = generate.build_user_prompt("질문입니다", CHUNKS)
    assert "[1] 문서: 문서 A\n첫 번째 근거입니다." in prompt
    assert "[2] 문서: 문서 B\n두 번째 근거입니다." in prompt
    assert prompt.endswith("질문: 질문입니다")


def test_키가_없으면_LLM을_부르지_않고_검색_결과를_보여_준다(monkeypatch):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")

    def must_not_be_called(*args):
        raise AssertionError("키가 없는데 LLM 을 호출했습니다.")

    monkeypatch.setattr(generate, "call_llm", must_not_be_called)
    result = generate.generate_answer("질문", CHUNKS)
    assert result["mode"] == "fallback"
    assert "첫 번째 근거입니다." in result["answer"]
    assert "두 번째 근거입니다." in result["answer"]


def test_LLM_호출이_실패하면_사유와_함께_검색_결과를_보여_준다(monkeypatch):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "가짜-키")

    def always_fails(system, user):
        raise generate.LLMError("연결 실패")

    monkeypatch.setattr(generate, "call_llm", always_fails)
    result = generate.generate_answer("질문", CHUNKS)
    assert result["mode"] == "error"
    assert "연결 실패" in result["answer"]
    assert "첫 번째 근거입니다." in result["answer"]


def test_LLM이_답하면_그_답을_그대로_돌려준다(monkeypatch):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "가짜-키")
    monkeypatch.setattr(generate, "call_llm", lambda system, user: "근거에 따른 답입니다 [1].")
    result = generate.generate_answer("질문", CHUNKS)
    assert result == {"answer": "근거에 따른 답입니다 [1].", "mode": "anthropic"}


# --- evaluate -----------------------------------------------------------------

import evaluate  # noqa: E402  (아래 테스트에서만 쓰므로 여기서 불러옵니다.)


def test_정답_청크는_정답_문서에서_근거_문구를_모두_담은_청크다():
    all_chunks = [
        {"chunk_id": "a-0", "doc_id": "a", "text": "15g 을 먹습니다."},
        {"chunk_id": "a-1", "doc_id": "a", "text": "15g 을 먹고 15분 뒤 다시 잽니다."},
        {"chunk_id": "b-0", "doc_id": "b", "text": "15g 을 먹고 15분 뒤 다시 잽니다."},
    ]
    item = {"doc_id": "a", "evidence": ["15g", "15분"]}
    assert evaluate.find_gold_chunks(item, all_chunks) == ["a-1"]


def test_순위와_지표_계산():
    assert evaluate.first_hit_rank(["x", "y", "z"], ["z", "w"]) == 3
    assert evaluate.first_hit_rank(["x", "y"], ["z"]) is None
    metrics = evaluate.summarize_ranks([1, 2, None, 4])
    assert metrics["hit_at_1"] == 0.25
    assert metrics["hit_at_k"] == 0.75
    assert metrics["mrr"] == pytest.approx((1 + 0.5 + 0 + 0.25) / 4)


def test_무작위_추출은_정답_청크가_전부일_때만_항상_맞는다():
    ids = [f"c{i}" for i in range(10)]
    assert evaluate.random_baseline([ids], ids, top_k=3)["hit_at_k"] == 1.0
    assert evaluate.random_baseline([[]], ids, top_k=3)["hit_at_k"] == 0.0


ITEM = {"question": "질문", "reference": "모범 답안"}


def test_채점_결과를_JSON_앞뒤에_글자가_붙어도_읽는다(monkeypatch):
    reply = '판정입니다.\n{"faithful": true, "correct": false, "reason": "핵심이 빠짐"}\n끝.'
    monkeypatch.setattr(evaluate, "call_llm", lambda system, user: reply)
    verdict = evaluate.judge_answer(ITEM, CHUNKS, "답변")
    assert verdict == {"faithful": True, "correct": False, "reason": "핵심이 빠짐"}


def test_채점_결과를_읽지_못하면_통과로_세지_않는다(monkeypatch):
    monkeypatch.setattr(evaluate, "call_llm", lambda system, user: "잘 모르겠습니다")
    verdict = evaluate.judge_answer(ITEM, CHUNKS, "답변")
    assert verdict["faithful"] is None and verdict["correct"] is None
    rows = [verdict, {"faithful": True, "correct": True}]
    assert evaluate.rate(rows, "correct") == "1/1 (100.0%)"  # 판정 불가는 분모에서 빠집니다.
