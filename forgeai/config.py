"""Runtime settings, read from environment variables with sane local defaults."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = ROOT / "prompts"


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass
class Settings:
    # "ollama" (local, default) or "openai" (any OpenAI-compatible endpoint, e.g. Groq / vLLM / LM Studio)
    provider: str = field(default_factory=lambda: _env("FORGE_PROVIDER", "ollama"))
    base_url: str = field(default_factory=lambda: _env("FORGE_BASE_URL", "http://localhost:11434"))
    api_key: str = field(default_factory=lambda: _env("FORGE_API_KEY", ""))
    model: str = field(default_factory=lambda: _env("FORGE_MODEL", "qwen2.5:3b"))
    # The judge may use a different model to reduce self-preference. Defaults to the same one.
    judge_model: str = field(default_factory=lambda: _env("FORGE_JUDGE_MODEL", ""))
    num_ctx: int = field(default_factory=lambda: int(_env("FORGE_NUM_CTX", "8192")))
    seed: int = field(default_factory=lambda: int(_env("FORGE_SEED", "7")))
    timeout_s: float = field(default_factory=lambda: float(_env("FORGE_TIMEOUT", "180")))
    cache_dir: Path = field(default_factory=lambda: Path(_env("FORGE_CACHE", str(ROOT / ".cache" / "llm"))))
    use_cache: bool = field(default_factory=lambda: _env("FORGE_CACHE_OFF", "0") != "1")

    # Factory budget (stretch goal: budget enforcement)
    max_tokens: int = field(default_factory=lambda: int(_env("FORGE_MAX_TOKENS", "2500000")))
    max_minutes: float = field(default_factory=lambda: float(_env("FORGE_MAX_MINUTES", "120")))
    max_iterations: int = 3
    min_gain: float = 0.02  # stop the loop if an iteration improves the dev score by less than this

    @property
    def judge(self) -> str:
        return self.judge_model or self.model


def load_prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")
