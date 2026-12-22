"""Settings, read from environment variables."""
import os
from pathlib import Path

ROOT = Path(__file__).parent.parent
DOCUMENTS = ROOT / "documents"
UPLOADS = Path(os.getenv("UPLOADS", str(ROOT / "uploads")))
MODEL_CACHE = os.getenv("MODEL_CACHE", str(ROOT / ".models"))

# Leave empty to run Qdrant inside this process, with nothing to install.
QDRANT_URL = os.getenv("QDRANT_URL", "")

# Leave empty to use only the free local models.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_CHAT_MODEL = os.getenv("GEMINI_CHAT_MODEL", "gemini-3.5-flash-lite")
GEMINI_EMBEDDING_MODEL = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-2")

CHUNK_SIZE = 60
CHUNK_OVERLAP = 15
TOP_K = 5
CANDIDATES = 20

# Limits for the reranker score of the best passage, chosen with evaluation/refusal.py.
# Below the first, the assistant says it doesn't know. Between the two, the free mode says that
# it isn't sure. Gemini reads the passages and decides for itself.
MIN_SCORE = -8.0
SURE_SCORE = -4.0
