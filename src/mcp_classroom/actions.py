"""Reviewed Classroom changes. A preview never calls an external write endpoint."""
import math
import re
from datetime import datetime
from urllib.parse import urlsplit

from .classroom import submission
from .config import ClassroomError
from .review import review
from .uploads import drive_upload, load_file


def _date_fields(day, clock):
    if day is None and clock is None:
        return {}
    if not day or not re.fullmatch(r"\d{4}-\d\d-\d\d", day) or (
        clock is not None and not re.fullmatch(r"\d\d:\d\d", clock)
    ):
        raise ClassroomError("Use YYYY-MM-DD and optional HH:MM in UTC. A time requires a date.")
    try:
        due = datetime.strptime(f"{day} {clock or '23:59'}", "%Y-%m-%d %H:%M")
    except ValueError:
        raise ClassroomError("Invalid UTC calendar date or time.") from None
    return {"dueDate": {"year": due.year, "month": due.month, "day": due.day},
            "dueTime": {"hours": due.hour, "minutes": due.minute}}


def create_work(client, course_id, title, description, max_points, due_date, due_time, confirmation_token):
    if not title.strip() or max_points < 0:
        raise ClassroomError("A title and nonnegative integer maximum are required.")
    body = {"title": title, "workType": "ASSIGNMENT", "state": "PUBLISHED",
            "maxPoints": max_points, **_date_fields(due_date, due_time)}
    if description:
        body["description"] = description
    preview = review(client, "publish_assignment", {"course_id": course_id, "assignment": body}, confirmation_token)
    if preview:
        return preview
    result = client.cw.create(courseId=course_id, body=body).execute()
    return {"status": "published", "id": result["id"], "link": result.get("alternateLink")}


def announce(client, course_id, text, confirmation_token):
    if not text.strip():
        raise ClassroomError("Announcement text is required.")
    body = {"text": text, "state": "PUBLISHED"}
    preview = review(client, "publish_announcement", {"course_id": course_id, "announcement": body}, confirmation_token)
    if preview:
        return preview
    result = client.courses.announcements().create(courseId=course_id, body=body).execute()
    return {"status": "published", "id": result["id"], "link": result.get("alternateLink")}


def _writable(record):
    if not record.get("associatedWithDeveloper"):
        raise ClassroomError("This submission is not associated with the configured Google Cloud project.")


def grade(client, course_id, coursework_id, submission_id, draft_grade, assigned_grade, confirmation_token):
    body = {"draftGrade": draft_grade}
    if assigned_grade is not None:
        body["assignedGrade"] = assigned_grade
    if any(not math.isfinite(x) or x < 0 for x in body.values()):
        raise ClassroomError("Grades must be finite and nonnegative.")
    item = client.assignment(course_id, coursework_id)
    if (item["maxPoints"] or 0) <= 0:
        raise ClassroomError("Cannot grade ungraded coursework.")
    target = {"courseId": course_id, "courseWorkId": coursework_id, "id": submission_id}
    current = client.subs.get(**target).execute()
    _writable(current)
    if current.get("id") != submission_id or current.get("courseWorkId") != coursework_id:
        raise ClassroomError("Submission does not match this assignment.")
    details = {**target, "title": item["title"], "max_points": item["maxPoints"],
               "student": current["userId"], "state": current.get("state"),
               "previous": {key: current.get(key) for key in body}, "grades": body,
               "last_update": current.get("updateTime")}
    preview = review(client, "update_grades_only", details, confirmation_token)
    if preview:
        return preview
    result = client.subs.patch(**target, updateMask=",".join(body), body=body).execute()
    return {"status": "grades_updated", "id": submission_id, "draftGrade": result.get("draftGrade"),
            "assignedGrade": result.get("assignedGrade"), "returned_by_tool": False}


def _attachment(attachment_url, drive_file_id):
    if attachment_url is not None:
        url = urlsplit(attachment_url)
        if (url.scheme not in {"http", "https"} or not url.hostname or url.username is not None
                or any(c.isspace() for c in attachment_url)):
            raise ClassroomError("Provide an HTTP(S) URL without credentials or whitespace.")
        return {"link": {"url": attachment_url}}
    if drive_file_id is not None:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,256}", drive_file_id):
            raise ClassroomError("Provide a Google Drive file ID, not a URL.")
        return {"driveFile": {"id": drive_file_id}}
    return None


