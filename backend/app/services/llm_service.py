import logging
import os
from functools import lru_cache

from dotenv import load_dotenv
from fastapi import HTTPException, status
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI

load_dotenv()

logger = logging.getLogger(__name__)

# Change the model from .env (LLM_MODEL) without touching the code.
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")


@lru_cache(maxsize=1)
def _get_llm() -> ChatGoogleGenerativeAI:
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "GOOGLE_API_KEY is not configured on the server.",
        )
    # Temperature is left at the default: Google advises against lowering it
    # for Gemini 3 models.
    return ChatGoogleGenerativeAI(
        model=LLM_MODEL,
        google_api_key=api_key,
        max_retries=2,
        timeout=60,
        vertexai=False,  # Gemini Developer API, not Vertex AI
    )


def _error_code(error: BaseException | None) -> int | None:
    while error is not None:
        code = getattr(error, "code", None)
        if isinstance(code, int):
            return code
        error = error.__cause__ or error.__context__
    return None


def _to_http_error(error: Exception) -> HTTPException:
    code = _error_code(error)
    message = str(error).lower()
    if code == 429 or "resource_exhausted" in message or "quota" in message:
        return HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Gemini rate limit or quota reached. Wait a minute and try again.",
        )
    if code in (400, 401, 403) and ("api key" in message or "permission" in message):
        return HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "Gemini rejected the API key. Check GOOGLE_API_KEY.",
        )
    if code == 404 or ("model" in message and "not found" in message):
        return HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "The Gemini model was not found. Check LLM_MODEL in .env.",
        )
    return HTTPException(
        status.HTTP_502_BAD_GATEWAY, "The language model returned an error."
    )


def generate_answer(system_prompt: str, user_prompt: str) -> str:
    llm = _get_llm()
    try:
        response = llm.invoke(
            [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
        )
    except Exception as error:
        logger.exception("Gemini generation failed")
        raise _to_http_error(error) from None

    # .text joins the text parts, whatever shape the model's reply has.
    answer = (response.text or "").strip()
    if not answer:
        logger.error("Gemini returned no text")
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "The language model returned no answer. It may have been blocked.",
        )
    return answer