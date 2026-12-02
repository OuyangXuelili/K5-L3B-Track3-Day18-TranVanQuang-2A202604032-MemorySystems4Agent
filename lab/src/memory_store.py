from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from vi_text import find_known_locations, normalize_text, split_sentences

PROFILE_FIELDS = {
    "name": "Tên", "location": "Nơi ở hiện tại", "profession": "Nghề nghiệp hiện tại",
    "response_style": "Style trả lời mong muốn", "interests": "Mối quan tâm kỹ thuật",
    "favorite_drink": "Đồ uống yêu thích", "favorite_food": "Món ăn yêu thích", "pet": "Thú cưng",
}
ASK = {
    "name": r"\btên\b|\blà ai\b", "location": r"nơi ở|ở đâu|đang sống|sống ở|còn ở",
    "profession": r"nghề|công việc|làm gì", "response_style": r"style|phong cách|kiểu trả lời|cách trả lời",
    "interests": r"quan tâm|sở thích|hứng thú", "favorite_drink": r"đồ uống|uống gì|thức uống",
    "favorite_food": r"món ăn|ăn gì|món ruột", "pet": r"thú cưng|nuôi|vật nuôi",
}
SUBJECT = r"(?:mình|tôi|tớ|em)"
PATTERNS = {
    "name": rf"(?:\b{SUBJECT}\s+tên(?:\s+là)?|\btên\s+(?:của\s+)?{SUBJECT}\s+là)\s+",
    "location": rf"(?:\b{SUBJECT}\s+(?:(?:vẫn|đang|hiện|mới)\s+)*(?:(?:sống|sinh sống|cư trú)\s+(?:ở|tại)|ở)|(?:chuyển (?:sang|đến|về) (?:sống )?(?:ở )?|hiện ở)\s*)\s*",
    "profession": rf"(?:\b{SUBJECT}\s+(?:vẫn |đang )*làm(?: nghề)?|\bvà đang làm|\bnghề(?: nghiệp)?(?: hiện tại| của (?:tôi|mình)| thì| vẫn)* là)\s+",
    "response_style": r"(?:muốn (?:bạn |style |câu )?trả lời|hãy trả lời|muốn style trả lời|phong cách trả lời (?:là|của tôi là))\s+",
    "interests": rf"\b{SUBJECT}\s+(?:vẫn |đang )?(?:thích|quan tâm(?: nhiều)? (?:đến|tới)|hứng thú với)\s+",
    "favorite_drink": r"(?:đồ uống|thức uống)(?: yêu thích| ưa thích| ưa chuộng)(?: của \w+)? là\s+",
    "favorite_food": r"(?:món ăn yêu thích|món ruột)(?: của \w+)? là\s+",
    "pet": rf"\b{SUBJECT} nuôi\s+",
}
QUESTION = re.compile(r"nhắc lại|nhớ lại|tóm tắt.{0,15}(?:mình|tôi)|cho (?:tôi|mình) biết|(?:tên|nghề) gì|ở đâu", re.I)
HEDGE = re.compile(r"\b(?:có lẽ|hình như|có thể|có vẻ|chưa chắc)\b", re.I)
CUT = re.compile(r"\s+(?:chứ không|dù trước|nhưng|để |cho (?:một |nhóm |startup|công ty)|trong giai đoạn|vài tháng|nhé\b|khi nói về|và (?:đang |mình |tôi ))", re.I)


def estimate_tokens(text: str) -> int:
    return (len(text.strip()) + 3) // 4


