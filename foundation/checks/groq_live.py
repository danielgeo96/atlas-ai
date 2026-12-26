"""One-shot private integration check; never log credentials or provider bodies."""
import os
import re
import secrets
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from foundation.api import build_app
from foundation.core import Router, Usage
from foundation.providers import configured_providers
from foundation.state import State


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def main():
    key = os.environ.get("GROQ_API_KEY", "")
    check(os.environ.get("GROQ_FREE_ONLY_CONFIRMED") == "yes",
          "STOP: free-only plan has not been confirmed.")
    check(bool(key), "STOP: GROQ_API_KEY secret missing.")
    env = {
        "ATLAS_LIVE_PROVIDERS": "groq",
        "GROQ_API_KEY": key,
        "GROQ_FREE_ONLY_CONFIRMED": "yes",
        "GROQ_MODEL": os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b"),
        "GROQ_DAILY_LIMIT": "1",
    }
    # Explicit config and temporary local data: no real home, memory, or other providers.
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "smoke.sqlite3"
        router = Router(configured_providers(env), Usage(path))
        token = secrets.token_urlsafe(32)
        with TestClient(build_app(router, token, state=State(path))) as client:
            headers = {"Authorization": "Bearer " + token}
            status = client.get("/v1/status", headers=headers).json()
            check(status["mode"] == "live" and status["home_simulated"],
                  "STOP: unexpected runtime configuration.")
            result = client.post("/v1/chat", headers=headers,
                json={"text": "ענה במשפט קצר בעברית הכולל את התוצאה בספרות: כמה זה 17 כפול 24?", "use_memory": False})
            check(result.status_code == 200,
                  f"Groq integration failed (Atlas HTTP {result.status_code}).")
            answer = result.json()
            check(answer.get("provider") == "groq" and answer.get("simulated") is False,
                  "Unexpected provider or simulated response.")
            rows = router.usage.today()
            check(len(rows) == 1 and rows[0]["status"] == "success" and rows[0]["count"] == 1,
                  "Usage accounting check failed.")
            # Log only non-sensitive metadata: do not log model text or request headers.
            print("PASS: live Groq response and usage tracking.")
            print("Model:", rows[0]["model"], "Latency ms:", rows[0]["average_ms"],
                  "Input tokens:", rows[0]["input_tokens"], "Output tokens:", rows[0]["output_tokens"])
            capped = client.post("/v1/chat", headers=headers,
                json={"text": "למה השמיים כחולים?", "use_memory": False})
            check(capped.status_code == 503 and router.usage.today() == rows,
                  "Daily cap check failed.")
            print("PASS: second provider request blocked by local cap.")
            content = answer.get("text", "")
            hebrew = bool(re.search(r"[א-ת]", content))
            arithmetic = bool(re.search(r"(?<!\d)408(?!\d)|ארבע מאות ושמונה|ארבע מאות שמונה", content))
            print("Hebrew text:", hebrew, "Expected arithmetic answer:", arithmetic)
            check(hebrew and arithmetic, "Hebrew/arithmetic smoke check failed.")
            print("PASS: Hebrew and arithmetic smoke check.")


if __name__ == "__main__":
    main()
