"""Shared model client for the Research AI agent.

Pick ONE way to run the model (set environment variables on Render):

1. Groq (FREE online, no card)      -> set GROQ_API_KEY      (MODEL default: openai/gpt-oss-120b)
2. Ollama Cloud (paid per token)    -> set OLLAMA_API_KEY    (MODEL e.g. gemma4:31b)
3. Local Ollama on your PC          -> set nothing           (MODEL default: qwen3:4b)

agent.py and tools.py call chat(...) exactly like ollama.chat(...), so the
rest of the code is unchanged whichever option you use.
"""
import inspect
import json
import os
from types import SimpleNamespace

GROQ_KEY = os.getenv("GROQ_API_KEY")
OLLAMA_KEY = os.getenv("OLLAMA_API_KEY")

if GROQ_KEY:
    PROVIDER = "groq"
    MODEL = os.getenv("MODEL", "openai/gpt-oss-120b")
else:
    from ollama import Client

    PROVIDER = "ollama"
    MODEL = os.getenv("MODEL", "qwen3:4b")
    _host = os.getenv("OLLAMA_HOST", "https://ollama.com" if OLLAMA_KEY else "http://localhost:11434")
    _client = Client(host=_host, headers={"Authorization": f"Bearer {OLLAMA_KEY}"} if OLLAMA_KEY else None)
    IS_CLOUD = "ollama.com" in _host


# ---------------------------------------------------------------- Groq (OpenAI-compatible)
def _tool_schema(func):
    """Turn a Python function into an OpenAI tool schema (name, docstring, typed args)."""
    from ollama._utils import convert_function_to_tool

    schema = convert_function_to_tool(func).model_dump(exclude_none=True)
    sig = inspect.signature(func)
    schema["function"]["parameters"]["required"] = [
        n for n, p in sig.parameters.items() if p.default is inspect.Parameter.empty
    ]
    return schema


def _to_openai_messages(messages):
    out, pending_ids = [], []
    for m in messages:
        if isinstance(m, dict):
            role = m.get("role")
            if role == "tool":
                call_id = pending_ids.pop(0) if pending_ids else "call_0"
                out.append({"role": "tool", "tool_call_id": call_id, "content": str(m.get("content", ""))})
            else:
                out.append({"role": role, "content": m.get("content", "")})
        else:  # an assistant message object returned by chat()
            entry = {"role": "assistant", "content": m.content or ""}
            if m.tool_calls:
                entry["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": json.dumps(tc.function.arguments)},
                    }
                    for tc in m.tool_calls
                ]
                pending_ids = [tc.id for tc in m.tool_calls]
            out.append(entry)
    return out


# Groq free tier allows about 8,000 tokens per minute per request, so keep every request small.
TOKEN_BUDGET = int(os.getenv("TOKEN_BUDGET", "7000"))
MAX_OUTPUT = int(os.getenv("MAX_OUTPUT", "2500"))


def _est_tokens(messages):
    return sum(len(str(m.get("content") or "")) for m in messages) // 3 + 50 * len(messages)


def _shrink(messages, factor=0.7):
    """Cut the longest message so the request fits the free-tier limit."""
    i = max(range(len(messages)), key=lambda k: len(str(messages[k].get("content") or "")))
    text = str(messages[i].get("content") or "")
    messages[i]["content"] = text[: int(len(text) * factor)] + "\n...(shortened to fit the free limit)"


# Backup Groq models (free tier), used in order when the main one hits its daily limit
BACKUP_MODELS = ["openai/gpt-oss-20b", "qwen/qwen3-32b", "meta-llama/llama-4-scout-17b-16e-instruct",
                 "llama-3.3-70b-versatile", "llama-3.1-8b-instant"]


def _groq_chat(model, messages, tools=None, options=None, **_ignored):
    import time
    import requests

    msgs = _to_openai_messages(messages)
    while _est_tokens(msgs) > TOKEN_BUDGET - MAX_OUTPUT:
        _shrink(msgs)
    body = {"model": model, "messages": msgs, "max_completion_tokens": MAX_OUTPUT}
    if tools:
        body["tools"] = [_tool_schema(t) for t in tools]
    if options and "temperature" in options:
        body["temperature"] = options["temperature"]

    # When a model's DAILY free limit is used up, move on to the next model.
    models = [model] + [m for m in BACKUP_MODELS if m != model]
    for attempt in range(12):
        body["model"] = models[0]
        r = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {GROQ_KEY}"},
            json=body,
            timeout=120,
        )
        if r.status_code == 413:          # too large: cut and retry
            _shrink(msgs, 0.5)
            continue
        if r.status_code in (400, 404) and "model" in r.text and len(models) > 1 \
                and ("model_not_found" in r.text or "decommissioned" in r.text or "does not exist" in r.text):
            print(f"Groq model {models[0]} not available, switching to {models[1]}")
            models.pop(0)
            continue
        if r.status_code == 429 and ("per day" in r.text or "(RPD)" in r.text or "(TPD)" in r.text) \
                and len(models) > 1:      # daily limit: switch model
            print(f"Groq daily limit on {models[0]}, switching to {models[1]}")
            models.pop(0)
            continue
        if r.status_code == 429:          # per-minute limit: wait and retry
            wait = float(r.headers.get("retry-after", "10") or 10)
            time.sleep(min(max(wait, 2), 30))
            continue
        break
    if r.status_code != 200:
        raise RuntimeError(f"Groq error {r.status_code}: {r.text[:300]}")
    msg = r.json()["choices"][0]["message"]

    calls = []
    for tc in msg.get("tool_calls") or []:
        try:
            args = json.loads(tc["function"].get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {}
        calls.append(SimpleNamespace(id=tc["id"], function=SimpleNamespace(name=tc["function"]["name"], arguments=args)))

    message = SimpleNamespace(role="assistant", content=msg.get("content") or "", tool_calls=calls or None)
    return SimpleNamespace(message=message)


# ---------------------------------------------------------------- public entry point
def chat(**kwargs):
    kwargs.setdefault("model", MODEL)
    if PROVIDER == "groq":
        return _groq_chat(**kwargs)
    if IS_CLOUD:
        # Ollama Cloud models do not support structured outputs (format=json)
        kwargs.pop("format", None)
    return _client.chat(**kwargs)