def candidates(message: str) -> dict[str, tuple[str, float]]:
    result = {}
    for sentence in split_sentences(message):
        if "?" in sentence or QUESTION.search(sentence):
            continue
        clauses = [c.strip() for c in re.split(r"[,;:]|\bnhưng\b", sentence, flags=re.I) if c.strip()]
        for index, clause in enumerate(clauses):
            # "Mình ở Huế, nói đùa thôi" withdraws the immediately preceding claim.
            following = clauses[index + 1] if index + 1 < len(clauses) else ""
            if re.match(r"(?:(?:đó|đấy|mình|tôi)\s+)?(?:chỉ\s+)?(?:là\s+)?(?:câu đùa|nói đùa|đùa thôi)\b", following, re.I):
                continue
            # The contrast after "chứ không ..." negates the old value only.
            clause = re.split(r"\s+chứ\s+không\b", clause, maxsplit=1, flags=re.I)[0]
            if re.search(r"\b(?:nếu|giả sử|ví dụ cũ|nói đùa|câu đùa|đi họp|không còn|không sống|lúc đầu|trước đây|hồi trước)\b", clause, re.I):
                continue
            confidence = 0.5 if HEDGE.search(clause) else 0.95
            clean = HEDGE.sub("", clause)
            for key, pattern in PATTERNS.items():
                m = re.search(pattern, clean, re.I)
                if not m:
                    continue
                value = CUT.split(clean[m.end():], maxsplit=1)[0].strip(" .,;:!")
                if key == "profession" and re.match(r"(?:việc (?:ở|từ|tại)|sạch|thêm|bài|gì)\b", value, re.I):
                    continue
                if key == "location":
                    if re.search(r"\b(?:đi công tác|công tác ngắn ngày|đi du lịch|đi chơi|ghé thăm)\b", clause, re.I):
                        continue
                    known = find_known_locations(value)
                    if m.group().strip().casefold() in {"chuyển sang", "chuyển về", "chuyển đến"} and not known:
                        # A bare "chuyển sang" can describe a new profession as well as a move.
                        continue
                    if known and known[0][1] == 0:
                        value = known[0][0]
                if key in {"interests", "response_style"}:
                    # Continue a list across commas, stopping at a new claim or qualification.
                    for part in clauses[index + 1:]:
                        if re.search(r"\b(?:mình|tôi|tớ|em|nếu|giả sử|đùa|nghề|đồ uống|món ăn|tuy nhiên)\b", part, re.I):
                            break
                        value += ", " + CUT.split(part, maxsplit=1)[0].strip(" .,!;")
                if key == "interests":
                    if re.match(r"(?:cách (?:giải thích|trình bày)|kiểu trả lời)", value, re.I):
                        key = "response_style"
                if 0 < len(value) <= 150:
                    result[key] = (value, confidence)
        # Elliptical corrections inherit the subject and the type of the revoked fact.
        m = re.search(r"\bkhông còn làm\b.*?[,;]\s*(?:giờ|nay|hiện tại)\s+(?:mình |tôi )?chuyển (?:sang|qua)\s+([^.!?,;]+)", sentence, re.I)
        if m and not re.search(r"đùa|giả sử", sentence, re.I):
            result["profession"] = (m[1].strip(), 0.95)
    return result


def extract_profile_updates(message: str) -> dict[str, str]:
    return {key: value for key, (value, confidence) in candidates(message).items() if confidence >= 0.7}


def render_facts(facts: dict[str, str]) -> str:
    return "\n".join(f"- {label}: {facts[key]}" for key, label in PROFILE_FIELDS.items() if key in facts)


def read_facts(text: str) -> dict[str, str]:
    labels = {label: key for key, label in PROFILE_FIELDS.items()}
    found = {}
    for line in text.splitlines():
        label, sep, value = line.removeprefix("- ").partition(": ")
        if sep and label in labels:
            found[labels[label]] = value
    return found


