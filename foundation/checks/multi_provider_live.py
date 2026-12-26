"""One Gemini and one OpenRouter request; Groq quota simulated. No secrets in output."""
import os
import re
import secrets
import tempfile
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from foundation.api import build_app
from foundation.core import Router, Usage
from foundation.providers import cloud_provider
from foundation.state import State

MODELS = {"gemini": "gemini-3.8-flash", "openrouter": "google/gemma-4-26b-a4b-it:free"}
PROMPT = "ענה במשפט קצר בעברית הכולל את התוצאה בספרות: כמה זה 17 כפול 24?"


def check(ok, msg):
    if not ok:
        raise SystemExit(msg)


def diagnostics(response):
    host = response.request.url.host
    provider = {"generativelanguage.googleapis.com": "gemini", "openrouter.ai": "openrouter"}.get(host)
    if provider is None:
        raise RuntimeError("Unexpected provider destination")
    response.read()
    print(provider, "upstream HTTP:", response.status_code)
    try:
        body = response.json()
        if response.status_code >= 400:
            error = body.get("error", {})
            code = error.get("status", "")
            if code in {"INVALID_ARGUMENT", "PERMISSION_DENIED", "NOT_FOUND", "RESOURCE_EXHAUSTED", "UNAVAILABLE", "INTERNAL", "UNAUTHENTICATED", "FAILED_PRECONDITION"}:
                print(provider, "upstream error category:", code)
        elif provider == "gemini" and body.get("candidates"):
            candidate = body["candidates"][0]
            print("gemini response has visible text:", any(bool(p.get("text")) and not p.get("thought") for p in candidate.get("content", {}).get("parts", [])))
            reason = candidate.get("finishReason", "")
            if reason in {"STOP", "MAX_TOKENS", "SAFETY", "RECITATION", "OTHER"}:
                print("gemini finish reason:", reason)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        print(provider, "upstream diagnostics unavailable")


def main():
    for provider in MODELS:
        prefix = provider.upper()
        check(os.environ.get(prefix + "_FREE_ONLY_CONFIRMED") == "yes", f"STOP: {provider} free-only plan not confirmed.")
        check(bool(os.environ.get(prefix + "_API_KEY")), f"STOP: {provider} key missing.")
    with tempfile.TemporaryDirectory() as tmp, httpx.Client(timeout=12, trust_env=False, follow_redirects=False, event_hooks={"response": [diagnostics]}) as http:
        path = Path(tmp) / "smoke.sqlite3"
        groq = cloud_provider("groq", "openai/gpt-oss-120b", "not-a-live-key", 1, True, http)
        providers = [groq] + [cloud_provider(p, m, os.environ[p.upper() + "_API_KEY"], 1, True, http) for p, m in MODELS.items()]
        router = Router(providers, Usage(path))
        attempt = router.usage.reserve(groq)
        check(attempt is not None, "Groq simulation failed.")
        router.usage.finish(attempt, "failed", 0)
        token = secrets.token_urlsafe(32)
        quality = {}
        with TestClient(build_app(router, token, state=State(path))) as client:
            headers = {"Authorization": "Bearer " + token}
            for _ in range(2):
                result = client.post("/v1/chat", headers=headers, json={"text": PROMPT, "use_memory": False})
                if result.status_code != 200:
                    print("Atlas returned HTTP", result.status_code)
                    continue
                answer = result.json()
                name = answer.get("provider")
                check(name in MODELS and answer.get("simulated") is False, "Unexpected provider.")
                content = answer.get("text", "")
                hebrew = bool(re.search(r"[א-ת]", content))
                arithmetic = bool(re.search(r"(?<!\d)408(?!\d)|ארבע מאות ושמונה|ארבע מאות שמונה", content))
                quality[name] = hebrew and arithmetic
                print(name, "PASS: real response. Hebrew:", hebrew, "Expected arithmetic:", arithmetic)
            rows = router.usage.today()
            for row in rows:
                print("Usage:", row["provider"], row["status"], "count:", row["count"], "model:", row["model"], "latency ms:", row["average_ms"], "input:", row["input_tokens"], "output:", row["output_tokens"])
            check(all(r["count"] == 1 for r in rows) and len(rows) == 3, "Unexpected usage counts.")
            capped = client.post("/v1/chat", headers=headers, json={"text": PROMPT, "use_memory": False})
            check(capped.status_code == 503 and router.usage.today() == rows, "Local caps failed.")
            print("PASS: all exhausted local caps enforced.")
            check(quality.get("openrouter") is True and quality.get("gemini") is True,
                  "One or more providers failed quality/connectivity checks.")
            print("PASS: all provider fallback and Hebrew checks.")


if __name__ == "__main__":
    main()
