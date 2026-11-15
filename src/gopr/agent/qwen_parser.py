"""Decode Qwen reasoning and XML tool calls using the vLLM parser."""

import json


def _json_xml_parser(tokenizer, *, loads=None):
    """vLLM 0.19 deferred containers use Python literals, not JSON literals.

    Keep its XML/stream framing, but translate strict JSON into an equivalent
    Python literal only in that internal parsing buffer. Raw output is intact.
    Malformed JSON and JSON strings stay strings; no nested content is repaired.
    """
    from vllm.tool_parsers.qwen3xml_tool_parser import (
        Qwen3XMLToolParser,
        StreamingXMLToolCallParser,
    )

    class JSONContainers(StreamingXMLToolCallParser):
        def _end_element(self, name):
            if (
                name.startswith("parameter")
                and self.current_param_name
                and self.defer_current_parameter
            ):
                body = self.deferred_param_raw_value or self.current_param_value

                def pairs(items):
                    result = {}
                    for key, value in items:
                        if key in result:
                            raise ValueError("duplicate JSON key")
                        result[key] = value
                    return result

                try:
                    value = (
                        loads(body)
                        if loads
                        else json.loads(body, object_pairs_hook=pairs)
                    )
                    json.dumps(value, allow_nan=False)  # Reject NaN/Infinity/overflow.
                except (ValueError, TypeError):
                    value = body
                self.deferred_param_raw_value = repr(value)
                self.should_emit_end_newline = False
            return super()._end_element(name)

    parser = Qwen3XMLToolParser(tokenizer)
    parser.parser = JSONContainers()
    return parser


def decode(tokenizer, request, raw):
    from vllm.entrypoints.openai.chat_completion.protocol import ChatCompletionRequest
    from vllm.reasoning.qwen3_reasoning_parser import Qwen3ReasoningParser

    if raw["prompt_token_ids"] != raw["expected_prompt_token_ids"]:
        raise RuntimeError(
            "generated input differs from verified template; preserve raw"
        )
    spec = ChatCompletionRequest(
        model=request["model"],
        messages=request["messages"],
        tools=request["tools"],
        tool_choice="auto",
        chat_template_kwargs={"enable_thinking": request["thinking"]},
    )
    reasoning, content = Qwen3ReasoningParser(
        tokenizer, chat_template_kwargs={"enable_thinking": request["thinking"]}
    ).extract_reasoning(raw["text"], spec)
    # Never search for tools in reasoning or repair an absent final answer.
    message = {
        "role": "assistant",
        "reasoning": reasoning,
        "content": content,
        "tool_calls": [],
    }
    if content:
        from .tool_json import loads as form_loads

        loader = form_loads if request.get("parser_forms") == "lossless" else None
        parsed = _json_xml_parser(tokenizer, loads=loader).extract_tool_calls(
            content, spec
        )
        message.update(
            content=parsed.content,
            tool_calls=[x.model_dump() for x in parsed.tool_calls],
        )
    usage = {
        "prompt_tokens": len(raw["prompt_token_ids"]),
        "completion_tokens": len(raw["token_ids"]),
        "total_tokens": len(raw["prompt_token_ids"]) + len(raw["token_ids"]),
    }
    return {
        "provider": "qwen",
        "raw": {
            "choices": [{"message": message, "finish_reason": raw["finish_reason"]}],
            "usage": usage,
            "usage_basis": "vllm_engine_token_ids",
            "native_generation": raw,
            "parser_compatibility": request.get(
                "parser_forms", "strict-json-deferred-container"
            ),
        },
        "fee": "NOT AVAILABLE",
    }
