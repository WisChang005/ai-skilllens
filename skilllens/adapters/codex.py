from .base import JsonHistoryAdapter


class CodexAdapter(JsonHistoryAdapter):
    agent = "codex"
    history_names = ("history.jsonl",)
    timestamp_names = ("ts", "timestamp")
    text_names = ("text",)
