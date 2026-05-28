# -*- coding: utf-8 -*-
import os
import json
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from src.config import settings
from typing import Any, Dict, List, Optional

SCOPES = [
    "https://www.googleapis.com/auth/classroom.courses.readonly",
    "https://www.googleapis.com/auth/classroom.coursework.students",
    "https://www.googleapis.com/auth/classroom.coursework.me",
    "https://www.googleapis.com/auth/classroom.rosters.readonly",
    "https://www.googleapis.com/auth/classroom.announcements",
    "https://www.googleapis.com/auth/classroom.profile.emails"
]

def format_due_info(due_date: Optional[dict], due_time: Optional[dict]) -> str:
    """Safely formats Classroom API dueDate and dueTime dictionaries to a string."""
    if not due_date:
        return "No due date"
    year = due_date.get("year")
    if year is None:
        return "No due date"
    month = due_date.get("month") or 1
    day = due_date.get("day") or 1
    date_str = f"{year}-{month:02d}-{day:02d}"
    
    if due_time:
        hours = due_time.get("hours") or 0
        minutes = due_time.get("minutes") or 0
        return f"{date_str} at {hours:02d}:{minutes:02d}"
    return date_str

def get_credentials() -> Credentials:
    """Retrieve Google OAuth2 credentials using local loopback redirect server, with caching."""
    token_path = os.path.expanduser("~/.mcp-classroom/tokens.json")
    creds = None
    
    if os.path.exists(token_path):
        try:
            creds = Credentials.from_authorized_user_file(token_path, SCOPES)
        except Exception:
            creds = None

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception:
                creds = None
        else:
            creds = None
            
        if not creds:
            if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
                raise ValueError("GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be configured in your .env file.")
                
            client_config = {
                "installed": {
                    "client_id": settings.GOOGLE_CLIENT_ID,
                    "client_secret": settings.GOOGLE_CLIENT_SECRET,
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "redirect_uris": [settings.GOOGLE_REDIRECT_URI]
                }
            }
            # Run local server flow automatically (opens a browser window on the host machine)
            flow = InstalledAppFlow.from_client_config(client_config, SCOPES)
            creds = flow.run_local_server(port=8080)
            
        # Cache credentials
        os.makedirs(os.path.dirname(token_path), exist_ok=True)
        with open(token_path, "w") as token:
            token.write(creds.to_json())
            
    return creds

def call_llm_api(system_prompt: str, user_prompt: str) -> Optional[str]:
    """Call LLM API using urllib to avoid external dependencies. Returns None if LLM is not fully configured."""
    def debug_log(msg):
        with open("C:/Users/zainc/Documents/Projects/mcp-classroom/mcp_debug.log", "a") as f:
            f.write(msg + "\n")

    if not settings.LLM_API_KEY or not settings.LLM_BASE_URL or not settings.LLM_MODEL_ID:
        debug_log(f"Missing config: KEY={'Yes' if settings.LLM_API_KEY else 'No'}, URL={'Yes' if settings.LLM_BASE_URL else 'No'}, MODEL={'Yes' if settings.LLM_MODEL_ID else 'No'}")
        return None
        
    import urllib.request
    import urllib.error
    
    url = f"{settings.LLM_BASE_URL.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.LLM_API_KEY}",
        "Content-Type": "application/json",
        "User-Agent": "mcp-classroom/1.0"
    }
    data = {
        "model": settings.LLM_MODEL_ID,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        "temperature": 0.7
    }
    
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode("utf-8"),
        headers=headers,
        method="POST"
    )
    
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            res_data = json.loads(response.read().decode("utf-8"))
            debug_log(f"API Success: {res_data['choices'][0]['message']['content'][:20]}...")
            return res_data["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8")
        print(f"LLM API Error ({e.code}): {error_body}")
        debug_log(f"HTTPError {e.code}: {error_body}")
        return None
    except Exception as e:
        print(f"Failed to call LLM API: {str(e)}")
        debug_log(f"Exception: {str(e)}")
        return None

