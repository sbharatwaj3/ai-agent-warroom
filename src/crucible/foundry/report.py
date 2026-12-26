"""What is left to read when a build is over. Written into the run's own folder, never into the repository."""

from __future__ import annotations

from pathlib import Path

from crucible.contracts import (
    AGENT_NAMES,
    ASSEMBLY,
    FOUNDATION,
    BuildDebrief,
    NodeStatus,
    PipelineEntryKind,
    ProofFailure,
    ProviderQuotaState,
)
from crucible.engine.exports import MOCK_NOTICE, _bullets, _cell, _line

from .checkpoints import Build


def debrief(
    build: Build, *, suite: tuple[int, ProofFailure | None] | None, commits: list[str], stats: list[ProviderQuotaState]
) -> BuildDebrief:
    """`suite` is the last run of all tests on the integration branch as it now is; None if there was none."""
    plan = build.plan
    passed, failure = suite or (0, None)
    by_status = {status: [t.node_id for t in plan.tasks if t.status is status] for status in NodeStatus}
    last = {v.node_id: v for v in build.verdicts}
    reached = [d.text for d in build.directives if d.id in build.delivered]
    return BuildDebrief(
        run_id=build.run_id,
        entry_kind=plan.entry_kind,
        project_name=plan.project_name,
        output_repo_path=plan.repo.root_path,
        final_branch=plan.repo.integration_branch,
        all_tests_passed=bool(suite) and failure is None and passed > 0,
        total_tests_passed=passed,
        merged_nodes=[t.node_id for t in plan.tasks if t.status is NodeStatus.MERGED and t.commit_sha],
        escalated_nodes=by_status[NodeStatus.ESCALATED],
        blocked_nodes=by_status[NodeStatus.FAILED] + by_status[NodeStatus.PENDING],
        unreviewed_nodes=[n for n in by_status[NodeStatus.MERGED] if n in last and not last[n].reviewed],
        gauntlet_verdicts=build.verdicts,
        duel_outcomes=build.duels,
        provider_stats=stats,
        directives_honored=[*build.request.constraints, *build.constraints, *reached],
        commits=commits,
        how_to_run=build.how_to_run,
    )


def write_reports(build: Build, result: BuildDebrief, folder: Path) -> BuildDebrief:
    """BUILD_DEBRIEF.md, and PR_SUMMARY.md for a feature. Raises OSError."""
    folder.mkdir(parents=True, exist_ok=True)
    notice = MOCK_NOTICE if build.request.mock else ""
    files = {"BUILD_DEBRIEF.md": _debrief_text(build, result)}
    if result.entry_kind is PipelineEntryKind.FEAT:
        files["PR_SUMMARY.md"] = _pr_text(build, result)
        result = result.model_copy(update={"pr_summary_path": (folder / "PR_SUMMARY.md").as_posix()})
    for name, text in files.items():
        (folder / name).write_text(_without_home(notice + text).strip() + "\n", encoding="utf-8", newline="\n")
    return result


def tests_line(result: BuildDebrief) -> str:
    """How the last run went, never more than that."""
    if result.all_tests_passed:
        count = result.total_tests_passed
        return f"All tests pass in the finished branch ({count} {'test' if count == 1 else 'tests'})."
    if result.total_tests_passed:
        return f"Not all tests pass: {result.total_tests_passed} do."
    return "No test has passed in the finished branch."


def _debrief_text(build: Build, result: BuildDebrief) -> str:
    plan = build.plan
    rows = ["| Part | How it ended | Built by | Attacked by | Repairs |", "| --- | --- | --- | --- | --- |"]
    words = {NodeStatus.MERGED: "joined", NodeStatus.ESCALATED: "needs you"}
    reviewers = {v.node_id: AGENT_NAMES[v.reviewer] for v in build.verdicts if v.reviewed}
    for task in plan.tasks:
        ended = words.get(task.status, "not started")
        idle = ended == "not started" or not (task.commit_sha or task.status is NodeStatus.ESCALATED)
        builder = "nobody" if idle else AGENT_NAMES[task.assigned_builder]
        rows.append(
            f"| {_cell(task.title)} | {ended} | {builder} | {reviewers.get(task.node_id, 'nobody')} | {task.bounce_count} |"
        )
    where = f"In `{result.output_repo_path}`, on the branch `{result.final_branch}`."
    run = f"Start it with `{result.how_to_run}`" if result.how_to_run else ""
    sections = [
        f"# {result.project_name}",
        plan.summary,
        f"{where} {tests_line(result)}",
        run if ASSEMBLY in result.merged_nodes else "",
        "\n".join(rows),
        *_open_points(build, result),
        *_caught(build),
        *_duels(result),
        *_rules(result),
        f"## Commits\n\n{_bullets([f'`{c}`' for c in result.commits])}" if result.commits else "",
        f"Run id: {result.run_id}",
    ]
    return "\n\n".join(filter(None, sections))


