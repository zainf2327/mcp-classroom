# -*- coding: utf-8 -*-
from mcp.server.fastmcp import FastMCP
from src.services.google_api import GoogleClassroomClient, format_due_info
from typing import Optional
import json

# Initialize FastMCP server
mcp = FastMCP("Stateless Google Classroom MCP Server")

# ─────────────────────────────────────────────────────────────────────────────
# RESOURCES (Context-providing Endpoints)
# ─────────────────────────────────────────────────────────────────────────────

@mcp.resource("googleclassroom://courses")
def get_courses_resource() -> str:
    """Retrieve the list of active Google Classroom courses."""
    client = GoogleClassroomClient()
    return client.list_courses()

@mcp.resource("googleclassroom://course/{course_id}/coursework")
def get_coursework_resource(course_id: str) -> str:
    """Retrieve coursework assignments for a specific course."""
    client = GoogleClassroomClient()
    return client.list_coursework(course_id=course_id)

@mcp.resource("googleclassroom://course/{course_id}/announcements")
def get_announcements_resource(course_id: str) -> str:
    """Retrieve announcements for a specific course."""
    client = GoogleClassroomClient()
    return client.list_announcements(course_id=course_id)

@mcp.resource("googleclassroom://course/{course_id}/roster")
def get_roster_resource(course_id: str) -> str:
    """Retrieve student and teacher profiles for a specific course."""
    client = GoogleClassroomClient()
    students = json.loads(client.list_students(course_id=course_id))
    teachers = json.loads(client.list_teachers(course_id=course_id))
    return json.dumps({
        "teachers": teachers,
        "students": students
    }, indent=2, ensure_ascii=False)

@mcp.resource("googleclassroom://course/{course_id}/upcoming")
def get_upcoming_resource(course_id: str) -> str:
    """Retrieve upcoming (due/unfinished) assignments for the student."""
    client = GoogleClassroomClient()
    return client.list_upcoming_assignments(course_id=course_id)


# ─────────────────────────────────────────────────────────────────────────────
# PROMPTS (Pre-designed LLM tasks with context injection)
# ─────────────────────────────────────────────────────────────────────────────

@mcp.prompt()
def grade_submission_prompt(course_id: str, coursework_id: str, student_email: str) -> str:
    """
    Generate a prompt to grade a student submission with full context (rubric, instructions, student text).
    """
    client = GoogleClassroomClient()
    
    # 1. Fetch coursework to find rubric/description
    try:
        cw_list = json.loads(client.list_coursework(course_id))
        coursework = next((cw for cw in cw_list if str(cw["id"]) == coursework_id), None)
    except Exception:
        coursework = None
        
    # 2. Fetch roster to find student userId
    try:
        students = json.loads(client.list_students(course_id))
        student = next((s for s in students if s["email"].lower() == student_email.lower()), None)
        user_id = student["userId"] if student else None
    except Exception:
        user_id = None
        
    # 3. Fetch submissions to find student's text
    submission = None
    if user_id:
        try:
            subs = json.loads(client.list_submissions(course_id, coursework_id))
            submission = next((s for s in subs if s["userId"] == user_id), None)
        except Exception:
            pass
            
    # Build prompt
    title = coursework["title"] if coursework else "Unknown"
    desc = coursework["description"] if coursework else "No instructions provided."
    max_pts = coursework["maxPoints"] if coursework else 100
    sub_text = submission["submitted_text"] if (submission and submission.get("submitted_text")) else "No submission text found (submission may contain attachments or be empty)."
    sub_state = submission["state"] if submission else "NEW"
    
    return f"""You are an experienced academic grader. Grade the student's submission honestly against the assignment instructions.

=== ASSIGNMENT: {title} (Max Points: {max_pts}) ===
Instructions:
{desc}

=== STUDENT SUBMISSION ({student_email}) ===
Submission State: {sub_state}
Content:
{sub_text}

=== GRADING INSTRUCTIONS ===
1. Break down the grade into criteria (e.g. Correctness, Code Quality).
2. Award a final score out of {max_pts}.
3. Provide constructive feedback, highlighting strengths and specific areas to improve.
"""

