"""Gemini model factories for structured answers and retrieval."""

import os
from pathlib import Path

from dotenv import load_dotenv
from google.genai.types import Content, EmbedContentConfig, HttpOptions, HttpRetryOptions, Part
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings


_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
_TIMEOUT_SECONDS = 20
_MAX_ATTEMPTS = 3  # The Google SDK counts the initial request as one attempt.


class _SimulatedChatModel(BaseChatModel):
    attempts: int = _MAX_ATTEMPTS

    @property
    def _llm_type(self) -> str:
        return "gemini-simulated-failure"

    def bind_tools(self, tools, **kwargs):
        # Let structured-output setup succeed so the model run itself is traced as an error.
        return self

    def with_structured_output(self, schema, **kwargs):
        return super().with_structured_output(schema, **kwargs).with_retry(
            retry_if_exception_type=(RuntimeError,), wait_exponential_jitter=False, stop_after_attempt=self.attempts,
        )

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        raise RuntimeError("Gemini chat failure simulated by SIMULATE_LLM_FAILURE.")


def _chat_model(max_attempts: int = _MAX_ATTEMPTS) -> BaseChatModel:
    load_dotenv(_ENV_FILE)
    if os.getenv("SIMULATE_LLM_FAILURE", "").strip().lower() == "true":
        return _SimulatedChatModel(attempts=max_attempts)
    return ChatGoogleGenerativeAI(
        model=os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite",
        vertexai=False,
        temperature=0,
        timeout=_TIMEOUT_SECONDS,
        max_retries=max_attempts,
    )


def get_chat_model() -> BaseChatModel:
    return _chat_model()


class _RetrievalEmbeddings(Embeddings):
    def __init__(self, model: GoogleGenerativeAIEmbeddings, max_attempts: int) -> None:
        self._model = model
        self._uses_prompt = model.model.removeprefix("models/").startswith("gemini-embedding-2")
        self._http_options = HttpOptions(
            timeout=_TIMEOUT_SECONDS * 1000, retry_options=HttpRetryOptions(attempts=max_attempts),
        )

    def _embed(self, texts: list[str], task_type: str | None) -> list[list[float]]:
        if not texts:
            return []
        # Separate Content objects keep Embedding 2 from combining inputs into one vector.
        reply = self._model.client.models.embed_content(
            model=self._model.model,
            contents=[Content(parts=[Part(text=text)]) for text in texts],
            config=EmbedContentConfig(task_type=task_type, http_options=self._http_options),
        )
        vectors = [item.values for item in reply.embeddings or []]
        if len(vectors) != len(texts) or any(not vector for vector in vectors):
            raise ValueError("Gemini did not return one embedding per input.")
        return vectors

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not self._uses_prompt:
            return self._embed(texts, "RETRIEVAL_DOCUMENT")
        formatted = []
        for text in texts:
            if text.startswith("## "):
                heading, _, body = text[3:].partition("\n")
                formatted.append(f"title: {heading} | text: {body.strip()}")
            else:
                formatted.append(f"title: none | text: {text}")
        return self._embed(formatted, None)

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        if not self._uses_prompt:
            return self._embed(texts, "RETRIEVAL_QUERY")
        return self._embed([f"task: question answering | query: {text}" for text in texts], None)

    def embed_query(self, text: str) -> list[float]:
        return self.embed_queries([text])[0]


def _embeddings(max_attempts: int = _MAX_ATTEMPTS) -> _RetrievalEmbeddings:
    load_dotenv(_ENV_FILE)
    model = GoogleGenerativeAIEmbeddings(
        model=os.getenv("GEMINI_EMBEDDING_MODEL") or "gemini-embedding-2", vertexai=False,
    )
    return _RetrievalEmbeddings(model, max_attempts)


def get_embeddings() -> Embeddings:
    return _embeddings()
