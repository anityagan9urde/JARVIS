"""Helper agents: a fresh context, a narrow tool list, one job, one report."""
from __future__ import annotations

REPORT_LIMIT = 4000
MAX_STEPS = 8
PRIORITY = 7  # helpers queue behind the owner's own turns

BRIEF = (
    "You are a helper agent doing one job for JARVIS. You cannot ask the owner anything. "
    "Do the job with the tools you have, then reply with a short report of what you found or did.\n\nJob: "
)


def allowed_tools(agent, tools: set[str] | None = None) -> set[str]:
    """Helpers get read and act tools only: nothing that needs review, speaks, or spawns."""
    names = {
        name for name in agent.registry.names()
        if agent.registry.get(name).tier in ("read", "act") and name != "spawn_helper"
    }
    return names if tools is None else names & set(tools)


async def run(agent, parent_session: str, brief: str, tools: set[str] | None = None) -> str:
    job = brief.strip()
    if not job:
        raise ValueError("A helper needs a job")
    result = await agent.turn(
        None, BRIEF + job, tools=allowed_tools(agent, tools), max_steps=MAX_STEPS,
        priority=PRIORITY, kind="helper", parent_id=parent_session,
    )
    if result.status == "needs_approval":
        agent.cancel(result.approval["id"])
        return f"The helper stopped because {result.approval['tool']} needs the owner's approval. Do that step yourself."
    return (result.reply or "The helper finished without a report.")[:REPORT_LIMIT]
