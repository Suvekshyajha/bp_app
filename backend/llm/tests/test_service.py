"""The skeleton: it starts, it demands the token, and it refuses to start without one."""

import grpc
import pytest

import llm_pb2
from common.service_auth import require_service_token


def meta(token):
    return (("authorization", f"Bearer {token}"),)


async def status_of(awaitable):
    with pytest.raises(grpc.aio.AioRpcError) as error:
        await awaitable

    return error.value.code()


@pytest.mark.asyncio
async def test_a_call_without_the_token_is_refused(stub):
    client, _ = stub

    assert await status_of(client.Complete(llm_pb2.CompleteRequest(model="m"))) == grpc.StatusCode.UNAUTHENTICATED


@pytest.mark.asyncio
async def test_a_wrong_token_is_refused_on_the_stream_too(stub):
    client, _ = stub

    async def read():
        async for _ in client.Stream(llm_pb2.CompleteRequest(model="m"), metadata=meta("nope")):
            pass

    assert await status_of(read()) == grpc.StatusCode.UNAUTHENTICATED


@pytest.mark.asyncio
async def test_the_right_token_reaches_the_servicer(stub):
    client, token = stub

    # An empty request is refused by the servicer itself, which proves the call got past the token check
    assert await status_of(client.Complete(llm_pb2.CompleteRequest(model="m"), metadata=meta(token))) == grpc.StatusCode.INVALID_ARGUMENT


def test_it_will_not_start_without_a_token_on_a_public_address():
    with pytest.raises(RuntimeError):
        require_service_token(None, False, "0.0.0.0", name="LLM_SERVICE_TOKEN")


# ---- the service reads its own .env file ----

def test_main_loads_the_env_file_that_sits_next_to_it_whatever_the_working_folder(tmp_path):
    """A copy of main.py with a .env beside it: the settings in that file must be in the environment when
    main's module-level settings are read (the token, and the Groq keys that clients.py reads on import).
    The real .env is never touched: the copy lives in a temporary folder."""

    import os
    import pathlib
    import subprocess
    import sys

    llm_folder = pathlib.Path(__file__).resolve().parent.parent
    (tmp_path / "main.py").write_text((llm_folder / "main.py").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / ".env").write_text(
        "LLM_SERVICE_TOKEN=token-from-the-env-file-0123456789abcdef\nGROQ_API_KEY=key-from-the-env-file\n",
        encoding="utf-8",
    )
    environment = {k: v for k, v in os.environ.items() if k not in ("LLM_SERVICE_TOKEN", "GROQ_API_KEY")}
    environment["PYTHONPATH"] = str(llm_folder)

    found = subprocess.run(
        [sys.executable, "-c", "import main, os; print(main.SERVICE_TOKEN); print(os.getenv('GROQ_API_KEY'))"],
        cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=60,
    )

    assert found.stdout.split() == ["token-from-the-env-file-0123456789abcdef", "key-from-the-env-file"], found.stderr[-500:]


def test_a_real_environment_variable_beats_the_env_file(tmp_path):
    import os
    import pathlib
    import subprocess
    import sys

    llm_folder = pathlib.Path(__file__).resolve().parent.parent
    (tmp_path / "main.py").write_text((llm_folder / "main.py").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / ".env").write_text("LLM_SERVICE_TOKEN=from-the-file-0123456789abcdef0123456789\nGROQ_API_KEY=k\n", encoding="utf-8")
    environment = {**os.environ, "PYTHONPATH": str(llm_folder), "LLM_SERVICE_TOKEN": "from-the-real-environment-0123456789ab"}

    found = subprocess.run(
        [sys.executable, "-c", "import main; print(main.SERVICE_TOKEN)"],
        cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=60,
    )

    assert found.stdout.strip() == "from-the-real-environment-0123456789ab", found.stderr[-500:]
