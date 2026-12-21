"""The retriever holds no model key and has no Groq code: every model call goes through the LLM service."""

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
FORBIDDEN = re.compile(r"^\s*(import groq|from groq\b)|AsyncGroq|GROQ_API_KEY|GROQ_FALLBACK|CARE_GROQ", re.M)


def service_files():
    for path in ROOT.rglob("*.py"):
        parts = path.relative_to(ROOT).parts

        if parts[0] in (".venv", "tests") or "__pycache__" in parts or path.name.endswith(("_pb2.py", "_pb2_grpc.py")):
            continue

        yield path


def test_no_module_imports_groq_or_reads_a_model_key():
    found = [str(p.relative_to(ROOT)) for p in service_files() if FORBIDDEN.search(p.read_text(encoding="utf-8"))]

    assert found == []
