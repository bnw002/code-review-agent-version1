"""Shared observability wiring (CRA-P8-04, SPEC §21.8): a single
`setup_observability` called once, at the top of each of the three
process entrypoints (`app/main.py`, `app/worker.py`, `app/scheduler.py`)
— so no process type is under-instrumented, per SPEC §21.8's literal
guidance. Lives as a top-level module (a sibling of the three
entrypoints, not nested under any layered package) for the same reason
`app/main.py` itself sits outside the import-linter layers contract
(Scaffold §16.2 Trap 2): it is composition-root-adjacent code, allowed
to import `app.config` directly, which no layered package below `app.api`
may do.

Tracing exports to the console (`ConsoleSpanExporter`) rather than a
real OTLP collector — this sandbox has no P0-12 observability backend
provisioned, and `opentelemetry-exporter-otlp` isn't even an installed
dependency (only `-api`/`-sdk`/`-instrumentation-fastapi` are, per
pyproject.toml). Swapping to `OTLPSpanExporter` pointed at a real
collector endpoint once one exists is a one-line change in
`_build_span_exporter` below, not a redesign.
"""

import logging
import sys

import structlog
from opentelemetry import trace
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SpanExporter,
)
from prometheus_client import start_http_server

from app.config.settings import LoggingSettings


def _build_span_exporter() -> SpanExporter:
    # A real deployment would branch here on an OTEL_EXPORTER_OTLP_ENDPOINT
    # env var and return an OTLPSpanExporter instead — left as console-only
    # since no live collector exists to verify against in this environment,
    # and the OTLP exporter package isn't installed (see module docstring).
    return ConsoleSpanExporter()


def configure_structlog(logging_settings: LoggingSettings) -> None:
    """JSON in production (log-aggregator ingestion), human-readable
    console output otherwise — the same `json_format` flag SPEC §14.3
    already defines, not a new config surface."""
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=logging_settings.level,
    )
    renderer: structlog.types.Processor = (
        structlog.processors.JSONRenderer()
        if logging_settings.json_format
        else structlog.dev.ConsoleRenderer()
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelName(logging_settings.level)
        ),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def configure_tracing(service_name: str) -> None:
    provider = TracerProvider(resource=Resource.create({SERVICE_NAME: service_name}))
    provider.add_span_processor(BatchSpanProcessor(_build_span_exporter()))
    trace.set_tracer_provider(provider)


def setup_observability(
    *, service_name: str, logging_settings: LoggingSettings, metrics_port: int | None
) -> None:
    """`metrics_port`: `app/main.py` mounts `/metrics` on its own FastAPI
    app instead (an ASGI app to mount onto, unlike worker/scheduler) and
    passes `None` here; `app/worker.py`/`app/scheduler.py` have no HTTP
    server of their own, so they pass a port and get one via
    `prometheus_client`'s built-in `start_http_server`."""
    configure_structlog(logging_settings)
    configure_tracing(service_name)
    if metrics_port is not None:
        start_http_server(metrics_port)
