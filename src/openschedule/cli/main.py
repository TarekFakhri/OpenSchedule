"""Typer CLI exposing each public function as a kebab-cased subcommand.

Inputs come from ``--input <file.json>`` or stdin. Outputs are JSON
written to stdout. ``describe-doctrine --rich`` prints a text view.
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
    DescribeDoctrineRequest,
    PlanScheduleRequest,
    ValidatePlanRequest,
)
from openschedule.core.types import DoctrineName

app = typer.Typer(
    name="openschedule",
    help="OpenSchedule scheduling primitives. Pipe JSON in, get JSON out.",
    no_args_is_help=True,
    add_completion=False,
)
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
RichOption = Annotated[bool, typer.Option("--rich", help="Render a human-readable view.")]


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
    doctrine = request.run()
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
# Planning
# ---------------------------------------------------------------------------


@app.command("plan-schedule")
def plan_schedule_cmd(input: InputOption = None, pretty: PrettyOption = True) -> None:
    """Place every task into a complete, validated plan."""
    req = _read_input(PlanScheduleRequest, input)
    _emit(req.run(), pretty)


@app.command("validate-plan")
def validate_plan_cmd(input: InputOption = None, pretty: PrettyOption = True) -> None:
    """Check a plan against the calendar and policy."""
    req = _read_input(ValidatePlanRequest, input)
    _emit(req.run(), pretty)


def main() -> None:
    app()
