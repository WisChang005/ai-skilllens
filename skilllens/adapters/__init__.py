from .antigravity import AntigravityAdapter
from .claude import ClaudeAdapter
from .codex import CodexAdapter
from .opencode import OpenCodeAdapter

ADAPTERS = {
    "codex": CodexAdapter(),
    "claude": ClaudeAdapter(),
    "antigravity": AntigravityAdapter(),
    "opencode": OpenCodeAdapter(),
}


def adapter_for(agent: str):
    return ADAPTERS[agent]
