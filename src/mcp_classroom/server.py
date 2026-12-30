"""Stdio entry point. Blocking Google and provider I/O runs in worker threads."""
import argparse
import asyncio
import json
import sys
from contextlib import nullcontext

from googleapiclient.errors import HttpError
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from . import actions, auth
from .classroom import Classroom
from .config import ClassroomError, settings
from .polish import polish
from .review import write_lock

mcp = FastMCP("MCP Classroom")
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False)


def _dispatch(fn, args, write):
    if write and settings.CLASSROOM_READ_ONLY:
        raise ClassroomError("Read-only profile. Writes and provider calls are disabled.")
    with write_lock if write else nullcontext():
        try:
            service, creds, me = auth.connect()
            try:
                return fn(Classroom(service, creds, me), *args)
            finally:
                service.close()
        except ClassroomError:
            raise
        except HttpError as exc:
            code = exc.resp.status
            message = {403: "Check role, scopes, enabled APIs and the coursework's Google Cloud project.",
                       404: "Check course, assignment and submission IDs.",
                       429: "Quota exceeded. Try again later."}.get(code, "Check the request and account.")
            raise ClassroomError(f"Google request failed ({code}). {message}") from None
        except Exception:
            raise ClassroomError("Request unsuccessful. Check sign-in and network access. "
                                 "Verify any changes in Classroom before retrying.") from None


async def call(fn, *args, write=False, offset=0, limit=None):
    if offset < 0 or (limit is not None and not 1 <= limit <= 500):
        raise ClassroomError("Use a nonnegative offset and a limit from 1 to 500.")
    result = await asyncio.to_thread(_dispatch, fn, args, write)
    if isinstance(result, list):
        if limit is not None or offset:
            end = offset + (limit or 100)
            result = {"items": result[offset:end], "total": len(result),
                      "next_offset": end if end < len(result) else None}
        elif len(result) > 500:
            raise ClassroomError("More than 500 records. Use the corresponding tool with limit and offset.")
    return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, allow_nan=False)


@mcp.tool(annotations=READ)
async def classroom_account() -> str:
    """Verify the signed-in Google identity, active profile, read-only and upload settings."""
    return await call(Classroom.identity)


@mcp.tool(annotations=READ)
async def list_google_courses(offset: int = 0, limit: int | None = None) -> str:
    """List active courses. Set limit for a page with items, total and next_offset."""
    return await call(Classroom.list_courses, offset=offset, limit=limit)


@mcp.tool(annotations=READ)
async def list_google_students(course_id: str, offset: int = 0, limit: int | None = None) -> str:
    """List students in a course. Set limit for a page with next_offset."""
    return await call(Classroom.roster, course_id, "students", offset=offset, limit=limit)


@mcp.tool(annotations=READ)
async def list_google_teachers(course_id: str, offset: int = 0, limit: int | None = None) -> str:
    """List teachers in a course. Set limit for a page with next_offset."""
    return await call(Classroom.roster, course_id, "teachers", offset=offset, limit=limit)


@mcp.tool(annotations=READ)
async def list_google_coursework(course_id: str, offset: int = 0, limit: int | None = None) -> str:
    """List assignments, materials, deadlines in UTC and your submission status, if available."""
    return await call(Classroom.coursework, course_id, offset=offset, limit=limit)


@mcp.tool(annotations=READ)
async def list_google_submissions(course_id: str, coursework_id: str, offset: int = 0,
                                  limit: int | None = None) -> str:
    """List visible submission states, grades, answers and attachment metadata."""
    return await call(Classroom.submissions, course_id, coursework_id, offset=offset, limit=limit)


@mcp.tool(annotations=READ)
async def list_google_announcements(course_id: str, offset: int = 0, limit: int | None = None) -> str:
    """List announcements for this course. Set limit for a page with next_offset."""
    return await call(Classroom.announcements, course_id, offset=offset, limit=limit)


@mcp.tool(annotations=READ)
async def list_upcoming_assignments(course_id: str, offset: int = 0, limit: int | None = None) -> str:
    """List pending work including overdue items, sorted by UTC deadline with undated work last."""
    return await call(Classroom.coursework, course_id, True, offset=offset, limit=limit)


@mcp.tool(annotations=READ)
async def student_agenda(offset: int = 0, limit: int | None = None) -> str:
    """List pending assignments across all active student courses, earliest deadline first."""
    return await call(Classroom.agenda, offset=offset, limit=limit)


@mcp.tool(annotations=WRITE)
async def create_google_coursework(course_id: str, title: str, description: str | None = None,
                                   max_points: int = 100, due_date: str | None = None,
                                   due_time: str | None = None, confirmation_token: str | None = None) -> str:
    """Preview an assignment. Use UTC YYYY-MM-DD and HH:MM. Publish only after user approval by
    repeating the same arguments with the preview's confirmation_token. Zero points means ungraded."""
    return await call(actions.create_work, course_id, title, description, max_points, due_date,
                      due_time, confirmation_token, write=True)


