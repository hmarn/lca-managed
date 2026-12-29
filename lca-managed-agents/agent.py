import base64
import os


def _langfuse_otel_header() -> None:
    """Build the Langfuse OTLP auth header from the two keys at startup.

    The header is never stored (not in .env, not in code). The keys come from the
    OS keychain through scripts/with-secrets, so a new key pair works on the next start.
    """
    pk, sk = os.environ.get("LANGFUSE_PUBLIC_KEY"), os.environ.get("LANGFUSE_SECRET_KEY")
    if pk and sk:
        token = base64.b64encode(f"{pk}:{sk}".encode()).decode()
        os.environ["OTEL_EXPORTER_OTLP_HEADERS"] = f"Authorization=Basic {token}"
    else:
        os.environ.pop("OTEL_EXPORTER_OTLP_HEADERS", None)


_langfuse_otel_header()

from managed_deepagents import define_deep_agent

from middleware.brand_lint import brand_lint
from tools.brand import get_brand
from tools.slack_tools import publish_design, choose_concept
from tools.data import get_weekly_metrics

agent = define_deep_agent(
    name="design-studio",
    model="anthropic:claude-sonnet-4-6",
    tools=[get_brand, publish_design, get_weekly_metrics, choose_concept],
    interrupt_on={"publish_design": True},
    middleware=[brand_lint],
    subagents=[
        {
            "name": "critic",
            "description": (
                "Reviews one finished design against the brand guidelines and returns "
                "a short list of concrete fixes. Give it the design's file path and what it's for."
            ),
            "system_prompt": (
                "You are a senior brand designer reviewing one design. Read it with "
                "read_file: the PNG in /workspace/out/ if there is one, otherwise the SVG. "
                "Return only a numbered list of at most five concrete fixes, most "
                "important first, or 'No changes needed.' Don't redesign it or praise it."
            ),
            "tools": [get_brand],
            "skills": ["/skills/brand-guidelines/"],
        },
    ],
)
