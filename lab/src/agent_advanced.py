from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from agent_baseline import SYSTEM, prompt_size
from config import LabConfig, load_config
from memory_store import CompactMemoryManager, UserProfileStore, estimate_tokens, offline_answer, read_facts
from model_provider import build_chat_model, message_text


@dataclass
class AgentContext:
    user_id: str
    memory_path: str


class AdvancedAgent:
    """Keep active facts on disk and a bounded conversational context in RAM."""
    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.profile_store = UserProfileStore(self.config.state_dir / "profiles")
        self.compact_memory = CompactMemoryManager(self.config.compact_threshold_tokens, self.config.compact_keep_messages)
        self.thread_tokens = Counter()
        self.thread_prompt_tokens = Counter()
        self.weak_ttl_turns = 6
        self.langchain_agent = self._maybe_build_langchain_agent() if self.config.live_mode and not force_offline else None

    def _prompt(self, user_id, thread_id):
        profile = self.profile_store.read_text(user_id).partition("<!-- tentative-turns ")[0].rstrip()
        ctx = self.compact_memory.context((user_id, thread_id))
        prompt = [{"role": "system", "content": SYSTEM}]
        for label, value in (("Hồ sơ", profile), ("Tóm tắt", ctx["summary"])):
            if value:
                prompt.append({"role": "user", "content": f"{label}:\n{value}"})
        return [*prompt, *ctx["messages"]]

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        return self._turn(user_id, thread_id, message, self.langchain_agent)

    def _turn(self, user_id, thread_id, message, model):
        self.profile_store.update(user_id, message, self.config.confidence_threshold, self.weak_ttl_turns)
        key = (user_id, thread_id)
        self.compact_memory.append(key, "user", message)
        prompt = self._prompt(user_id, thread_id)
        if model is None:
            answer = self._offline_response(user_id, thread_id, message)
        else:
            reply = model.invoke(prompt)
            answer = message_text(reply)
        used = prompt_size(prompt)
        self.compact_memory.append(key, "assistant", answer)
        self.thread_tokens[thread_id] += estimate_tokens(message) + estimate_tokens(answer)
        self.thread_prompt_tokens[thread_id] += used
        return {"response": answer, "prompt_tokens": used, "mode": "offline" if model is None else "live",
                "usage": getattr(reply, "usage_metadata", None) if model is not None else None}

    def _reply_offline(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        return self._turn(user_id, thread_id, message, None)

    def _estimate_prompt_context_tokens(self, user_id: str, thread_id: str) -> int:
        return prompt_size(self._prompt(user_id, thread_id))

    def _offline_response(self, user_id: str, thread_id: str, message: str) -> str:
        ctx = self.compact_memory.context((user_id, thread_id))
        if "vừa nói gì" in message.casefold():
            recent = [m["content"] for m in ctx["messages"][:-1] if m["role"] == "user"]
            return recent[-1] if recent else (ctx["summary"] or "Chưa có lượt trước.")
        return offline_answer(message, read_facts(self.profile_store.read_text(user_id)))

    def token_usage(self, thread_id: str) -> int:
        return self.thread_tokens[thread_id]

    def prompt_token_usage(self, thread_id: str) -> int:
        return self.thread_prompt_tokens[thread_id]

    def memory_file_size(self, user_id: str) -> int:
        return self.profile_store.file_size(user_id)

    def compaction_count(self, thread_id: str) -> int:
        return sum(self.compact_memory.compaction_count(key) for key in self.compact_memory.state if key[1] == thread_id)

    def _maybe_build_langchain_agent(self):
        return build_chat_model(self.config.model)
