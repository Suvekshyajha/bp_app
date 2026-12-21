"""The shape of llm.proto: every field survives a round trip, and the optional ones can be told apart from zero."""

import llm_pb2


def test_a_request_round_trips_with_every_field():
    request = llm_pb2.CompleteRequest(
        key=llm_pb2.KEY_READER, model="openai/gpt-oss-120b", temperature=0.0, reasoning_effort="low",
        timeout_seconds=7.5, step="rewrite",
        messages=[llm_pb2.Message(role="system", content="s"), llm_pb2.Message(role="user", content="u")],
    )

    again = llm_pb2.CompleteRequest.FromString(request.SerializeToString())

    assert again.key == llm_pb2.KEY_READER and again.model == "openai/gpt-oss-120b"
    assert [(m.role, m.content) for m in again.messages] == [("system", "s"), ("user", "u")]
    assert again.HasField("temperature") and again.temperature == 0.0
    assert (again.reasoning_effort, again.timeout_seconds, again.step) == ("low", 7.5, "rewrite")


def test_a_temperature_of_zero_is_not_the_same_as_none():
    assert not llm_pb2.CompleteRequest().HasField("temperature")
    assert llm_pb2.CompleteRequest(temperature=0).HasField("temperature")


def test_the_main_key_is_the_default():
    assert llm_pb2.CompleteRequest().key == llm_pb2.KEY_MAIN


def test_a_reply_and_a_chunk_carry_text_model_and_optional_usage():
    reply = llm_pb2.CompleteReply(text="hi", model="m", usage=llm_pb2.Usage(prompt_tokens=3, completion_tokens=4))
    chunk = llm_pb2.Chunk(text="h")

    again = llm_pb2.CompleteReply.FromString(reply.SerializeToString())

    assert (again.text, again.model, again.usage.prompt_tokens, again.usage.completion_tokens) == ("hi", "m", 3, 4)
    assert again.HasField("usage") and not llm_pb2.Chunk.FromString(chunk.SerializeToString()).HasField("usage")


def test_the_service_has_the_two_calls_and_only_the_stream_streams():
    methods = {m.name: m for m in llm_pb2.DESCRIPTOR.services_by_name["LlmService"].methods}

    assert set(methods) == {"Complete", "Stream"}
    assert not methods["Complete"].server_streaming and methods["Stream"].server_streaming
