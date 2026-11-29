"""Configuration, loaded from the repo-root .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

# order_agent/config.py -> order-agent-langchain/ -> repo root
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

TEMPORAL_ADDRESS = os.getenv("TEMPORAL_ADDRESS", "localhost:7233")
TEMPORAL_NAMESPACE = os.getenv("TEMPORAL_NAMESPACE", "default")

# LiteLLM proxy, via its OpenAI-compatible endpoint.
GOOGLE_GEMINI_BASE_URL = os.getenv("GOOGLE_GEMINI_BASE_URL", "http://localhost:4000")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