class GoogleClassroomClient:
    def __init__(self):
        self.creds = get_credentials()
        self.service = build("classroom", "v1", credentials=self.creds)

    def list_courses(self) -> str:
        """List active courses."""
        result = self.service.courses().list(courseStates="ACTIVE").execute()
        courses = result.get("courses", [])
        formatted = []
        for c in courses:
            formatted.append({
                "id": c.get("id"),
                "name": c.get("name"),
                "section": c.get("section"),
                "description": c.get("descriptionHeading"),
                "link": c.get("alternateLink")
            })
        return json.dumps(formatted, indent=2, ensure_ascii=False)

    def list_students(self, course_id: str) -> str:
        """List students in a course."""
        result = self.service.courses().students().list(courseId=course_id).execute()
        students = result.get("students", [])
        formatted = []
        for s in students:
            profile = s.get("profile", {})
            formatted.append({
                "userId": s.get("userId"),
                "name": profile.get("name", {}).get("fullName"),
                "email": profile.get("emailAddress")
            })
        return json.dumps(formatted, indent=2, ensure_ascii=False)

    def list_teachers(self, course_id: str) -> str:
        """List teachers in a course."""
        result = self.service.courses().teachers().list(courseId=course_id).execute()
        teachers = result.get("teachers", [])
        formatted = []
        for t in teachers:
            profile = t.get("profile", {})
            formatted.append({
                "userId": t.get("userId"),
                "name": profile.get("name", {}).get("fullName"),
                "email": profile.get("emailAddress")
            })
        return json.dumps(formatted, indent=2, ensure_ascii=False)

    def list_coursework(self, course_id: str) -> str:
        """List coursework (assignments) for a course, including student submission status and solving prompts."""
        result = self.service.courses().courseWork().list(courseId=course_id).execute()
        coursework = result.get("courseWork", [])
        
        # Fetch submissions for "me" to check status
        try:
            sub_result = self.service.courses().courseWork().studentSubmissions().list(
                courseId=course_id, courseWorkId="-", userId="me"
            ).execute()
            submissions = sub_result.get("studentSubmissions", [])
            sub_map = {sub.get("courseWorkId"): sub for sub in submissions}
        except Exception:
            sub_map = {}
            
        formatted = []
        for cw in coursework:
            cw_id = cw.get("id")
            sub = sub_map.get(cw_id)
            sub_state = sub.get("state") if sub else "NEW"
            sub_id = sub.get("id") if sub else None
            
            title = cw.get("title", "Untitled Assignment")
            desc = cw.get("description", "No description provided.")
            max_pts = cw.get("maxPoints", 100)
            
            due_date = cw.get("dueDate")
            due_time = cw.get("dueTime")
            due_info = format_due_info(due_date, due_time)
            
            solving_prompt = f"""You are a student preparing to solve this assignment. Analyze the assignment details below and write a complete, high-quality solution.

=== ASSIGNMENT: {title} (Max Points: {max_pts}) ===
Due: {due_info}
Instructions:
{desc}

=== SUBMISSION FORMAT INSTRUCTIONS ===
Your final solution must be returned clearly.
If the assignment requires a short answer, provide your answer clearly.
If the assignment requires a link/url, provide the url (e.g., to a github repository or document).
"""

            formatted.append({
                "id": cw_id,
                "title": title,
                "description": desc,
                "maxPoints": max_pts,
                "due_date": due_date,
                "due_time": due_time,
                "link": cw.get("alternateLink"),
                "submission_state": sub_state,
                "submission_id": sub_id,
                "solving_prompt": solving_prompt
            })
        return json.dumps(formatted, indent=2, ensure_ascii=False)

    def list_upcoming_assignments(self, course_id: str) -> str:
        """
        List all upcoming assignments for the authenticated student in the course.
        Filters out already turned in or graded assignments, appends a 'solving_prompt',
        and sorts by due date.
        """
        result = self.service.courses().courseWork().list(courseId=course_id).execute()
        coursework_list = result.get("courseWork", [])
        
        try:
            sub_result = self.service.courses().courseWork().studentSubmissions().list(
                courseId=course_id, courseWorkId="-", userId="me"
            ).execute()
            submissions = sub_result.get("studentSubmissions", [])
            sub_map = {sub.get("courseWorkId"): sub for sub in submissions}
        except Exception:
            sub_map = {}
            
        upcoming = []
        for cw in coursework_list:
            cw_id = cw.get("id")
            sub = sub_map.get(cw_id)
            sub_state = sub.get("state") if sub else "NEW"
            
            # If already turned in or graded/returned, skip
            if sub_state in ["TURNED_IN", "RETURNED"]:
                continue
                
            title = cw.get("title", "Untitled Assignment")
            desc = cw.get("description", "No description provided.")
            max_pts = cw.get("maxPoints", 100)
            
            due_date = cw.get("dueDate")
            due_time = cw.get("dueTime")
            due_info = format_due_info(due_date, due_time)
            
            solving_prompt = f"""You are a student preparing to solve this assignment. Analyze the assignment details below and write a complete, high-quality solution.

=== ASSIGNMENT: {title} (Max Points: {max_pts}) ===
Due: {due_info}
Instructions:
{desc}

=== SUBMISSION FORMAT INSTRUCTIONS ===
Your final solution must be returned clearly.
If the assignment requires a short answer, provide your answer clearly.
If the assignment requires a link/url, provide the url (e.g., to a github repository or document).
"""

            upcoming.append({
                "id": cw_id,
                "title": title,
                "description": desc,
                "maxPoints": max_pts,
                "due_date": due_date,
                "due_time": due_time,
                "link": cw.get("alternateLink"),
                "submission_state": sub_state,
                "submission_id": sub.get("id") if sub else None,
                "solving_prompt": solving_prompt
            })
            
        def due_sort_key(item):
            d = item.get("due_date")
            t = item.get("due_time")
            if not d:
                return (9999, 12, 31, 23, 59)
            return (
                d.get("year", 9999),
                d.get("month", 12),
                d.get("day", 31),
                t.get("hours", 23) if t else 23,
                t.get("minutes", 59) if t else 59
            )
            
        upcoming.sort(key=due_sort_key)
        return json.dumps(upcoming, indent=2, ensure_ascii=False)

    def list_submissions(self, course_id: str, coursework_id: str) -> str:
        """List student submissions for a specific coursework item."""
        result = self.service.courses().courseWork().studentSubmissions().list(
            courseId=course_id, courseWorkId=coursework_id
        ).execute()
        submissions = result.get("studentSubmissions", [])
        formatted = []
        for sub in submissions:
            formatted.append({
                "id": sub.get("id"),
                "userId": sub.get("userId"),
                "state": sub.get("state"),
                "draftGrade": sub.get("draftGrade"),
                "assignedGrade": sub.get("assignedGrade"),
                "submitted_text": sub.get("shortAnswerSubmission", {}).get("answer") or sub.get("multipleChoiceSubmission", {}).get("answer"),
                "link": sub.get("alternateLink")
            })
        return json.dumps(formatted, indent=2, ensure_ascii=False)

    def list_announcements(self, course_id: str) -> str:
        """List announcements in a course."""
        result = self.service.courses().announcements().list(courseId=course_id).execute()
        announcements = result.get("announcements", [])
        formatted = []
        for ann in announcements:
            formatted.append({
                "id": ann.get("id"),
                "text": ann.get("text"),
                "creation_time": ann.get("creationTime"),
                "link": ann.get("alternateLink")
            })
        return json.dumps(formatted, indent=2, ensure_ascii=False)

    def create_coursework(
        self,
        course_id: str,
        title: str,
        description: Optional[str] = None,
        max_points: int = 100,
        due_date: Optional[str] = None,
        due_time: Optional[str] = None
    ) -> str:
        """Create a new coursework (assignment) item in the course, optionally polishing with LLM."""
        polished_description = description
        
        if description and settings.LLM_API_KEY:
            due_reminder = ""
            if due_date:
                due_reminder = f"\nDue Date: {due_date}"
                if due_time:
                    due_reminder += f" at {due_time}"
                    
            system_prompt = "You are an educational instructional designer. Polish the following assignment description. Structure it beautifully using markdown with headings, bullet points, clear instructions, a grading rubric, and a clear due date reminder if provided. Keep the core instructions intact."
            user_prompt = f"Description: {description}{due_reminder}"
            
            polished = call_llm_api(system_prompt, user_prompt)
            if polished:
                polished_description = polished
                
        body = {
            "title": title,
            "workType": "ASSIGNMENT",
            "state": "PUBLISHED",
            "maxPoints": max_points
        }
        if polished_description:
            body["description"] = polished_description
            
        if due_date:
            try:
                parts = due_date.split("-")
                body["dueDate"] = {
                    "year": int(parts[0]),
                    "month": int(parts[1]),
                    "day": int(parts[2])
                }
            except Exception:
                raise ValueError("due_date must be in YYYY-MM-DD format")
                
        if due_time:
            try:
                parts = due_time.split(":")
                body["dueTime"] = {
                    "hours": int(parts[0]),
                    "minutes": int(parts[1]),
                    "seconds": 0,
                    "nanos": 0
                }
            except Exception:
                raise ValueError("due_time must be in HH:MM format")
                
        res = self.service.courses().courseWork().create(courseId=course_id, body=body).execute()
        return json.dumps({
            "status": "success",
            "message": f"Successfully created assignment '{title}'",
            "id": res.get("id"),
            "link": res.get("alternateLink")
        }, indent=2, ensure_ascii=False)

    def create_announcement(self, course_id: str, text: str, tone: Optional[str] = None) -> str:
        """Create a new course announcement, optionally polishing with LLM."""
        polished_text = text
        
        if settings.LLM_API_KEY:
            tone_str = tone if tone else "professional"
            system_prompt = f"You are an educational communication assistant. Polish the user's announcement to have a {tone_str} tone, ensuring it is clear, engaging, and professional. Keep the core message exactly the same."
            user_prompt = f"Announcement text: {text}"
            
            polished = call_llm_api(system_prompt, user_prompt)
            if polished:
                polished_text = polished
                
        body = {
            "text": polished_text,
            "state": "PUBLISHED"
        }
        res = self.service.courses().announcements().create(courseId=course_id, body=body).execute()
        return json.dumps({
            "status": "success",
            "message": "Successfully posted announcement",
            "id": res.get("id"),
            "link": res.get("alternateLink")
        }, indent=2, ensure_ascii=False)

    def submit_student_assignment(
        self,
        course_id: str,
        coursework_id: str,
        text_answer: Optional[str] = None,
        attachment_url: Optional[str] = None
    ) -> str:
        """
        Allows a student/agent to submit a solution (text answer or link attachment)
        and turn in the assignment.
        """
        res = self.service.courses().courseWork().studentSubmissions().list(
            courseId=course_id,
            courseWorkId=coursework_id,
            userId="me"
        ).execute()
        submissions = res.get("studentSubmissions", [])
        if not submissions:
            raise ValueError(f"No student submission found for coursework {coursework_id}")
            
        submission = submissions[0]
        submission_id = submission["id"]
        
        # Fetch coursework to determine workType
        cw = self.service.courses().courseWork().get(courseId=course_id, id=coursework_id).execute()
        work_type = cw.get("workType")
        
        if text_answer:
            if work_type == "SHORT_ANSWER_QUESTION":
                patch_body = {
                    "shortAnswerSubmission": {
                        "answer": text_answer
                    }
                }
                self.service.courses().courseWork().studentSubmissions().patch(
                    courseId=course_id,
                    courseWorkId=coursework_id,
                    id=submission_id,
                    updateMask="shortAnswerSubmission.answer",
                    body=patch_body
                ).execute()
            else:
                raise ValueError("text_answer is only supported for SHORT_ANSWER_QUESTION coursework. Use attachment_url for ASSIGNMENT coursework.")
                
        if attachment_url:
            if work_type == "ASSIGNMENT":
                body = {
                    "addAttachments": [
                        {
                            "link": {
                                "url": attachment_url
                            }
                        }
                    ]
                }
                self.service.courses().courseWork().studentSubmissions().modifyAttachments(
                    courseId=course_id,
                    courseWorkId=coursework_id,
                    id=submission_id,
                    body=body
                ).execute()
            else:
                raise ValueError("attachment_url is only supported for ASSIGNMENT coursework.")
                
        self.service.courses().courseWork().studentSubmissions().turnIn(
            courseId=course_id,
            courseWorkId=coursework_id,
            id=submission_id,
            body={}
        ).execute()
        
        return json.dumps({
            "status": "success",
            "message": f"Successfully submitted and turned in assignment {coursework_id}",
            "submission_id": submission_id
        }, indent=2, ensure_ascii=False)

    def grade_submission(self, course_id: str, coursework_id: str, submission_id: str, draft_grade: float, assigned_grade: Optional[float] = None) -> str:
        """Grade a student submission (updates draftGrade and optionally assignedGrade)."""
        body = {}
        update_mask = []
        if draft_grade is not None:
            body["draftGrade"] = draft_grade
            update_mask.append("draftGrade")
        if assigned_grade is not None:
            body["assignedGrade"] = assigned_grade
            update_mask.append("assignedGrade")
            
        res = self.service.courses().courseWork().studentSubmissions().patch(
            courseId=course_id,
            courseWorkId=coursework_id,
            id=submission_id,
            updateMask=",".join(update_mask),
            body=body
        ).execute()
        
        return json.dumps({
            "status": "success",
            "message": f"Successfully updated grade for submission {submission_id}",
            "id": res.get("id"),
            "draftGrade": res.get("draftGrade"),
            "assignedGrade": res.get("assignedGrade")
        }, indent=2, ensure_ascii=False)