@mcp.tool(annotations=WRITE)
async def create_google_announcement(course_id: str, text: str, confirmation_token: str | None = None) -> str:
    """Preview the exact announcement. Publish only after user approval by repeating with confirmation_token."""
    return await call(actions.announce, course_id, text, confirmation_token, write=True)


@mcp.tool(annotations=WRITE)
async def polish_classroom_text(text: str, tone: str = "professional", confirmation_token: str | None = None) -> str:
    """Preview sending text to a configured external LLM. Repeat with confirmation_token after explicit
    consent to receive a draft. This never publishes to Classroom."""
    return await call(polish, text, tone, confirmation_token, write=True)


@mcp.tool(annotations=WRITE)
async def submit_student_assignment(course_id: str, coursework_id: str, file_path: str | None = None,
                                    drive_file_id: str | None = None, attachment_url: str | None = None,
                                    use_existing: bool = False, turn_in: bool = True,
                                    confirmation_token: str | None = None) -> str:
    """Preview one ASSIGNMENT submission. Choose a file_path relative to CLASSROOM_UPLOAD_DIR,
    a Drive file ID, a link, or use_existing for previously attached work. Set turn_in=false to
    attach only. Turning in transfers attached Drive files to the teacher. Show the user every
    attachment and repeat with confirmation_token only after approval. Never retry an uncertain write blindly."""
    return await call(actions.submit, course_id, coursework_id, file_path, drive_file_id,
                      attachment_url, use_existing, turn_in, confirmation_token, write=True)


@mcp.tool(annotations=WRITE)
async def grade_google_submission(course_id: str, coursework_id: str, submission_id: str,
                                  draft_grade: float, assigned_grade: float | None = None,
                                  confirmation_token: str | None = None) -> str:
    """Preview draft and optional assigned grades. Have a teacher review the work and approve the
    score before repeating with confirmation_token. Updating grades does not return work."""
    return await call(actions.grade, course_id, coursework_id, submission_id, draft_grade,
                      assigned_grade, confirmation_token, write=True)


@mcp.resource("googleclassroom://courses")
async def get_courses_resource() -> str:
    """Active courses."""
    return await list_google_courses()


@mcp.resource("googleclassroom://course/{course_id}/coursework")
async def get_coursework_resource(course_id: str) -> str:
    """Course assignments."""
    return await list_google_coursework(course_id)


@mcp.resource("googleclassroom://course/{course_id}/announcements")
async def get_announcements_resource(course_id: str) -> str:
    """Course announcements."""
    return await list_google_announcements(course_id)


@mcp.resource("googleclassroom://course/{course_id}/roster")
async def get_roster_resource(course_id: str) -> str:
    """Course teachers and students."""
    return await call(lambda client: {role: client.roster(course_id, role) for role in ("teachers", "students")})


@mcp.resource("googleclassroom://course/{course_id}/upcoming")
async def get_upcoming_resource(course_id: str) -> str:
    """Pending assignments."""
    return await list_upcoming_assignments(course_id)


@mcp.prompt()
async def grade_submission_prompt(course_id: str, coursework_id: str, student_email: str) -> str:
    """Suggest feedback for a verified, assessable written answer with rubric context."""
    return await call(Classroom.grading_prompt, course_id, coursework_id, student_email)


@mcp.prompt()
async def analyze_student_progress_prompt(course_id: str, student_email: str) -> str:
    """Review one student's progress using filtered course history."""
    return await call(Classroom.progress_prompt, course_id, student_email)


@mcp.prompt()
async def solve_assignment_prompt(course_id: str, coursework_id: str) -> str:
    """Guide the learner through a specific assignment without submitting it."""
    return await call(Classroom.solve_prompt, course_id, coursework_id)


def main():
    parser = argparse.ArgumentParser(description="MCP Classroom stdio server")
    parser.add_argument("--check", action="store_true", help="Check configuration locally without signing in")
    parser.add_argument("--logout", action="store_true", help="Clear the current profile's local token and exit")
    args = parser.parse_args()
    if args.check:
        from pathlib import Path

        oauth = bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)
        folder = Path(settings.CLASSROOM_UPLOAD_DIR).expanduser()
        uploads = bool(settings.CLASSROOM_UPLOAD_DIR and not settings.CLASSROOM_READ_ONLY)
        ready = folder.is_absolute() and folder.is_dir() if uploads else None
        print(json.dumps({
            "desktop_client_configured": oauth,
            "account_check_enabled": bool(settings.CLASSROOM_EMAIL),
            "read_only": settings.CLASSROOM_READ_ONLY,
            "upload_folder_exists": ready,
            "llm_configured": bool(settings.LLM_BASE_URL and settings.LLM_MODEL_ID and settings.LLM_API_KEY),
        }), file=sys.stderr)
        return 0 if oauth and ready is not False else 1
    if args.logout:
        auth.token_path().unlink(missing_ok=True)
        print("Local profile token cleared.", file=sys.stderr)
        return
    mcp.run(transport="stdio")
