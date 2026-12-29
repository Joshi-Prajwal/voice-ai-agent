"""Keep automated tests off Google and LangSmith."""

import os

import pytest
from google.genai.models import AsyncModels, Models


os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"


@pytest.fixture(autouse=True)
def block_google(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Tests must use a fake Gemini model or embeddings.")

    for models in (Models, AsyncModels):
        monkeypatch.setattr(models, "generate_content", forbidden)
        monkeypatch.setattr(models, "generate_content_stream", forbidden)
        monkeypatch.setattr(models, "embed_content", forbidden)
