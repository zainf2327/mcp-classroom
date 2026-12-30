"""An actual MCP session. The child cannot initiate login with these empty settings."""
import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def test_stdio(tmp_path):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-c", "from mcp_classroom.server import main; main()"],
        cwd=str(tmp_path),
        env={"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
             "GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": "",
             "LLM_API_KEY": "fixture-do-not-disclose", "HOME": str(tmp_path), "USERPROFILE": str(tmp_path)},
    )
    if os.getenv("TEST_INSTALLED_WHEEL"):
        params.command = os.environ["TEST_INSTALLED_WHEEL"]
        params.args = []
        params.env.pop("PYTHONPATH")

    async def check():
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                assert {t.name for t in tools} == {
                    "classroom_account", "student_agenda", "list_google_courses",
                    "list_google_teachers", "list_google_students", "list_google_coursework",
                    "list_google_submissions", "list_google_announcements", "list_upcoming_assignments",
                    "create_google_coursework", "create_google_announcement", "submit_student_assignment",
                    "grade_google_submission", "polish_classroom_text",
                }
                assert "fixture-do-not-disclose" not in str(tools)
                submit = next(t for t in tools if t.name == "submit_student_assignment")
                assert not submit.annotations.readOnlyHint
                assert "file_path" in submit.inputSchema["properties"]
                assert len((await session.list_prompts()).prompts) == 3
                assert len((await session.list_resources()).resources) == 1
                assert len((await session.list_resource_templates()).resourceTemplates) == 4
                response = await session.call_tool("list_google_courses", {})
                assert response.isError and "GOOGLE_CLIENT_ID" in response.content[0].text
                assert "fixture-do-not-disclose" not in str(response)

    asyncio.run(asyncio.wait_for(check(), timeout=45))
