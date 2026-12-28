"""One real STT call with synthetic Hebrew only; no personal recordings."""
import os
import re
import secrets
import subprocess
import tempfile
import wave
from pathlib import Path

from fastapi.testclient import TestClient
from foundation.api import build_app
from foundation.core import demo_router
from foundation.state import State
from foundation.voice import Voice

PHRASE = "תוסיף משימה לקנות חלב"


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def main():
    key = os.environ.get("GROQ_API_KEY", "")
    check(os.environ.get("GROQ_FREE_ONLY_CONFIRMED") == "yes", "STOP: free plan not confirmed.")
    check(bool(key), "STOP: missing secret.")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        clip = path / "synthetic.wav"
        voices = subprocess.check_output(["espeak-ng", "--voices=he"], text=True)
        check(bool(re.search(r"\bhe\b", voices)), "No Hebrew fixture voice on runner.")
        subprocess.run(["espeak-ng", "-v", "he", "-s", "135", "-w", str(clip), PHRASE], check=True)
        with wave.open(str(clip)) as wav:
            seconds = wav.getnframes() / wav.getframerate()
        check(0.5 <= seconds <= 15 and clip.stat().st_size <= 2_000_000, "Invalid synthetic fixture.")
        print("Fixture: synthetic Hebrew speech, seconds:", round(seconds, 2))
        db = path / "state.sqlite3"
        state = State(db)
        router = demo_router(db)
        voice = Voice(state, router.usage, {"GROQ_API_KEY": key, "GROQ_FREE_ONLY_CONFIRMED": "yes"})
        token = secrets.token_urlsafe(32)
        with TestClient(build_app(router, token, state=state, voice=voice)) as client:
            headers = {"Authorization": "Bearer " + token}
            result = client.post("/v1/voice/transcribe", headers={**headers, "Content-Type":"audio/wav"}, content=clip.read_bytes())
            check(result.status_code == 200, f"Whisper failed (Atlas HTTP {result.status_code}).")
            transcript = result.json().get("text", "")
            usage = router.usage.today()
            check(len(usage) == 1 and usage[0]["provider"] == "groq-whisper" and usage[0]["status"] == "success" and usage[0]["count"] == 1, "STT accounting failed.")
            print("PASS: live Whisper transcription and usage tracking. Latency ms:", usage[0]["average_ms"])
            words = re.findall(r"[א-ת]+", transcript)
            expected = PHRASE.split()
            hits = sum(word in words for word in expected)
            print("Recognized expected words:", hits, "/", len(expected))
            # Only synthetic test text was uploaded. No transcript is logged.
            task = client.post("/v1/chat", headers=headers, json={"text": transcript, "use_memory": False})
            handled_locally = task.status_code == 200 and task.json().get("provider") == "local"
            tasks = state.tasks()
            created = handled_locally and any(t["text"].rstrip(".!?") == "לקנות חלב" for t in tasks)
            print("Local task created from transcription:", created)
            check(hits >= 3, "Synthetic Hebrew recognition quality check failed.")
            check(created, "Recognized phrase did not create the expected local task.")
            print("PASS: synthetic Hebrew voice-to-local-task flow.")


if __name__ == "__main__":
    main()
