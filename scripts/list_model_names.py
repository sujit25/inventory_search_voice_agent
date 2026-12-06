"""List the models your key can use with the Live API. Use one of these names in GEMINI_LIVE_MODEL."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent.parent / ".env")
from google import genai

client = genai.Client()  # keep a reference: a temporary client gets closed before the call runs
found = []
for m in client.models.list():
    # AI Studio reports supported_actions; Vertex does not, so fall back to the name.
    if "bidiGenerateContent" in (m.supported_actions or []) or "live" in m.name.lower():
        found.append(m.name)
print("\n".join(found) or "No Live-capable models returned. Check the key or Vertex project and region.")
