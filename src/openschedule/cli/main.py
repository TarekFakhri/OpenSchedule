"""Typer CLI exposing every primitive as a kebab-cased subcommand.

Inputs come from ``--input <file.json>`` or stdin. Outputs are JSON
written to stdout. The ``--rich`` flag switches the two human-friendly
``describe-*`` commands to a rich-rendered text view.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated, Any

import typer
from pydantic import BaseModel, TypeAdapter
from rich.console import Console

from openschedule import core
from openschedule.api.schemas import (
    ApplySessionHintsRequest,
    CheckBlockRequest,
    ComputeAvailabilityWindowsRequest,
    DerivePolicyRequest,
    DeriveWeeklyTargetsRequest,
    DescribeDoctrineRequest,
    DescribePolicyRequest,
    FeasibilityReportRequest,
    PlanScheduleRequest,
    PrepareScheduleRequest,
    SuggestPlacementsRequest,
    ValidatePlanRequest,
)
from openschedule.core.types import DoctrineName

app = typer.Typer(
    name="openschedule",
    help="OpenSchedule scheduling primitives. Pipe JSON in, get JSON out.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console(stderr=True)
stdout_console = Console()

InputOption = Annotated[
    Path | None,
    typer.Option(
        "--input",
        "-i",
        help="Path to a JSON file. If omitted, JSON is read from stdin.",
    ),
]
PrettyOption = Annotated[bool, typer.Option("--pretty/--compact", help="Pretty-print JSON output.")]
RichOption = Annotated[
    bool, typer.Option("--rich", help="Render a human-readable view (describe commands only).")
]


def _read_input[T: BaseModel](model: type[T], path: Path | None) -> T:
    raw = path.read_text(encoding="utf-8") if path else sys.stdin.read()
    return model.model_validate_json(raw)


def _emit(value: Any, pretty: bool) -> None:
    indent = 2 if pretty else None
    if isinstance(value, BaseModel):
        text = (
            json.dumps(value.model_dump(mode="json"), indent=indent)
            if pretty
            else value.model_dump_json()
        )
    elif isinstance(value, tuple | list):
        adapter = TypeAdapter(type(value))
        text = json.dumps(adapter.dump_python(value, mode="json"), indent=indent)
    else:
        text = json.dumps(value, indent=indent)
    sys.stdout.write(text + "\n")


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


@app.command("list-doctrines")
def list_doctrines_cmd(pretty: PrettyOption = True) -> None:
    """List the available scheduling doctrines."""
    _emit(list(core.list_doctrines()), pretty)


@app.command("describe-doctrine")
def describe_doctrine_cmd(
    name: Annotated[DoctrineName, typer.Argument(help="Doctrine name.")],
    pretty: PrettyOption = True,
    rich: RichOption = False,
) -> None:
    """Print the full Doctrine record for ``NAME``."""
    request = DescribeDoctrineRequest(name=name)
    doctrine = core.describe_doctrine(request.name)
    if rich:
        stdout_console.print(f"[bold]{doctrine.name}[/bold]")
        stdout_console.print(doctrine.description)
        stdout_console.print(
            f"  block sizes: min={doctrine.default_min_block_minutes}m, "
            f"preferred={doctrine.default_preferred_block_minutes}m, "
            f"max={doctrine.default_max_block_minutes}m"
        )
        stdout_console.print(f"  min break: {doctrine.min_break_minutes}m")
        stdout_console.print(f"  max consecutive focus: {doctrine.max_consecutive_focus_minutes}m")
        stdout_console.print(f"  day: {doctrine.day_start} to {doctrine.bedtime}")
        return
    _emit(doctrine, pretty)


# ---------------------------------------------------------------------------
# Policy / hints / weekly targets
# ---------------------------------------------------------------------------


@app.command("derive-weekly-targets")
def derive_weekly_targets_cmd(input: InputOption = None, pretty: PrettyOption = True) -> None:
    """Aggregate per-task minute requests into per-category weekly targets."""
    req = _read_input(DeriveWeeklyTargetsRequest, input)
    _emit(list(core.derive_weekly_targets(req.tasks)), pretty)


@app.command("derive-policy")
def derive_policy_cmd(input: InputOption = None, pretty: PrettyOption = True) -> None:
    """Project a doctrine plus optional sparse overrides into a Policy."""
    req = _read_input(DerivePolicyRequest, input)
    _emit(
        core.derive_policy(
            timezone=req.timezone,
            doctrine=req.doctrine,
            overrides=req.overrides,
            range=req.range,
        ),
        pretty,
    )


@app.command("apply-session-hints")
def apply_session_hints_cmd(input: InputOption = None, pretty: PrettyOption = True) -> None:
    """Fill in min/max/preferred block fields from the doctrine."""
    req = _read_input(ApplySessionHintsRequest, input)
    _emit(list(core.apply_session_hints(req.tasks, doctrine=req.doctrine)), pretty)


# ---------------------------------------------------------------------------
# Availability / feasibility
# ---------------------------------------------------------------------------


@app.command("compute-availability-windows")
def compute_availability_windows_cmd(
    input: InputOption = None,
    pretty: PrettyOption = True,
) -> None:
    """Annotated free intervals for the given busy + range + policy."""
    req = _read_input(ComputeAvailabilityWindowsRequest, input)
    _emit(list(core.compute_availability_windows(req.busy, req.range, req.policy)), pretty)


@app.command("feasibility-report")
def feasibility_report_cmd(input: InputOption = None, pretty: PrettyOption = True) -> None:
    """Up-front go/no-go report with structured infeasibility reasons."""
    req = _read_input(FeasibilityReportRequest, input)
    _emit(core.feasibility_report(req.tasks, req.availability, req.policy), pretty)


@app.command("prepare-schedule")
def prepare_schedule_cmd(input: InputOption = None, pretty: PrettyOption = True) -> None:
    """Policy, hinted tasks, availability, and feasibility in one call."""
    req = _read_input(PrepareScheduleRequest, input)
    _emit(
        core.prepare_schedule(
            req.tasks,
            req.busy,
            req.range,
            req.timezone,
            doctrine=req.doctrine,
            overrides=req.overrides,
        ),
        pretty,
    )


@app.command("plan-schedule")
def plan_schedule_cmd(input: InputOption = None, pretty: PrettyOption = True) -> None:
    """Place every task into a complete, validated plan."""
    req = _read_input(PlanScheduleRequest, input)
    _emit(
        core.plan_schedule(
            req.tasks,
            req.busy,
            req.range,
            req.timezone,
            doctrine=req.doctrine,
            overrides=req.overrides,
            fixed_blocks=req.fixed_blocks,
        ),
        pretty,
    )


# ---------------------------------------------------------------------------
# Placement / check / validate
# ---------------------------------------------------------------------------


@app.command("suggest-placements")
def suggest_placements_cmd(input: InputOption = None, pretty: PrettyOption = True) -> None:
    """Rank candidate slots for a single task."""
    req = _read_input(SuggestPlacementsRequest, input)
    _emit(
        list(
            core.suggest_placements(
                req.task,
                req.availability,
                req.policy,
                current_plan=req.current_plan,
                limit=req.limit,
            )
        ),
        pretty,
    )


@app.command("check-block")
def check_block_cmd(input: InputOption = None, pretty: PrettyOption = True) -> None:
    """Pre-flight check for a single candidate block."""
    req = _read_input(CheckBlockRequest, input)
    _emit(
        core.check_block(
            candidate=req.candidate,
            current_plan=req.current_plan,
            busy=req.busy,
            policy=req.policy,
            tasks=req.tasks,
            availability=req.availability,
        ),
        pretty,
    )


@app.command("validate-plan")
def validate_plan_cmd(input: InputOption = None, pretty: PrettyOption = True) -> None:
    """Validate a full plan against busy + policy + tasks."""
    req = _read_input(ValidatePlanRequest, input)
    _emit(core.validate_plan(req.plan, req.busy, req.policy, req.tasks), pretty)


@app.command("describe-policy")
def describe_policy_cmd(
    input: InputOption = None,
    pretty: PrettyOption = True,
    rich: RichOption = False,
) -> None:
    """Render a structured human-readable summary of a Policy."""
    req = _read_input(DescribePolicyRequest, input)
    summary = core.describe_policy(req.policy)
    if rich:
        stdout_console.print(f"[bold]{summary.headline}[/bold]")
        for bullet in summary.bullets:
            stdout_console.print(f"  • {bullet}")
        return
    _emit(summary, pretty)


def main() -> None:
    app()
