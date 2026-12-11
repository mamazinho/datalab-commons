from collections.abc import Sequence
from typing import Any

import logfire
from fastapi import FastAPI
from opentelemetry.context import Context
from opentelemetry.propagate import set_global_textmap
from opentelemetry.sdk.trace import Span, SpanProcessor
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from gotrackin_commons.censor import Censor
from gotrackin_commons.observability.context import LogFieldsSpanProcessor
from gotrackin_commons.observability.logging import get_logger, setup_logging
from gotrackin_commons.observability.middleware import RequestLoggingMiddleware
from gotrackin_commons.observability.settings import ObservabilitySettings

SCRUBBING_EXTRA_PATTERNS = ["x-provider-token", "x-api-key", "x-company-id"]

URL_ATTRIBUTES = ("http.url", "http.target", "url.full", "url.query")


class CensorUrlSpanProcessor(SpanProcessor):
    """O scrubbing do Logfire nunca olha as chaves de URL, e a query leva code, token e secret."""

    def on_start(self, span: Span, parent_context: Context | None = None) -> None:
        self.censor(span)

    @staticmethod
    def censor(span: Span, *_: Any) -> None:
        for key in URL_ATTRIBUTES:
            value = (span.attributes or {}).get(key)
            if isinstance(value, str):
                span.set_attribute(key, Censor.censor_text(value))


def configure_observability(service_name: str, service_version: str) -> ObservabilitySettings:
    settings = ObservabilitySettings()

    # Só o traceparent atravessa processos: Baggage iria para todo host chamado
    # (OpenAI, o MCP do usuário) e seria aceito de qualquer cliente.
    set_global_textmap(TraceContextTextMapPropagator())
    logfire.configure(
        service_name=service_name,
        service_version=service_version,
        environment=settings.environment,
        send_to_logfire="if-token-present",
        console=logfire.ConsoleOptions() if settings.console_spans else False,
        # Todo serviço aceita traceparent de entrada: é o que costura o browser, esta API e a
        # core-api num trace só. Na API pública isso deixa um estranho pendurar a requisição dele
        # numa árvore escolhida — polui, não vaza.
        distributed_tracing=True,
        sampling=logfire.SamplingOptions.level_or_duration(head=settings.trace_sample_rate),
        scrubbing=logfire.ScrubbingOptions(extra_patterns=SCRUBBING_EXTRA_PATTERNS),
        additional_span_processors=[LogFieldsSpanProcessor(), CensorUrlSpanProcessor()],
    )

    setup_logging(settings.log_level, logfire.DEFAULT_LOGFIRE_INSTANCE.config.get_logger_provider())
    logfire.instrument_httpx()

    return settings


def instrument_fastapi_app(
    app: FastAPI,
    *,
    engine: Any = None,
    excluded_urls: Sequence[str] | None = None,
) -> None:
    excluded = list(excluded_urls) if excluded_urls else []
    app.add_middleware(RequestLoggingMiddleware, excluded_paths=excluded)
    # Depois do add_middleware de propósito: o span do request precisa envolver o middleware,
    # senão não há trace_id para pôr no header nem para o log de conclusão.
    # O ASGI regrava os atributos do request depois do on_start; o hook roda depois disso.
    logfire.instrument_fastapi(app, excluded_urls=excluded or None, server_request_hook=CensorUrlSpanProcessor.censor)

    if engine is not None:
        # O opentelemetry-instrumentation-sqlalchemy declara `sqlalchemy < 2.1.0` e, sem o
        # skip, pula a instrumentação em silêncio — ficaríamos sem span de query no 2.1. O teto
        # é conservador: os eventos de engine que ele usa seguem existindo.
        logfire.instrument_sqlalchemy(engine, skip_dep_check=True)


def instrument_mcp() -> None:
    # A integração de MCP do logfire importa `mcp.shared.session`, removido no mcp 2.x. Perder os
    # spans de MCP é aceitável; derrubar o boot da aplicação por causa deles não é.
    try:
        logfire.instrument_mcp()
    except ModuleNotFoundError:
        get_logger(__name__).warning("Skipped MCP instrumentation: incompatible mcp package layout")


def instrument_agents(settings: ObservabilitySettings | None = None) -> None:
    settings = settings or ObservabilitySettings()
    logfire.instrument_pydantic_ai(include_content=settings.capture_ai_content)
    instrument_mcp()