@mcp.prompt()
def analyze_student_progress_prompt(course_id: str, student_email: str) -> str:
    """
    Generate a prompt to analyze a student's performance trends across all coursework in a course.
    """
    client = GoogleClassroomClient()
    
    # 1. Fetch roster to find student userId and name
    try:
        students = json.loads(client.list_students(course_id))
        student = next((s for s in students if s["email"].lower() == student_email.lower()), None)
        user_id = student["userId"] if student else None
        student_name = student["name"] if student else "Unknown Student"
    except Exception:
        user_id = None
        student_name = "Unknown Student"
        
    # 2. Fetch coursework list
    try:
        coursework_list = json.loads(client.list_coursework(course_id))
    except Exception:
        coursework_list = []
        
    # 3. Fetch submissions for each coursework to compile history
    history = []
    if user_id:
        for cw in coursework_list:
            try:
                subs = json.loads(client.list_submissions(course_id, cw["id"]))
                sub = next((s for s in subs if s["userId"] == user_id), None)
                if sub:
                    history.append({
                        "assignment_title": cw["title"],
                        "max_points": cw["maxPoints"],
                        "submission_state": sub["state"],
                        "draft_grade": sub.get("draftGrade"),
                        "assigned_grade": sub.get("assignedGrade")
                    })
            except Exception:
                pass

    history_text = json.dumps(history, indent=2, ensure_ascii=False) if history else "No submission history found."
    
    return f"""You are an expert educational tutor. Analyze the following student's performance trends and outline a study plan.

=== STUDENT PROFILE ===
Name: {student_name}
Email: {student_email}

=== COURSEWORK SUBMISSIONS HISTORY ===
{history_text}

=== ANALYSIS INSTRUCTIONS ===
1. Review the submission states and grades.
2. Outline the student's strengths and identify conceptual areas where they might be lagging.
3. Suggest a personalized study plan with 3 actionable remediation steps.
4. Recommend next steps for the teacher to support this student (e.g. 1-on-1 tutoring, extra practice).
"""

@mcp.prompt()
def solve_assignment_prompt(course_id: str, coursework_id: str) -> str:
    """
    Generate a prompt to solve a coursework assignment with full instructions and submission details.
    """
    client = GoogleClassroomClient()
    
    try:
        cw_list = json.loads(client.list_coursework(course_id))
        coursework = next((cw for cw in cw_list if str(cw["id"]) == coursework_id), None)
    except Exception:
        coursework = None
        
    title = coursework["title"] if coursework else "Unknown Assignment"
    desc = coursework["description"] if coursework else "No description/instructions provided."
    max_pts = coursework["maxPoints"] if coursework else 100
    
    due_date = coursework.get("due_date") if coursework else None
    due_time = coursework.get("due_time") if coursework else None
    due_info = format_due_info(due_date, due_time)
            
    return f"""You are an exceptionally thorough student. Solve the following assignment to the best of your ability.
 
=== ASSIGNMENT: {title} (Max Points: {max_pts}) ===
Due: {due_info}
Instructions:
{desc}

=== SUBMISSION INSTRUCTIONS ===
1. Read the instructions carefully.
2. Formulate your solution in full.
3. Your solution will be submitted back to the student submission tool.
"""


# ─────────────────────────────────────────────────────────────────────────────
# TOOLS (Actionable APIs)
# ─────────────────────────────────────────────────────────────────────────────

@mcp.tool()
def list_google_courses() -> str:
    """
    List all active Google Classroom courses where you are a teacher or student.
    
    Returns a JSON array of courses with their IDs, names, sections, and links.
    """
    client = GoogleClassroomClient()
    return client.list_courses()

@mcp.tool()
def list_google_students(course_id: str) -> str:
    """
    List all students enrolled in a specific Google Classroom course.
    
    Args:
        course_id: The unique Google Classroom Course ID.
    """
    client = GoogleClassroomClient()
    return client.list_students(course_id=course_id)

@mcp.tool()
def list_google_teachers(course_id: str) -> str:
    """
    List all teachers in a specific Google Classroom course.
    
    Args:
        course_id: The unique Google Classroom Course ID.
    """
    client = GoogleClassroomClient()
    return client.list_teachers(course_id=course_id)

@mcp.tool()
def list_google_coursework(course_id: str) -> str:
    """
    List all coursework (assignments) registered in a Google Classroom course.
    
    Args:
        course_id: The unique Google Classroom Course ID.
    """
    client = GoogleClassroomClient()
    return client.list_coursework(course_id=course_id)

@mcp.tool()
def list_google_submissions(course_id: str, coursework_id: str) -> str:
    """
    List all student submissions for a specific coursework assignment.
    
    Args:
        course_id: The unique Google Classroom Course ID.
        coursework_id: The unique Google Classroom Coursework ID.
    """
    client = GoogleClassroomClient()
    return client.list_submissions(course_id=course_id, coursework_id=coursework_id)

