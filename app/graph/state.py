"""State shared by the calling graph and later call stages."""

from app.schemas import CallState


class GraphState(CallState):
    thread_id: str
    last_input: dict | None