@dataclass
class UserProfileStore:
    root_dir: Path

    def path_for(self, user_id: str) -> Path:
        if not user_id.strip():
            raise ValueError("empty user id")
        # A fixed-length, case-sensitive key also works on Windows filesystems.
        root = self.root_dir.resolve()
        file = (root / hashlib.sha256(user_id.encode("utf-8")).hexdigest() / "User.md").resolve()
        if not file.is_relative_to(root):
            raise ValueError("profile outside root")
        return file

    def read_text(self, user_id: str) -> str:
        try:
            return self.path_for(user_id).read_text(encoding="utf-8")
        except FileNotFoundError:
            return ""

    def write_text(self, user_id: str, content: str) -> Path:
        target = self.path_for(user_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            tmp.write(content.encode("utf-8"))
        try:
            os.replace(tmp.name, target)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        return target

    def edit_text(self, user_id: str, search_text: str, replacement: str) -> bool:
        text = self.read_text(user_id)
        if not search_text or search_text not in text:
            return False
        self.write_text(user_id, text.replace(search_text, replacement, 1))
        return True

    def file_size(self, user_id: str) -> int:
        path = self.path_for(user_id)
        return path.stat().st_size if path.is_file() else 0

    def update(self, user_id: str, message: str, threshold: float, ttl: int) -> str:
        original = self.read_text(user_id)
        marker = "<!-- tentative-turns "
        body, _, footer = original.partition(marker)
        facts = read_facts(body)
        timers = json.loads(footer.removesuffix(" -->").strip()) if footer else {}
        updates = candidates(message)
        for key in list(timers):
            if ttl > 0:
                timers[key] -= 1
                if timers[key] <= 0:
                    facts.pop(key, None)
                    del timers[key]
        for key, (value, confidence) in updates.items():
            if confidence < threshold:
                continue
            if confidence < 0.7:
                if key in facts and key not in timers:
                    continue
                timers[key] = ttl if ttl > 0 else -1
            else:
                timers.pop(key, None)
            facts[key] = value
        # Preserve text inserted through the public CRUD interface.
        free = [line for line in body.splitlines() if not read_facts(line)]
        main = "\n".join(filter(None, ["\n".join(free).rstrip(), render_facts(facts)]))
        output = main + ("\n" + marker + json.dumps(timers, sort_keys=True) + " -->" if timers else "")
        if output != original and (updates or footer):
            self.write_text(user_id, output)
        return main


def summarize_messages(messages: list[dict[str, str]], max_items: int = 6) -> str:
    facts = {}
    notes = []
    for item in messages:
        if item["role"] != "user":
            continue
        updates = extract_profile_updates(item["content"])
        facts.update(updates)
        if not updates:
            excerpt = normalize_text(item["content"])[:70]
            if excerpt and excerpt not in notes:
                notes.append(excerpt)
    return "\n".join(filter(None, [render_facts(facts), *notes[-max_items:]]))


@dataclass
class CompactMemoryManager:
    threshold_tokens: int
    keep_messages: int
    state: dict[str | tuple[str, str], dict[str, object]] = field(default_factory=dict)

    def append(self, thread_id: str | tuple[str, str], role: str, content: str) -> None:
        ctx = self.state.setdefault(thread_id, {"messages": [], "summary": "", "compactions": 0})
        recent = ctx["messages"]
        recent.append({"role": role, "content": content})
        keep = max(1, self.keep_messages)
        if len(recent) <= keep:
            return
        size = estimate_tokens(ctx["summary"]) + sum(estimate_tokens(m["content"]) for m in recent)
        if size <= self.threshold_tokens:
            return
        older = summarize_messages(recent[:-keep], 2)
        old = ctx["summary"]
        facts = {**read_facts(old), **read_facts(older)}
        notes = list(dict.fromkeys(line for line in (old + "\n" + older).splitlines() if line and not read_facts(line)))
        ctx["summary"] = "\n".join(filter(None, [render_facts(facts), *notes[-2:]]))
        del recent[:-keep]
        ctx["compactions"] += 1

    def context(self, thread_id: str | tuple[str, str]) -> dict[str, object]:
        ctx = self.state.get(thread_id, {"messages": [], "summary": "", "compactions": 0})
        return {**ctx, "messages": [m.copy() for m in ctx["messages"]]}

    def compaction_count(self, thread_id: str | tuple[str, str]) -> int:
        return self.state.get(thread_id, {}).get("compactions", 0)


def offline_answer(message: str, facts: dict[str, str]) -> str:
    if "?" not in message and not QUESTION.search(message):
        return "Đã ghi nhận."
    keys = [key for key, pattern in ASK.items() if re.search(pattern, message, re.I)]
    if not keys and re.search(r"hồ sơ|tóm tắt|về (?:mình|tôi)", message, re.I):
        keys = list(PROFILE_FIELDS)
    selected = {key: facts[key] for key in keys if key in facts}
    if not selected:
        return "Chưa có thông tin để trả lời."
    return ". ".join(f"{PROFILE_FIELDS[key]}: {value}" for key, value in selected.items()) + "."
