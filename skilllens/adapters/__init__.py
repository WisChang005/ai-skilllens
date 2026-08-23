from .antigravity import AntigravityAdapter
from .claude import ClaudeAdapter
from .codex import CodexAdapter

ADAPTERS = {
    "codex": CodexAdapter(),
    "claude": ClaudeAdapter(),
    "antigravity": AntigravityAdapter(),
}


def adapter_for(agent: str):
    return ADAPTERS[agent]
