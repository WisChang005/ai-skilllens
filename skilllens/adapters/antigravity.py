from .base import JsonHistoryAdapter


class AntigravityAdapter(JsonHistoryAdapter):
    agent = "antigravity"
    history_names = ("history.jsonl", "history.json")
    timestamp_names = ("timestamp", "ts", "created_at")
    text_names = ("text", "display", "command")
