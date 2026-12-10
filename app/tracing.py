import os
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter


def setup_tracing(service_name: str) -> None:
    # No collector configured (e.g. on AWS for now): skip tracing entirely
    if not os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return

    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)

tracer = trace.get_tracer("truenorth")

def traced(name: str):
    """Wrap a graph node so each run becomes a span named node.<name>."""
    def wrap(fn):
        def inner(state):
            with tracer.start_as_current_span(f"node.{name}"):
                result=fn(state)
            return{**result,"path":[name]}
        return inner
    return wrap