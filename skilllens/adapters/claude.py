from .base import JsonHistoryAdapter


class ClaudeAdapter(JsonHistoryAdapter):
    agent = "claude"
    history_names = ("history.jsonl",)
    timestamp_names = ("timestamp", "ts")
    text_names = ("display", "text")