@mcp.tool()
def list_google_announcements(course_id: str) -> str:
    """
    List all announcements posted in a Google Classroom course.
    
    Args:
        course_id: The unique Google Classroom Course ID.
    """
    client = GoogleClassroomClient()
    return client.list_announcements(course_id=course_id)

@mcp.tool()
def list_upcoming_assignments(course_id: str) -> str:
    """
    List all upcoming coursework assignments for the current authenticated student in a course.
    Filters out already submitted or graded coursework, appends a 'solving_prompt', and sorts by due date.
    
    Args:
        course_id: The unique Google Classroom Course ID.
    """
    client = GoogleClassroomClient()
    return client.list_upcoming_assignments(course_id=course_id)

@mcp.tool()
def create_google_coursework(
    course_id: str,
    title: str,
    description: Optional[str] = None,
    max_points: int = 100,
    due_date: Optional[str] = None,
    due_time: Optional[str] = None
) -> str:
    """
    Create a new coursework (assignment) in a Google Classroom course.
    If LLM settings are configured, the description will be automatically polished and formatted.
    
    Args:
        course_id: The unique Google Classroom Course ID.
        title: The title of the assignment.
        description: Optional details or instructions for the assignment.
        max_points: The maximum score achievable (default: 100).
        due_date: Optional due date in YYYY-MM-DD format (e.g. 2026-06-30).
        due_time: Optional due time in HH:MM format (e.g. 23:59).
    """
    client = GoogleClassroomClient()
    return client.create_coursework(
        course_id=course_id,
        title=title,
        description=description,
        max_points=max_points,
        due_date=due_date,
        due_time=due_time
    )

@mcp.tool()
def create_google_announcement(course_id: str, text: str, tone: Optional[str] = None) -> str:
    """
    Post a new text announcement in a Google Classroom course.
    If LLM settings are configured, the announcement text will be automatically polished.
    
    Args:
        course_id: The unique Google Classroom Course ID.
        text: The message body of the announcement.
        tone: Optional tone for polishing (e.g. professional, encouraging, formal).
    """
    client = GoogleClassroomClient()
    return client.create_announcement(course_id=course_id, text=text, tone=tone)

@mcp.tool()
def submit_student_assignment(
    course_id: str,
    coursework_id: str,
    text_answer: Optional[str] = None,
    attachment_url: Optional[str] = None
) -> str:
    """
    Submit a solution (short answer text or link attachment) and turn in the assignment.
    
    Args:
        course_id: The unique Google Classroom Course ID.
        coursework_id: The unique Google Classroom Coursework ID.
        text_answer: For SHORT_ANSWER_QUESTION coursework type.
        attachment_url: For ASSIGNMENT coursework type (e.g. link to a public gist or document).
    """
    client = GoogleClassroomClient()
    return client.submit_student_assignment(
        course_id=course_id,
        coursework_id=coursework_id,
        text_answer=text_answer,
        attachment_url=attachment_url
    )

@mcp.tool()
def grade_google_submission(
    course_id: str,
    coursework_id: str,
    submission_id: str,
    draft_grade: float,
    assigned_grade: Optional[float] = None
) -> str:
    """
    Grade a student submission in Google Classroom.
    
    Updates the draft grade and optionally the assigned grade for a student submission.
    
    Args:
        course_id: The unique Google Classroom Course ID.
        coursework_id: The unique Google Classroom Coursework ID.
        submission_id: The student's Submission ID.
        draft_grade: The draft score to assign (visible only to teachers).
        assigned_grade: Optional score to return/assign directly to the student.
    """
    client = GoogleClassroomClient()
    return client.grade_submission(
        course_id=course_id,
        coursework_id=coursework_id,
        submission_id=submission_id,
        draft_grade=draft_grade,
        assigned_grade=assigned_grade
    )

@mcp.tool()
def debug_environment() -> str:
    """
    Debug tool to dump relevant environment variables and settings.
    """
    import os
    from src.config import settings
    
    env_vars = {}
    for k, v in os.environ.items():
        if k.startswith("LLM_") or k.startswith("GOOGLE_"):
            env_vars[k] = v
            
    return json.dumps({
        "settings.LLM_API_KEY": settings.LLM_API_KEY,
        "settings.LLM_BASE_URL": settings.LLM_BASE_URL,
        "settings.LLM_MODEL_ID": settings.LLM_MODEL_ID,
        "os.environ_filtered": env_vars
    }, indent=2)

def main():
    mcp.run(transport="stdio")

if __name__ == "__main__":
    # Run the server under local Stdio transport
    main()
