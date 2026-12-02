from __future__ import annotations

import json
from dataclasses import astuple, dataclass, replace
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from typing import Any

from tabulate import tabulate

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config
from vi_text import normalize_text


@dataclass
class BenchmarkRow:
    agent_name: str
    agent_tokens_only: int
    prompt_tokens_processed: int
    recall_score: float
    response_quality: float
    memory_growth_bytes: int
    compactions: int


def load_conversations(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def coverage(answer, expected):
    text = normalize_text(answer).casefold()
    terms = {normalize_text(term).casefold() for term in expected if term.strip()}
    return sum(term in text for term in terms) / len(terms) if terms else 0.0


def recall_points(answer: str, expected: list[str]) -> float:
    ratio = coverage(answer, expected)
    return 1.0 if ratio == 1 else 0.5 if ratio > 0 else 0.0


def heuristic_quality(answer: str, expected: list[str]) -> float:
    ratio = coverage(answer, expected)
    return 4 * ratio + int(ratio > 0 and len(answer.split()) <= 60)


def run_agent_benchmark(agent_name: str, agent, conversations: list[dict[str, Any]], config) -> BenchmarkRow:
    users = {c["user_id"] for c in conversations}
    initial_bytes = sum(agent.memory_file_size(user) for user in users)
    threads, scores, quality = [], [], []
    for index, conv in enumerate(conversations):
        user = conv["user_id"]
        thread = f"training-{index}"
        threads.append(thread)
        for message in conv["turns"]:
            agent.reply(user, thread, message)
        for number, q in enumerate(conv["recall_questions"]):
            thread = f"recall-{index}-{number}"
            threads.append(thread)
            answer = agent.reply(user, thread, q["question"])["response"]
            scores.append(recall_points(answer, q["expected_contains"]))
            quality.append(heuristic_quality(answer, q["expected_contains"]))
    return BenchmarkRow(agent_name, sum(map(agent.token_usage, threads)), sum(map(agent.prompt_token_usage, threads)),
                        mean(scores) if scores else 0.0, mean(quality) if quality else 0.0,
                        sum(agent.memory_file_size(user) for user in users) - initial_bytes,
                        sum(map(agent.compaction_count, threads)))


def format_rows(rows: list[BenchmarkRow]) -> str:
    headers = ["Agent", "Agent tokens only", "Prompt tokens processed", "Cross-session recall",
               "Response quality", "Memory growth (bytes)", "Compactions"]
    return tabulate([astuple(row) for row in rows], headers=headers, tablefmt="github", floatfmt=".3f")


def main() -> None:
    config = load_config(Path(__file__).resolve().parents[2])
    for name, filename in (("Standard", "conversations.json"), ("Stress", "advanced_long_context.json")):
        conversations = load_conversations(config.data_dir / filename)
        rows = []
        for label, cls in (("Baseline", BaselineAgent), ("Advanced", AdvancedAgent)):
            with TemporaryDirectory() as folder:
                run_config = replace(config, state_dir=Path(folder))
                agent = cls(run_config, force_offline=True)
                rows.append(run_agent_benchmark(label, agent, conversations, run_config))
        print(f"{name}: {len(conversations)} conversations, {sum(len(c['turns']) for c in conversations)} training turns, "
              f"{sum(len(c['recall_questions']) for c in conversations)} recall questions")
        print(format_rows(rows), end="\n\n")


def live_demo() -> None:
    config = load_config()
    if not config.live_mode:
        raise SystemExit("Configure a live provider before running --live-demo.")
    print("Synthetic two-session demo |", config.model.provider, config.model.model_name)
    total_in = total_out = 0
    for cls in (BaselineAgent, AdvancedAgent):
        for offline in (True, False):
            with TemporaryDirectory() as folder:
                isolated = replace(config, state_dir=Path(folder))
                for thread, message in (("teach", "Mình tên là Hải Miên."), ("ask", "Mình tên gì?")):
                    agent = cls(isolated, force_offline=offline)
                    if not offline and config.model.provider == "openai":
                        agent.langchain_agent = agent.langchain_agent.bind(max_completion_tokens=96)
                    result = agent.reply("synthetic-person", thread, message)
                    usage = result.get("usage") or {}
                    total_in += usage.get("input_tokens", 0)
                    total_out += usage.get("output_tokens", 0)
                    print(cls.__name__, result["mode"], thread, result["response"],
                          "| provider tokens", usage.get("input_tokens", 0), usage.get("output_tokens", 0))
    print("Provider total (input, output):", total_in, total_out)
    if config.model.provider == "openai" and config.model.model_name == "gpt-4o-mini":
        print(f"Estimated USD at 0.15/0.60 per million tokens: {(0.15 * total_in + 0.60 * total_out) / 1e6:.6f}")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-demo", action="store_true")
    args = parser.parse_args()
    if args.live_demo:
        live_demo()
    else:
        main()
