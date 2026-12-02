from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config
from memory_store import CompactMemoryManager, UserProfileStore, read_facts


def make_config(tmp_path: Path):
    return replace(load_config(tmp_path), state_dir=tmp_path / "state",
                   compact_threshold_tokens=90, compact_keep_messages=3)


def test_user_markdown_read_write_edit(tmp_path: Path) -> None:
    store = UserProfileStore(tmp_path)
    assert store.read_text("mai") == ""
    original = "Ghi chú thử\nHuế và Huế."
    path = store.write_text("mai", original)
    assert path.name == "User.md"
    assert store.file_size("mai") == len(original.encode("utf-8"))
    assert store.edit_text("mai", "Huế", "Sa Pa")
    assert not store.edit_text("mai", "vắng mặt", "Hạ Long")
    assert UserProfileStore(tmp_path).read_text("mai") == "Ghi chú thử\nSa Pa và Huế."
    assert store.read_text("Mai") == ""
    assert store.path_for("../mai").is_relative_to(tmp_path)
    assert store.path_for("../mai") != path


def test_compact_trigger(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    manager = CompactMemoryManager(config.compact_threshold_tokens, config.compact_keep_messages)
    history = [{"role": "user", "content": "Mình tên là Minh Nguyệt."}]
    for i in range(12):
        history.append({"role": "assistant" if i % 2 == 0 else "user",
                        "content": f"Lượt {i}. " + "Trao đổi phương án giao hàng. " * 8})
    manager.append("riêng", "user", "Cuộc trao đổi khác.")
    for item in history:
        manager.append("dài", **item)
    ctx = manager.context("dài")
    assert ctx["messages"] == history[-config.compact_keep_messages:]
    assert ctx["compactions"] == manager.compaction_count("dài") > 1
    assert read_facts(ctx["summary"])["name"] == "Minh Nguyệt"
    assert len(ctx["summary"]) < sum(len(m["content"]) for m in history[:-3])
    assert manager.context("riêng") == {"summary": "", "compactions": 0,
                                       "messages": [{"role": "user", "content": "Cuộc trao đổi khác."}]}


def test_cross_session_recall(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    for agent in (baseline, advanced):
        agent.reply("a", "chung", "Mình đang sống ở Nha Trang.")
        agent.reply("b", "chung", "Mình đang sống ở Vinh.")
        agent.reply("a", "chung", "Mình chuyển về sống ở Sa Pa.")
        agent.reply("a", "chung", "Tuần tới mình đi họp ở Huế.")
        answer = agent.reply("a", "chung", "Mình sống ở đâu?")["response"]
        assert "Sa Pa" in answer
        assert all(place not in answer for place in ("Nha Trang", "Vinh", "Huế"))
    assert "Sa Pa" not in baseline.reply("a", "mới", "Mình ở đâu?")["response"]
    after_restart = AdvancedAgent(config, force_offline=True)
    assert "Sa Pa" in after_restart.reply("a", "mới", "Mình ở đâu?")["response"]
    assert "Vinh" in after_restart.reply("b", "mới", "Mình ở đâu?")["response"]
    assert read_facts(after_restart.profile_store.read_text("a")) == {"location": "Sa Pa"}


def test_compact_reduces_prompt_load_on_long_thread(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    compact = AdvancedAgent(config, force_offline=True)
    full = AdvancedAgent(replace(config, state_dir=tmp_path / "full",
                                 compact_threshold_tokens=100_000), force_offline=True)
    messages = ["Mình tên là Minh Nguyệt."] + [
        f"Lượt {i}. " + "Đánh giá chất lượng đóng gói theo tuần. " * 8 for i in range(18)
    ] + ["Mình tên gì?"]
    for agent in (baseline, compact, full):
        results = [agent.reply("a", "dài", msg) for msg in messages]
        assert "Minh Nguyệt" in results[-1]["response"]
        assert agent.prompt_token_usage("dài") == sum(row["prompt_tokens"] for row in results)
    assert compact.compaction_count("dài") > 1
    assert full.compaction_count("dài") == 0
    assert compact.prompt_token_usage("dài") < min(baseline.prompt_token_usage("dài"),
                                                   full.prompt_token_usage("dài"))


def test_retracted_joke_preserves_current_location(tmp_path: Path) -> None:
    agent = AdvancedAgent(make_config(tmp_path), force_offline=True)
    agent.reply("a", "1", "Mình đang sống ở Bắc Ninh.")
    agent.reply("a", "1", "Mình đang ở Huế, nhưng đó chỉ là câu đùa.")
    assert read_facts(agent.profile_store.read_text("a")) == {"location": "Bắc Ninh"}
    agent.reply("a", "1", "Mình đang ở Huế, nói đùa thôi, mình đang sống ở Nam Định.")
    assert read_facts(agent.profile_store.read_text("a")) == {"location": "Nam Định"}


def test_confidence_threshold(tmp_path: Path) -> None:
    for threshold, expected in ((0.4, "Hội An"), (0.7, None)):
        cfg = replace(make_config(tmp_path / str(threshold)), confidence_threshold=threshold)
        agent = AdvancedAgent(cfg, force_offline=True)
        agent.reply("a", "1", "Có lẽ mình đang sống ở Hội An.")
        agent.reply("a", "1", "Mình tên là Hạ Vy.")
        stored = read_facts(AdvancedAgent(cfg, force_offline=True).profile_store.read_text("a"))
        assert stored.get("location") == expected
        assert stored["name"] == "Hạ Vy"
        print(f"threshold={threshold:.1f} | tentative location={stored.get('location')} | confirmed name={stored['name']}")
        agent.reply("a", "1", "Mình đang sống ở Huế.")
        agent.reply("a", "1", "Có lẽ mình đang sống ở Hội An.")
        assert read_facts(agent.profile_store.read_text("a"))["location"] == "Huế"


def test_career_change_and_trip_do_not_change_address(tmp_path: Path) -> None:
    agent = AdvancedAgent(make_config(tmp_path), force_offline=True)
    for message in ("Mình đang sống ở Vinh.", "Mình làm bán hàng.",
                    "Mình không còn làm bán hàng, giờ mình chuyển sang kỹ sư.",
                    "Mình ở Đà Lạt để đi công tác."):
        agent.reply("a", "1", message)
    assert read_facts(agent.profile_store.read_text("a")) == {"location": "Vinh", "profession": "kỹ sư"}
    agent.reply("a", "1", "Tôi sống tại Bảo Lộc chứ không còn sống ở Vinh.")
    assert read_facts(agent.profile_store.read_text("a"))["location"] == "Bảo Lộc"


def test_weak_memory_decay(tmp_path: Path) -> None:
    for ttl in (0, 3):
        cfg = replace(make_config(tmp_path / str(ttl)), confidence_threshold=0.4)
        agent = AdvancedAgent(cfg, force_offline=True)
        agent.weak_ttl_turns = ttl
        def say(message):
            agent.reply("a", "1", message)
            return read_facts(agent.profile_store.read_text("a"))
        say("Mình tên là Hạ Vy.")
        say("Có lẽ mình đang sống ở Hội An.")
        say("Xin chào.")
        say("Xin chào.")
        assert say("Có lẽ mình đang sống ở Hội An.")["location"] == "Hội An"
        say("Tiếp tục.")
        assert say("Tiếp tục.")["location"] == "Hội An"
        stored = say("Tiếp tục.")
        assert stored["name"] == "Hạ Vy"
        assert stored.get("location") == (None if ttl else "Hội An")
        print(f"ttl={ttl} | refreshed location=Hội An | after 3 turns={stored.get('location')} | confirmed name={stored['name']}")
