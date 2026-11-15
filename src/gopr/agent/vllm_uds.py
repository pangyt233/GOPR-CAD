"""Token-in/token-out HTTP over a Unix socket; continuous vLLM scheduling.

No retries after submission. The caller persists raw data before local parsing.
"""

import time
import httpx
from .qwen_parser import decode


class NotDispatched(ConnectionError):
    """Connection was never established, so no HTTP request reached the engine."""


class UDSClient:
    inline_raw = True

    def __init__(self, path, tokenizer, *, timeout=3600, transport=None):
        self.tokenizer = tokenizer
        # Limits belong to the supplied transport. Fresh UDS streams avoid idle
        # keep-alive retirement races between stages; never retry after sending.
        self.http = httpx.Client(
            transport=transport
            or httpx.HTTPTransport(
                uds=str(path),
                retries=3,
                limits=httpx.Limits(max_connections=64, max_keepalive_connections=0),
            ),
            base_url="http://unix",
            timeout=timeout,
        )

    def __call__(self, request, *, persist=None):
        ids = self.tokenizer.apply_chat_template(
            request["messages"],
            tools=request["tools"],
            tokenize=True,
            add_generation_prompt=True,
            enable_thinking=True,
        )
        if hasattr(ids, "input_ids"):
            ids = ids.input_ids
        elif isinstance(ids, dict):
            ids = ids["input_ids"]
        if hasattr(ids, "tolist"):
            ids = ids.tolist()
        if ids and isinstance(ids[0], (list, tuple)):
            ids = ids[0]
        if (
            len(ids) != request["input_tokens"]
            or len(ids) > 8192
            or len(ids) + request["output_limit"] > 16384
        ):
            raise ValueError(
                "Complete template exceeds/mismatches the approved capacity"
            )
        payload = {
            "model": request["model"],
            "prompt": ids,
            "max_tokens": request["output_limit"],
            **request["generation"],
            "skip_special_tokens": False,
            "return_token_ids": True,
            "stream": False,
            "n": 1,
            "repetition_penalty": 1.0,
            "presence_penalty": 0.0,
            "frequency_penalty": 0.0,
        }
        started = time.monotonic()
        try:
            response = self.http.post("/v1/completions", json=payload)
        except (httpx.ConnectError, httpx.ConnectTimeout) as error:
            raise NotDispatched(
                "UDS connection was not established after pre-send retries"
            ) from error
        response.raise_for_status()
        body = response.json()
        choice = body["choices"][0]
        raw = {
            "text": choice["text"],
            "token_ids": choice["token_ids"],
            "prompt_token_ids": choice["prompt_token_ids"],
            "expected_prompt_token_ids": ids,
            "finish_reason": choice["finish_reason"],
            "stop_reason": choice.get("stop_reason"),
            "engine_request_id": body["id"],
            "seconds": time.monotonic() - started,
        }
        if persist is not None:
            persist(raw)
        if not isinstance(raw["token_ids"], list) or raw["prompt_token_ids"] != ids:
            raise RuntimeError(
                "UDS token identity failure; raw reply retained, no resubmission"
            )
        result = decode(self.tokenizer, request, raw)
        result["raw"]["transport"] = "vllm-serve-http-over-uds"
        return result

    def close(self):
        self.http.close()
