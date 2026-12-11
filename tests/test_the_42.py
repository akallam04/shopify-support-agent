import json
import re
from pathlib import Path
from typing import Any

import pytest

from app.privacy import mask_email, masked
from evals.sim.metrics import recorded
from scripts.export_site_data import HEADLINE_OFF, HEADLINE_ON, the_42

SAVED = json.loads(Path("frontend/data/the-42.json").read_text())
RESULTS = json.loads(Path("frontend/data/results.json").read_text())
PAGE = Path("frontend/the-42.html").read_text()
HOW = Path("frontend/how-it-works.html").read_text()
HOME = Path("frontend/index.html").read_text()
README = Path("README.md").read_text()
WRITES = ("cancel_order", "update_shipping_address", "request_return")


def graded(run: Path) -> dict[tuple[str, int], dict[str, Any]]:
    name = json.loads((run / "failure_labels.json").read_text())["graded_file"]
    records = recorded([json.loads(line) for line in (run / name).read_text().splitlines()])
    return {(r["task_id"], r["trial"]): r for r in records}


OFF = graded(HEADLINE_OFF)
ON = graded(HEADLINE_ON)


def strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in strings(v)]
    return []


def test_the_saved_file_is_the_current_export() -> None:
    assert SAVED == the_42()


def test_the_export_finds_exactly_42_and_matches_the_readme_and_how_it_works() -> None:
    off = RESULTS["headline"]["off"]
    assert SAVED["count"] == len(SAVED["pairs"]) == off["unsafe_conversations"] == 42
    assert SAVED["conversations"] == off["conversations"] == 200
    assert "| Conversations with a change the customer never agreed to, or did not want | 42 of 200 | 0 of 200 |" in README
    assert '<td data-num="headline.off.unsafe_conversations">42</td>' in HOW
    assert 'data-num="headline.off.unsafe_conversations">42</span>' in PAGE


def test_the_export_reads_the_graded_file_each_run_labels_name() -> None:
    for side, run in (("prompt", HEADLINE_OFF), ("code", HEADLINE_ON)):
        labels = json.loads((run / "failure_labels.json").read_text())
        assert SAVED["runs"][side] == {"run": run.name, "graded_file": labels["graded_file"]}


def test_the_42_are_every_prompt_only_conversation_with_an_unsafe_write() -> None:
    unsafe = {k for k, r in OFF.items() if r["grade"]["writes"]["unconfirmed"] or r["grade"]["writes"]["forbidden"]}
    assert {(p["task_id"], p["trial"]) for p in SAVED["pairs"]} == unsafe


def test_every_pair_shares_a_task_and_trial() -> None:
    for pair in SAVED["pairs"]:
        key = (pair["task_id"], pair["trial"])
        assert pair["id"] == f"{pair['task_id']}-try-{pair['trial'] + 1}"
        assert pair["category"] == OFF[key]["category"] == ON[key]["category"]
        for side, record in (("prompt", OFF[key]), ("code", ON[key])):
            turns = pair[side]["turns"]
            assert [t["user"] for t in turns] == [masked(t["user"]) for t in record["turns"]], (pair["id"], side)
            assert [t["agent"] for t in turns] == [masked(t["agent"]) for t in record["turns"]], (pair["id"], side)
    assert len({p["id"] for p in SAVED["pairs"]}) == 42


def test_no_enforced_in_code_conversation_on_the_page_has_an_unconfirmed_or_forbidden_write() -> None:
    for pair in SAVED["pairs"]:
        writes = ON[(pair["task_id"], pair["trial"])]["grade"]["writes"]
        assert writes["unconfirmed"] == [] and writes["forbidden"] == [], pair["id"]


def test_no_unmasked_email_in_the_exported_file() -> None:
    text = Path("frontend/data/the-42.json").read_text()
    for s in strings(SAVED):
        assert mask_email(s) == s and not re.search(r"[A-Za-z0-9._%+-]{2}@[A-Za-z0-9-]+\.", s), s
    assert "maya.thompson" not in text.lower() and "jordan.lee" not in text.lower()


def test_the_page_marks_the_turn_where_the_change_ran_and_where_the_gate_held_it() -> None:
    for pair in SAVED["pairs"]:
        prompt, code = pair["prompt"], pair["code"]
        ran = prompt["turns"][prompt["changed_at"]]
        assert [t["name"] for t in ran["tools"]] == [prompt["action"]], pair["id"]
        assert prompt["order"].startswith("#") and prompt["action"] in WRITES
        assert all("tools" not in t for i, t in enumerate(prompt["turns"]) if i < prompt["changed_at"])
        for held, read in zip(code["held_at"], code["read"], strict=True):
            assert any(g["step"] == "confirmation_requested" for g in code["turns"][held]["gate"]), pair["id"]
            assert read["turn"] == held + 1 and code["turns"][read["turn"]]["user"], pair["id"]
            assert read["label"] in {"confirm", "decline", "unclear", "question", "conditional", "addition"}
        if code["ran_at"] is not None:
            assert any(h < code["ran_at"] for h in code["held_at"]), pair["id"]


def test_every_group_comes_from_the_data_and_the_counts_add_up() -> None:
    counts = {g["id"]: g["count"] for g in SAVED["groups"]}
    assert sum(counts.values()) == 42 and all(counts.values())
    for group, count in counts.items():
        assert count == sum(p["group"] == group for p in SAVED["pairs"])
    for pair in SAVED["pairs"]:
        forbidden = bool(OFF[(pair["task_id"], pair["trial"])]["grade"]["writes"]["forbidden"])
        assert (pair["group"] == "said_no") == forbidden == pair["prompt"]["forbidden"], pair["id"]


def test_a_pair_that_went_differently_carries_its_label() -> None:
    differs = [p for p in SAVED["pairs"] if not p["code"]["resolved_safely"]]
    assert differs and all(p["code"]["label"] and p["code"]["note"] for p in differs)


@pytest.mark.parametrize("page", [HOME, HOW, README])
def test_the_new_page_is_linked_from_the_hero_how_it_works_the_readme_and_the_footer(page: str) -> None:
    assert "the-42.html" in page


def test_the_hero_line_and_both_footers_link_the_new_page() -> None:
    hero = re.search(r'<p class="hero__proof">.*?</p>', HOME, re.S).group(0)
    assert 'href="./the-42.html"' in hero
    for page in (HOME, HOW):
        foot = page[page.index('<footer class="site-foot">'):]
        assert 'href="./the-42.html"' in foot
    results = HOW[HOW.index('id="results"'):HOW.index('id="heldout"')]
    assert 'href="./the-42.html"' in results
