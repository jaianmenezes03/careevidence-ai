"""The rerankers that H3 T9 compares, pinned by revision and file hashes. None is chosen.

All of them read at most 512 tokens here, the common configuration of the comparison.
"""

from __future__ import annotations

from careevidence.adapters.search.reranker import RerankerSpec, YesNoPrompt

MINILM = RerankerSpec(
    name="cross-encoder/ms-marco-MiniLM-L6-v2",
    revision="233902d25c440f23af6f7d6e94d2946bac0bee0a",
    max_tokens=512,
    padding_id=0,
    segments=True,
    weights_sha256="821d1aa69520101d6e0737f78a042ae25b19e5cb9160701909d10434f4aeb0ae",
    config_sha256="380e02c93f431831be65d99a4e7e5f67c133985bf2e77d9d4eba46847190bacc",
    vocabulary_sha256="d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
)

BGE_V2_M3 = RerankerSpec(
    name="BAAI/bge-reranker-v2-m3",
    revision="953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e",
    max_tokens=512,
    padding_id=1,
    weights_sha256="d9e3e081faff1eefb84019509b2f5558fd74c1a05a2c7db22f74174fcedb5286",
    config_sha256="13dcd6c31d9fec9d1d8e158702072f62d7fa7d312a64b9fe057bec9a08cfe41a",
    vocabulary_sha256="69564b696052886ed0ac63fa393e928384e0f8caada38c1f4864a9bfbf379c15",
)

GTE_MODERNBERT = RerankerSpec(
    name="Alibaba-NLP/gte-reranker-modernbert-base",
    revision="f7481e6055501a30fb19d090657df9ec1f79ab2c",
    max_tokens=512,
    padding_id=50283,
    weights_sha256="13c533d902d6a48fa97375c6856c3e60854f9228ea760e3fc18ebde057e0cf31",
    config_sha256="c9316ff715158502dad782f35454eee18de984160618dc30afe7508feb46b7ce",
    vocabulary_sha256="2aea6ff4701d063e7e029b6be695a1659f2caaa2ae4fb0e8b18285818271becd",
)

GTE_MULTILINGUAL = RerankerSpec(
    name="Alibaba-NLP/gte-multilingual-reranker-base",
    revision="9ba3cad4568fc0c9299265c963d1eb11df23840d",
    max_tokens=512,
    padding_id=1,
    weights_sha256="10ebaa49322dd7e01a13a91c49810939e3f91f231aceaa47fdf0cab3083954f6",
    config_sha256="04d0512bf4b658a2a60d7e3a8b6cf4338fa363e912970dbccefc9dc15e7c18a1",
    vocabulary_sha256="d6f76fe13d42f80dcee0cb86a1aeb5f14f8909bb8a8782f7a4a4ad76697ef164",
)

# The prompt is the one of the model card, word for word, with its default instruction.
QWEN3_06B = RerankerSpec(
    name="Qwen/Qwen3-Reranker-0.6B",
    revision="e61197ed45024b0ed8a2d74b80b4d909f1255473",
    max_tokens=512,
    padding_id=151643,
    weights_sha256="27cd75a405b9c1b46b59abfd88aaa209e6fed2a1972cde9b70e7659537c5e65b",
    config_sha256="d479c427a9ca5295218063d4f9aca4f297ab4ac27487cca7af42c84643d51ef0",
    vocabulary_sha256="aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4",
    prompt=YesNoPrompt(
        prefix=(
            "<|im_start|>system\nJudge whether the Document meets the requirements based on the "
            'Query and the Instruct provided. Note that the answer can only be "yes" or "no".'
            "<|im_end|>\n<|im_start|>user\n"
        ),
        body=(
            "<Instruct>: Given a web search query, retrieve relevant passages that answer the "
            "query\n<Query>: {question}\n<Document>: {passage}"
        ),
        suffix="<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n",
        yes="yes",
        no="no",
    ),
)

CANDIDATES = (MINILM, BGE_V2_M3, GTE_MODERNBERT, GTE_MULTILINGUAL, QWEN3_06B)