def _pr_text(build: Build, result: BuildDebrief) -> str:
    plan, repo = build.plan, build.plan.repo
    joined = [t for t in plan.tasks if t.node_id in result.merged_nodes]
    what = [
        f"**{_line(t.title)}.** {_line(t.blurb)}\n" + "\n".join(f"  - `{f}`" for f in t.files_changed) for t in joined
    ]
    left_out = (
        f"This branch starts from the last commit. {repo.uncommitted_files} uncommitted "
        f"{'file was' if repo.uncommitted_files == 1 else 'files were'} not included."
        if repo.uncommitted_files
        else ""
    )
    sections = [
        f"# {_line(build.request.title)}",
        plan.summary,
        "## What changed",
        _bullets(what) or "Nothing was joined.",
        "## How it was checked",
        tests_line(result),
        "Every part was attacked by a rival model before it was joined, except for the shared base, which only had its own tests."
        if _all_attacked(result)
        else "",
        *_open_points(build, result),
        *_caught(build),
        *_rules(result),
        "## How to take it",
        left_out,
        f"```\ngit diff {repo.base_branch}...{repo.integration_branch}\ngit merge --no-ff {repo.integration_branch}\n```",
        f"The branch is `{repo.integration_branch}`. Nothing was changed on `{repo.base_branch}` or in your working files.",
    ]
    return "\n\n".join(filter(None, sections))


def _all_attacked(result: BuildDebrief) -> bool:
    attacked = {v.node_id for v in result.gauntlet_verdicts if v.reviewed and v.passed}
    parts = set(result.merged_nodes) - {FOUNDATION}
    return bool(parts) and parts <= attacked


def _open_points(build: Build, result: BuildDebrief) -> list[str]:
    points = []
    for node_id in result.escalated_nodes:
        task = build.plan.task(node_id)
        where = f" Its files are in `{task.worktree_path}`." if task.worktree_path else ""
        points.append(f"**{_line(task.title)}** was given up on: {_line(task.last_failure_summary or 'no reason known')}{where}")
    for node_id in result.blocked_nodes:
        points.append(f"**{_line(build.plan.task(node_id).title)}** was not started, because a part it needs is missing.")
    for node_id in result.unreviewed_nodes:
        points.append(f"**{_line(build.plan.task(node_id).title)}** was joined without an attack, because no other model was available.")
    if result.escalated_nodes or result.blocked_nodes:
        points.append(f"To try these again: `warroom resume {result.run_id}`")
    return [f"## Still open\n\n{_bullets(points)}"] if points else []


def _caught(build: Build) -> list[str]:
    titles = {t.node_id: _line(t.title) for t in build.plan.tasks}
    found = [
        f"{AGENT_NAMES[v.reviewer]} broke **{titles.get(v.node_id, v.node_id)}** by {AGENT_NAMES[v.builder]}: {_line(f.root_cause_summary)}"
        for v in build.verdicts
        for f in v.proven_failures
    ]
    return [f"## Caught before it was joined\n\n{_bullets(found)}"] if found else []


def _duels(result: BuildDebrief) -> list[str]:
    lines = [f"**{d.node_id}** went to {AGENT_NAMES[d.winner]}. {_line(d.decided_by)}".strip() for d in result.duel_outcomes]
    return [f"## Duels\n\n{_bullets(lines)}"] if lines else []


def _rules(result: BuildDebrief) -> list[str]:
    rules = [_line(r) for r in result.directives_honored]
    return [f"## Your rules\n\nGiven to the models as binding:\n\n{_bullets(rules)}"] if rules else []


def _without_home(text: str) -> str:
    """These files get shared, and the home folder usually contains somebody's name."""
    home = Path.home()
    for spelled in (str(home).replace("\\", "\\\\"), str(home), home.as_posix()):  # escaped, as in quoted Python text, first
        text = text.replace(spelled, "~")
    return text
