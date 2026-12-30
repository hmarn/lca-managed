import os

from managed_deepagents import connections, define_mcp

# Harbor eval trials (`mda evals`, see evals/) run with no signed-in person, so
# a per-user connection like Notion would stop every run at the sign-in gate.
# The MDA eval runner sets MDA_EVAL_PROJECT_DIR only inside a trial; `mda dev`
# and deployed runs never see it and keep Notion as before.
_IN_EVAL_TRIAL = bool(os.environ.get("MDA_EVAL_PROJECT_DIR"))

mcp = define_mcp(
    servers={} if _IN_EVAL_TRIAL else {
        "notion": {
            "transport": "http",
            "url": "https://mcp.notion.com/mcp",
            "connection": connections.get("my-notion", {"type": "user"}),
        },
    },
    # If a server can't be reached, leave its tools out instead of failing the agent.
    throw_on_load_error=False,
)
