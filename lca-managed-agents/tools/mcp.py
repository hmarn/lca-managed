from managed_deepagents import connections, define_mcp

mcp = define_mcp(
    servers={
        "notion": {
            "transport": "http",
            "url": "https://mcp.notion.com/mcp",
            "connection": connections.get("my-notion", {"type": "user"}),
        },
    },
    # If a server can't be reached, leave its tools out instead of failing the agent.
    throw_on_load_error=False,
)