def _ids(attachments):
    return [(a.get("driveFile", {}).get("id"), a.get("link", {}).get("url"),
             a.get("youTubeVideo", {}).get("id"), a.get("form", {}).get("formUrl")) for a in attachments]


def submit(client, course_id, coursework_id, file_path, drive_file_id, attachment_url,
           use_existing, turn_in, confirmation_token):
    options = (file_path, drive_file_id, attachment_url)
    if sum(value is not None for value in options) + int(use_existing) != 1 or (use_existing and not turn_in):
        raise ClassroomError("Choose one file_path, drive_file_id, attachment_url, or use_existing with turn_in.")
    attachment = _attachment(attachment_url, drive_file_id)
    item = client.assignment(course_id, coursework_id)
    if item["workType"] != "ASSIGNMENT":
        raise ClassroomError("Only ASSIGNMENT work supports attachments. Answer questions in Classroom.")
    records = client.submissions(course_id, coursework_id, "me")
    if (len(records) != 1 or records[0]["courseWorkId"] != coursework_id
            or records[0]["userId"] != client.me["id"]):
        raise ClassroomError("No unique submission for the signed-in student.")
    current = records[0]
    _writable(current)
    if current["state"] not in {"NEW", "CREATED", "RECLAIMED_BY_STUDENT"}:
        raise ClassroomError("This submission is not open for changes. Check its current state in Classroom.")
    existing = current["attachments"]
    if any(not any(identifiers) for identifiers in _ids(existing)):
        raise ClassroomError("Cannot verify an existing attachment. Review it in Classroom.")
    if use_existing and not existing:
        raise ClassroomError("Cannot turn in an empty submission.")
    if len(existing) >= 20 and not use_existing:
        raise ClassroomError("Attachment limit reached. Check the existing files in Classroom.")
    upload = load_file(file_path) if file_path is not None else None
    target = {"courseId": course_id, "courseWorkId": coursework_id, "id": current["id"]}
    details = {**target, "title": item["title"], "state": current["state"], "existing": existing,
               "add": {"path": file_path, **upload.metadata()} if upload else attachment, "turn_in": turn_in}
    if turn_in:
        details["notice"] = "Turning in transfers ownership of attached Drive files to the teacher."
    preview = review(client, "submit_assignment" if turn_in else "attach_only", details, confirmation_token)
    if preview:
        return preview

    result = {"submission_id": current["id"], "attached": False, "turned_in": False}
    stage = "upload"
    try:
        if upload:
            drive_file_id = drive_upload(client, upload, (course_id, coursework_id, current["id"]))
            attachment = _attachment(None, drive_file_id)
        if drive_file_id:
            result["drive_file_id"] = drive_file_id
        if attachment:
            stage = "attach"
            if _ids([attachment])[0] not in _ids(existing):
                client.subs.modifyAttachments(**target, body={"addAttachments": [attachment]}).execute()
            result["attached"] = True
        if turn_in:
            stage = "verify"
            latest = submission(client.subs.get(**target).execute())
            expected = existing + ([attachment] if attachment else [])
            if (not latest["associatedWithDeveloper"]
                    or latest["state"] not in {"NEW", "CREATED", "RECLAIMED_BY_STUDENT"}
                    or latest["userId"] != client.me["id"] or latest["id"] != current["id"]
                    or latest["courseWorkId"] != coursework_id or not latest["attachments"]
                    or set(_ids(latest["attachments"])) != set(_ids(expected))):
                raise ClassroomError("Submission changed. Review its attachments again.")
            stage = "turn_in"
            client.subs.turnIn(**target, body={}).execute()
            result["turned_in"] = True
    except Exception:
        # A timeout may occur after Google commits a write. Do not repeat it blindly.
        return {**result, "status": "check_required", "unconfirmed_stage": stage,
                "next_step": "Check Drive and Classroom before retrying. For attached work use use_existing. "
                             "For an uploaded copy use drive_file_id. Request a fresh preview."}
    return {**result, "status": "turned_in" if turn_in else "attached"}
