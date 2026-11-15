import json


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _strict_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate JSON key: " + key)
            result[key] = value
        return result

    value = json.loads(text, object_pairs_hook=pairs)
    _json(value)  # Reject NaN/Infinity, including overflow such as 1e999.
    return value


def action(response, *, json_loader=None):
    """Read one reply without repairs. Preserve extra tool calls in raw trace."""
    loads = json_loader or _strict_json
    if response.get("eligible_for_action") is False:
        raise RuntimeError(
            "bridge failed or observed non-ACI tools; inspect the preserved result"
        )
    if response.get("provider") == "qwen":
        if response.get("http_status", 200) != 200:
            raise RuntimeError(
                "model HTTP error; inspect the durable response before another call"
            )
        raw = response["raw"]
        raw = loads(raw) if isinstance(raw, str) else raw
        message = raw["choices"][0]["message"]
        if not isinstance(message, dict):
            raise ValueError("model message must be an object")
        calls = message.get("tool_calls") or []
        if calls:
            fn = calls[0]["function"]
            args = fn["arguments"]
            args = loads(args) if isinstance(args, str) else args
            result = {"tool": fn["name"], "arguments": args}
        else:
            result = loads(message.get("content") or "")
    else:
        text = response.get("final")
        if text is None and isinstance(response.get("raw"), dict):
            text = response["raw"].get("final")
        result = loads(text)
    if not isinstance(result, dict) or set(result) != {"tool", "arguments"}:
        raise ValueError("one {tool,arguments} object is required")
    if json_loader and isinstance(result.get("arguments"), str):
        result["arguments"] = loads(result["arguments"])
    if not isinstance(result["tool"], str) or not isinstance(result["arguments"], dict):
        raise ValueError("tool must be a string and arguments a JSON object")
    _json(result)
    return result
