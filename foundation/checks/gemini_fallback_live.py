"""One real Gemini call after simulating an exhausted Groq budget."""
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


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def main():
    key = os.environ.get("GEMINI_API_KEY", "")
    check(os.environ.get("GEMINI_FREE_ONLY_CONFIRMED") == "yes",
          "STOP: Gemini free-only plan has not been confirmed.")
    check(bool(key), "STOP: GEMINI_API_KEY secret missing.")
    env = {
        "ATLAS_LIVE_PROVIDERS": "groq,gemini",
        # Groq is intentionally exhausted locally: never send this placeholder.
        "GROQ_API_KEY": "not-a-live-key",
        "GROQ_FREE_ONLY_CONFIRMED": "yes",
        "GROQ_MODEL": "openai/gpt-oss-120b",
        "GROQ_DAILY_LIMIT": "1",
        "GEMINI_API_KEY": key,
        "GEMINI_FREE_ONLY_CONFIRMED": "yes",
        "GEMINI_MODEL": "gemini-3.8-flash",
        "GEMINI_DAILY_LIMIT": "1",
    }
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "smoke.sqlite3"
        router = Router(configured_providers(env), Usage(path))
        groq, gemini = router.providers
        attempt = router.usage.reserve(groq)
        check(attempt is not None, "Could not reserve simulated Groq budget.")
        router.usage.finish(attempt, "failed", 0)
        token = secrets.token_urlsafe(32)
        with TestClient(build_app(router, token, state=State(path))) as client:
            headers = {"Authorization": "Bearer " + token}
            status = client.get("/v1/status", headers=headers).json()
            check(status["mode"] == "live" and status["home_simulated"],
                  "STOP: unexpected runtime configuration.")
            result = client.post("/v1/chat", headers=headers,
                json={"text": "ענה במשפט קצר בעברית הכולל את התוצאה בספרות: כמה זה 17 כפול 24?", "use_memory": False})
            check(result.status_code == 200,
                  f"Gemini integration failed (Atlas HTTP {result.status_code}).")
            answer = result.json()
            check(answer.get("provider") == "gemini" and answer.get("simulated") is False,
                  "Unexpected provider or simulated response.")
            rows = router.usage.today()
            gemini_rows = [r for r in rows if r["provider"] == "gemini"]
            groq_rows = [r for r in rows if r["provider"] == "groq"]
            check(len(gemini_rows) == 1 and gemini_rows[0]["status"] == "success" and gemini_rows[0]["count"] == 1,
                  "Gemini usage tracking failed.")
            check(len(groq_rows) == 1 and groq_rows[0]["count"] == 1 and groq_rows[0]["status"] == "failed",
                  "Groq cap was bypassed.")
            print("PASS: live Gemini response after simulated Groq exhaustion.")
            row = gemini_rows[0]
            print("Model:", row["model"], "Latency ms:", row["average_ms"],
                  "Input tokens:", row["input_tokens"], "Output tokens:", row["output_tokens"])
            capped = client.post("/v1/chat", headers=headers,
                json={"text": "למה השמיים כחולים?", "use_memory": False})
            check(capped.status_code == 503 and router.usage.today() == rows,
                  "Budget cap check failed.")
            print("PASS: blocked when both local caps were exhausted.")
            content = answer.get("text", "")
            hebrew = bool(re.search(r"[א-ת]", content))
            arithmetic = bool(re.search(r"(?<!\d)408(?!\d)|ארבע מאות ושמונה|ארבע מאות שמונה", content))
            print("Hebrew text:", hebrew, "Expected arithmetic answer:", arithmetic)
            check(hebrew and arithmetic, "Hebrew/arithmetic smoke check failed.")
            print("PASS: Hebrew and arithmetic smoke check.")


if __name__ == "__main__":
    main()
