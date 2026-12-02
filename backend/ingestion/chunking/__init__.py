"""Stage 2: turn a parsed document into chunks, no LLM involved (plan 15.4-15.6)."""

import statistics
from dataclasses import dataclass

from analysis_schema import DEFAULT_PARAMS, Analysis
from chunking import strategies
from chunking.hybrid import _table_chunks, hybrid as hybrid_chunker
from chunking.semantic import semantic as semantic_chunker
from chunking.strategies import ChunkingFallback, Meter
from chunking.validate import ChunkingError, ChunkingFailed, TooManyChunks, find_problem
from doc_model import Block, Chunk, ParsedDocument

STRATEGIES = {
    "single_chunk": strategies.single_chunk,
    "fixed_size": strategies.fixed_size,
    "sentence": strategies.sentence,
    "paragraph": strategies.paragraph,
    "recursive": strategies.recursive,
    "heading_aware": strategies.heading_aware,
    "sliding_window": strategies.sliding_window,
    "semantic": semantic_chunker,
    "hybrid": hybrid_chunker,
}


@dataclass
class ChunkResult:
    chunks: list[Chunk]
    report: dict


def block_kind(block: Block) -> str:
    return "table" if block.type == "table" else block.kind


def set_chunk_types(chunks: list[Chunk], blocks: list[Block]) -> None:
    """Say what each chunk holds. A chunk made only of one kind is that kind;
    anything mixed is plain text."""

    for chunk in chunks:
        kinds = {block_kind(blocks[index]) for index, _, _ in chunk.spans}
        chunk.chunk_type = kinds.pop() if len(kinds) == 1 else "text"


def _run_chunker(chunker, blocks: list[Block], params: dict) -> list[Chunk]:
    """Run a chunker so that a table or a figure caption is never merged with
    the prose around it.

    The runs of blocks between them go to the chosen chunker. Each table
    becomes its own chunk(s), the header row repeated when it must be split,
    and so does each caption. The hybrid chunker already handles tables.
    """

    def alone(block: Block) -> bool:
        return block.kind == "image_caption" or (block.type == "table" and chunker is not hybrid_chunker)

    if not any(alone(block) for block in blocks):
        return chunker(blocks, params)

    meter = Meter()
    chunks: list[Chunk] = []
    run: list[int] = []

    def flush() -> None:
        if run:
            chunks.extend(chunker(blocks, params, list(run)))
            run.clear()

    for index, block in enumerate(blocks):
        if alone(block):
            flush()
            if block.type == "table":
                chunks.extend(_table_chunks(block, index, params["table_chunk_size"], meter))
            else:
                chunks.extend(strategies.recursive(blocks, params, [index]))
        else:
            run.append(index)

    flush()
    return chunks


def _add_reason(existing: str, new: str) -> str:
    return new if not existing else f"{existing};{new}"


def run_chunking(parsed: ParsedDocument, analysis: Analysis) -> ChunkResult:
    """Chunk the document the way the analysis says, and check the result.

    If the chosen chunker cannot be used or its chunks fail the checks, the
    recursive chunker runs with the default parameters instead and the reason
    is recorded. Raises ChunkingError when even that fails.
    """

    blocks = parsed.blocks
    used = analysis.strategy
    params = dict(analysis.params)
    reason = analysis.fallback_reason

    chunks = None
    chunker = STRATEGIES.get(used)
    if chunker is None:
        reason = _add_reason(reason, f"unsupported_strategy:{used[:40]}")
        used, params = "recursive", dict(DEFAULT_PARAMS)
    else:
        try:
            chunks = _run_chunker(chunker, blocks, params)
        except ChunkingFallback as error:
            reason = _add_reason(reason, error.reason)
            used, params, chunks = "recursive", dict(DEFAULT_PARAMS), None

    if chunks is None:
        chunks = _run_chunker(strategies.recursive, blocks, params)

    set_chunk_types(chunks, blocks)
    problem = find_problem(chunks, blocks, params)

    if problem:
        already_default = used == "recursive" and params == DEFAULT_PARAMS
        if already_default:
            raise ChunkingFailed()

        reason = _add_reason(reason, f"invalid_chunks:{problem}")
        used, params = "recursive", dict(DEFAULT_PARAMS)
        chunks = _run_chunker(strategies.recursive, blocks, params)
        set_chunk_types(chunks, blocks)

        if find_problem(chunks, blocks, params):
            raise ChunkingFailed()

    for number, chunk in enumerate(chunks):
        chunk.index = number

    sizes = sorted(chunk.tokens for chunk in chunks)
    report = {
        "analysis_source": analysis.source,
        "requested_strategy": analysis.requested_strategy or analysis.strategy,
        "used_strategy": used,
        "params_requested": analysis.params_requested,
        "params_used": {
            "chunk_size": params["chunk_size"],
            "chunk_overlap": params["chunk_overlap"],
            "min": params["min_chunk_size"],
            "max": params["max_chunk_size"],
        },
        "clamped": analysis.clamped,
        "fallback_reason": reason,
        "chunk_count": len(chunks),
        "token_stats": {
            "min": sizes[0],
            "median": int(statistics.median(sizes)),
            "max": sizes[-1],
        },
    }
    return ChunkResult(chunks=chunks, report=report)
