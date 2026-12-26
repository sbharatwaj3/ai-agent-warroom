import json
from typing import get_args

import pytest
from pydantic import ValidationError
from test_contracts import walk

from crucible.contracts import (
    DONE_STATUSES,
    STATUS_WORDS,
    WORK_KINDS,
    AgentId,
    ArenaEvent,
    BuildDebrief,
    EventType,
    ExecutionPlan,
    NodeStatus,
    PartDraft,
    PipelineEntryKind,
    PlanDraft,
    RepoProfile,
    WorktreeTask,
    files_marker,
    find_files,
    find_work,
    strict_json_schema,
    work_marker,
)

SECOND_ACT = (
    "launch_gate_ready plan_created node_status node_tool_activity scope_violation gauntlet_attack gauntlet_verdict "
    "duel_started duel_cell_result duel_winner provider_cooldown node_merged node_escalated build_completed"
).split()


def plan() -> ExecutionPlan:
    tasks = [WorktreeTask(node_id="foundation", title="Base", wave=0, role="contracts", instructions="x"),
             WorktreeTask(node_id="engine", title="Engine", depends_on=["foundation"], instructions="y")]
    return ExecutionPlan(run_id="r", entry_kind=PipelineEntryKind.SHIP, project_name="p", summary="s",
                         repo=RepoProfile(root_path="."), tasks=tasks)


def test_a_plan_survives_the_database():
    again = ExecutionPlan.model_validate_json(plan().model_dump_json())
    assert again == plan()
    assert again.task("engine").depends_on == ["foundation"]
    assert again.task("engine").max_bounces == 2


def test_the_architects_answer_fits_all_three_clis():
    schema = strict_json_schema(PlanDraft)
    json.dumps(schema)
    for node in walk(schema):
        assert "$ref" not in node
        if node.get("type") == "object":
            assert node["additionalProperties"] is False and set(node["required"]) == set(node["properties"])


def test_a_plan_needs_at_least_one_part():
    part = PartDraft(node_id="a", title="A", blurb="b", depends_on=[], owned_globs=["a.py"], instructions="i",
                     acceptance_checks=["c"], kind="logic", high_risk=False)
    fields = dict(project_name="p", summary="s", stack="python", packages=[], foundation_globs=["f.py"],
                  foundation_instructions="i", assembly_globs=["m.py"], assembly_instructions="i", how_to_run="r")
    PlanDraft(parts=[part], **fields)
    with pytest.raises(ValidationError):
        PlanDraft(parts=[], **fields)


def test_every_status_has_plain_words():
    assert set(STATUS_WORDS) == set(NodeStatus)
    assert not any("_" in words or words.isupper() for words in STATUS_WORDS.values())
    assert NodeStatus.MERGED in DONE_STATUSES and NodeStatus.BOUNCED not in DONE_STATUSES


def test_the_specs_events_exist_and_carry_a_node():
    assert set(SECOND_ACT) <= set(get_args(EventType))
    event = ArenaEvent(timestamp_ms=1, event_type="node_status", node_id="engine", agent=AgentId.GPT)
    assert ArenaEvent.model_validate_json(event.model_dump_json()).node_id == "engine"


def test_old_recordings_still_load():
    assert ArenaEvent.model_validate({"timestamp_ms": 1, "event_type": "run_started"}).node_id is None


@pytest.mark.parametrize("kind", WORK_KINDS)
def test_work_markers_read_back(kind):
    prompt = f"{work_marker(kind, 'rate-limit', 2)}\n{files_marker(['src/a.py', 'tests/**'])}\n\nText"
    assert find_work(prompt) == (kind, "rate-limit", 2)
    assert find_files(prompt) == ["src/a.py", "tests/**"]


def test_ordinary_text_is_no_work_marker():
    assert find_work("please WORK build engine attempt 1") is None
    assert find_files("nothing") == []
    with pytest.raises(ValueError):
        work_marker("dance", "x")


def test_a_debrief_needs_only_the_essentials():
    d = BuildDebrief(run_id="r", entry_kind=PipelineEntryKind.FEAT, project_name="p", output_repo_path=".",
                     final_branch="b", all_tests_passed=True)
    assert d.escalated_nodes == d.unreviewed_nodes == []
