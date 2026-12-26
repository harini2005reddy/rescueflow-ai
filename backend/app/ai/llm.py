
from langchain_openai import ChatOpenAI

from backend.app.core.config import settings


def get_llm() -> ChatOpenAI:
    """
    Create and return the configured LLM client.

    Uses Groq's OpenAI-compatible API.
    """
    if not settings.LLM_API_KEY:
        raise ValueError("LLM API key is not configured.")

    return ChatOpenAI(
        model=settings.LLM_MODEL,
        api_key=settings.LLM_API_KEY,
        base_url=settings.LLM_BASE_URL,
        temperature=0,
        max_retries=2,
        timeout=30,
    )


llm = get_llm()
