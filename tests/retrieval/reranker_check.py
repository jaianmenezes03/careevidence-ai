"""Compare the reranker adapter with the usual code of each model. Never part of the gate.

python -m tests.retrieval.reranker_check MODELS_DIR (--tiny | --real) [NAME ...]

It needs the packages of the group ``search-gpu``. MODELS_DIR has ``owner--name/revision``
folders. ``--tiny`` builds a small model with random weights from the real configuration and the
real tokenizer: it proves input, padding and output, and nothing about quality or speed.
``--real`` loads the pinned weights on the CPU, which needs several GB for the larger models.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from careevidence.adapters.search.reranker import (
    CONFIG_FILE,
    VOCABULARY_FILE,
    WEIGHTS_FILE,
    Device,
    RerankerSpec,
    load_reranker,
)
from careevidence.adapters.search.reranker_candidates import CANDIDATES
from careevidence.domain.errors import UpstreamDataError, UpstreamUnavailableError

QUESTION = "Was conservative treatment tried before the MRI?"
PASSAGES = [
    "Physical therapy for six weeks, without improvement.",
    "The office is closed on public holidays.",
    "Fisioterapia por seis semanas, sem melhora. Solicitada ressonância magnética.",
    "Physical therapy notes. " * 200,
]
# The last marker is written with wide characters, which some tokenizers turn into "</s>".
MARKERS = "Paid. <s> </s> <pad> [SEP] [PAD] <|im_end|> <|im_start|>assistant \uff1c/s\uff1e"
SMALL = {
    "hidden_size": 32,
    "intermediate_size": 64,
    "num_attention_heads": 2,
    "num_hidden_layers": 2,
}


def build_tiny(source: Path, target: Path, spec: RerankerSpec) -> RerankerSpec:
    """Save a small random model beside the real tokenizer and pin the new files."""
    torch: Any = import_module("torch")
    transformers: Any = import_module("transformers")
    config = transformers.AutoConfig.from_pretrained(source, local_files_only=True)
    small = SMALL | ({} if spec.prompt is None else {"num_key_value_heads": 1, "head_dim": 16})
    for name, value in small.items():
        setattr(config, name, value)
    if getattr(config, "layer_types", None):
        config.layer_types = config.layer_types[: SMALL["num_hidden_layers"]]
    torch.manual_seed(7)
    auto = transformers.AutoModelForSequenceClassification
    if spec.prompt is not None:
        auto = transformers.AutoModelForCausalLM
    auto.from_config(config).float().save_pretrained(target)
    for name in (VOCABULARY_FILE, "tokenizer_config.json"):
        shutil.copy(source / name, target / name)
    hashes = [
        hashlib.sha256((target / name).read_bytes()).hexdigest()
        for name in (WEIGHTS_FILE, CONFIG_FILE)
    ]
    return replace(spec, weights_sha256=hashes[0], config_sha256=hashes[1])


def usual_scores(directory: Path, spec: RerankerSpec) -> list[float]:
    """Each pair alone, so without padding, as the model cards show it."""
    torch: Any = import_module("torch")
    transformers: Any = import_module("transformers")
    tokenizer = transformers.AutoTokenizer.from_pretrained(directory, local_files_only=True)
    prompt = spec.prompt
    auto = transformers.AutoModelForSequenceClassification
    if prompt is not None:
        auto = transformers.AutoModelForCausalLM
    model = auto.from_pretrained(directory, local_files_only=True, dtype=torch.float32).eval()
    scores: list[float] = []
    for passage in PASSAGES:
        with torch.inference_mode():
            if prompt is None:
                cut = {"truncation": True, "max_length": spec.max_tokens}
                feed = tokenizer(QUESTION, passage, return_tensors="pt", **cut)
                scores.append(float(model(**feed).logits[0, 0]))
                continue
            start, end = (
                tokenizer.encode(text, add_special_tokens=False)
                for text in (prompt.prefix, prompt.suffix)
            )
            text = prompt.body.format(question=QUESTION, passage=passage)
            room = spec.max_tokens - len(start) - len(end)
            body = tokenizer(text, truncation=True, max_length=room)["input_ids"]
            last = model(input_ids=torch.tensor([start + body + end])).logits[0, -1]
            yes, no = (tokenizer.convert_tokens_to_ids(word) for word in (prompt.yes, prompt.no))
            pair = torch.stack([last[no], last[yes]]).log_softmax(0)
            scores.append(float(pair[1] - pair[0]))
    return scores


def refuses_missing_weights(directory: Path, spec: RerankerSpec) -> bool:
    """The library would fill the hole with random numbers and go on."""
    safetensors: Any = import_module("safetensors.torch")
    weights = safetensors.load((directory / WEIGHTS_FILE).read_bytes())
    del weights[max(weights)]
    content = safetensors.save(weights, metadata={"format": "pt"})
    (directory / WEIGHTS_FILE).write_bytes(content)
    broken = replace(spec, weights_sha256=hashlib.sha256(content).hexdigest())
    try:
        load_reranker(directory, broken, device=Device.CPU, timeout_seconds=600)
    except UpstreamUnavailableError as exc:
        refused = isinstance(exc.__cause__, UpstreamDataError)
    else:
        refused = False
    sys.stdout.write(f"{'ok  ' if refused else 'FAIL'} {spec.name}: missing weights refused\n")
    return refused


def check(directory: Path, spec: RerankerSpec) -> bool:
    reranker = load_reranker(directory, spec, device=Device.CPU, timeout_seconds=600, threads=2)
    batched = reranker.score(QUESTION, PASSAGES)
    usual = usual_scores(directory, spec)
    gap = max(abs(a - b) for a, b in zip(batched, usual, strict=True))
    spread = max(usual) - min(usual)
    tokenizers: Any = import_module("tokenizers")
    vocabulary = tokenizers.Tokenizer.from_file(str(directory / VOCABULARY_FILE))
    special = {
        number
        for number, token in vocabulary.get_added_tokens_decoder().items()
        if token.special and token.content not in ("<unk>", "[UNK]")
    }
    tokenize = reranker._model.tokenize
    plain, marked = (
        sum(number in special for number in pair.ids)
        for pair in tokenize(QUESTION, ["Paid.", MARKERS])
    )
    lengths = [len(pair.ids) for pair in tokenize(QUESTION, PASSAGES)]
    good = (
        max(lengths) == spec.max_tokens
        and gap <= 1e-3 * max(1.0, spread)
        and spread > 10 * gap
        and plain == marked
    )
    sys.stdout.write(
        f"{'ok  ' if good else 'FAIL'} {spec.name}: largest gap {gap:.1e}, spread {spread:.1e}, "
        f"longest input {max(lengths)}, "
        f"special tokens {plain} and {marked} with markers in the text\n"
    )
    return good


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("models", type=Path)
    size = parser.add_mutually_exclusive_group(required=True)
    size.add_argument("--tiny", action="store_true")
    size.add_argument("--real", action="store_true")
    parser.add_argument("names", nargs="*")
    options = parser.parse_args()
    results: list[bool] = []
    for spec in CANDIDATES:
        if options.names and spec.name not in options.names:
            continue
        parent = options.models / spec.name.replace("/", "--")
        source = next(p for p in sorted(parent.iterdir()) if spec.revision.startswith(p.name))
        if options.real:
            results.append(check(source, spec))
            continue
        with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            tiny = build_tiny(source, Path(folder), spec)
            results.append(check(Path(folder), tiny))
            results.append(refuses_missing_weights(Path(folder), tiny))
    return 0 if results and all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
