"""FastAPI app factory.

Each route is one POST per primitive. Request/response shapes come
straight from ``openschedule.core.types`` (and the request envelopes in
:mod:`openschedule.api.schemas`).

Passing ``api_key`` gates every route except ``/healthz`` behind
``Authorization: Bearer <api_key>``.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from openschedule import __version__, core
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
from openschedule.asgi import BearerAuthMiddleware
from openschedule.core.errors import UnknownDoctrineError
from openschedule.core.types import (
    AvailabilityWindow,
    CheckResult,
    Doctrine,
    DoctrineSummary,
    FeasibilityReport,
    Policy,
    PolicySummary,
    RankedSlot,
    ScheduleContext,
    ScheduleResult,
    Task,
    ValidationResult,
    WeeklyTarget,
)

REQUEST_ID_HEADER = "x-request-id"


def create_app(api_key: str | None = None) -> FastAPI:
    """Construct the FastAPI app with every primitive registered."""
    app = FastAPI(
        title="OpenSchedule",
        version=__version__,
        description=(
            "Pure scheduling primitives. No LLM calls; the agent in your harness does the planning."
        ),
    )

    if api_key:
        app.add_middleware(
            BearerAuthMiddleware, api_key=api_key, public_paths=frozenset({"/healthz"})
        )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost", "http://127.0.0.1"],
        allow_origin_regex=r"^http://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def _request_id(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        rid = request.headers.get(REQUEST_ID_HEADER) or uuid.uuid4().hex
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = rid
        return response

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/v1/list_doctrines")
    def list_doctrines() -> tuple[DoctrineSummary, ...]:
        return core.list_doctrines()

    @app.post("/v1/describe_doctrine")
    def describe_doctrine(req: DescribeDoctrineRequest) -> Doctrine:
        return req.run()

    @app.post("/v1/derive_weekly_targets")
    def derive_weekly_targets(req: DeriveWeeklyTargetsRequest) -> tuple[WeeklyTarget, ...]:
        return req.run()

    @app.post("/v1/derive_policy")
    def derive_policy(req: DerivePolicyRequest) -> Policy:
        return req.run()

    @app.post("/v1/apply_session_hints")
    def apply_session_hints(req: ApplySessionHintsRequest) -> tuple[Task, ...]:
        return req.run()

    @app.post("/v1/compute_availability_windows")
    def compute_availability_windows(
        req: ComputeAvailabilityWindowsRequest,
    ) -> tuple[AvailabilityWindow, ...]:
        return req.run()

    @app.post("/v1/feasibility_report")
    def feasibility_report(req: FeasibilityReportRequest) -> FeasibilityReport:
        return req.run()

    @app.post("/v1/prepare_schedule")
    def prepare_schedule(req: PrepareScheduleRequest) -> ScheduleContext:
        return req.run()

    @app.post("/v1/plan_schedule")
    def plan_schedule(req: PlanScheduleRequest) -> ScheduleResult:
        return req.run()

    @app.post("/v1/suggest_placements")
    def suggest_placements(req: SuggestPlacementsRequest) -> tuple[RankedSlot, ...]:
        return req.run()

    @app.post("/v1/check_block")
    def check_block(req: CheckBlockRequest) -> CheckResult:
        return req.run()

    @app.post("/v1/validate_plan")
    def validate_plan(req: ValidatePlanRequest) -> ValidationResult:
        return req.run()

    @app.post("/v1/describe_policy")
    def describe_policy(req: DescribePolicyRequest) -> PolicySummary:
        return req.run()

    @app.exception_handler(UnknownDoctrineError)
    async def _unknown_doctrine(_: Request, exc: UnknownDoctrineError) -> Response:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    return app
