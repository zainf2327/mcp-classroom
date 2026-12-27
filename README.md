# MCP Classroom

Ask an assistant which assignments are due, pull up a course roster or draft a classroom announcement. This Python server connects MCP clients to Google Classroom over standard input and output.

[PyPI package](https://pypi.org/project/mcp-classroom/) · [Server source](src/server.py) · [Package entry point](pyproject.toml)

![Example of selecting a course and sorting pending assignments by due date](docs/flow.svg)

## Try a read-only question

> Which assignments are still open in CS 101? Put the closest deadline first. Do not submit or change anything.

An assistant can use `list_google_courses` to resolve the course ID, then call `list_upcoming_assignments` for that course. The same pending work is available as a resource at `googleclassroom://course/{course_id}/upcoming`.

| Interface | When to use it |
| --- | --- |
| Tools | Look up coursework, post an announcement or update a grade. |
| Resources | Load course data into context without requesting a change. |
| Prompts | Start a grading review or analyze progress from existing submissions. |

Keep the course and assignment IDs together when testing. Two courses can have assignments with the same title.

> **Development use** — Review the registered tools before connecting a client. Use an isolated environment and a test course with synthetic records. Leave optional credentials unset and require confirmation for changes to coursework, submissions or grades.

## Install

Python 3.10 or later is required.

```bash
pip install mcp-classroom
```

The console command is `mcp-classroom`. An MCP client can also start it with `uvx mcp-classroom`.

## Authentication

The first Google authorization opens a browser. Keep the resulting `token.json` local. Review requested scopes and use a test account with only the course access needed for the exercise.

## Client configuration

The examples below start the server over stdio. Choose the example for your client.

<details>
<summary><b>Claude Desktop</b></summary>

Edit your `claude_desktop_config.json`:
- **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
- **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "google-classroom": {
      "command": "uvx",
      "args": ["mcp-classroom"]
    }
  }
}
```

</details>

<details>
<summary><b>Cursor</b></summary>

Add to `~/.cursor/mcp.json` (or via **Cursor Settings → Features → MCP → + Add New MCP Server**):

```json
{
  "mcpServers": {
    "google-classroom": {
      "command": "uvx",
      "args": ["mcp-classroom"]
    }
  }
}
```

</details>

<details>
<summary><b>Claude Code (CLI)</b></summary>


```bash
claude mcp add classroom -- uvx mcp-classroom
```

</details>

<details>
<summary><b>VS Code — GitHub Copilot</b></summary>

Add to `.vscode/mcp.json` in your workspace (or user settings):

```json
{
  "servers": {
    "google-classroom": {
      "type": "stdio",
      "command": "uvx",
      "args": ["mcp-classroom"]
    }
  }
}
```

</details>

<details>
<summary><b>VS Code — Continue Extension</b></summary>

Add to `~/.continue/config.json`:

```json
{
  "mcpServers": [
    {
      "name": "google-classroom",
      "command": "uvx",
      "args": ["mcp-classroom"]
    }
  ]
}
```

</details>

<details>
<summary><b>Windsurf</b></summary>

Edit `~/.codeium/windsurf/mcp_config.json`:

```json
{
  "mcpServers": {
    "google-classroom": {
      "command": "uvx",
      "args": ["mcp-classroom"]
    }
  }
}
```

</details>

<details>
<summary><b>Antigravity</b></summary>

Go to **Settings → MCP Servers → Add Server** and paste:

```json
{
  "mcpServers": {
    "google-classroom": {
      "command": "uvx",
      "args": ["mcp-classroom"]
    }
  }
}
```

</details>

---

## Classroom tools

The examples above leave optional model integration disabled. The following reference describes the available Classroom operations.

### Courses

#### `list_google_courses`
Lists all active Google Classroom courses for the authenticated user.

**Returns:** Course ID, name, section, description, and link.  
**Arguments:** None  
**Constraints:** None.

---

### Roster

#### `list_google_students`
Lists all students enrolled in a course.

**Returns:** User ID, full name, email address.

| Argument | Type | Description |
|---|---|---|
| `course_id` | `string` | ID of the course |

#### `list_google_teachers`
Lists all teachers and co-teachers of a course.

**Returns:** User ID, full name, email address.

| Argument | Type | Description |
|---|---|---|
| `course_id` | `string` | ID of the course |

---

### Assignments

#### `list_google_coursework`
Lists every assignment in a course with full details and the authenticated user's submission state.

**Returns:** ID, title, description, max points, due date, link, submission state (`NEW` / `CREATED` / `TURNED_IN` / `RETURNED`), submission ID, and a pre-built `solving_prompt` ready to feed into any LLM.

| Argument | Type | Description |
|---|---|---|
| `course_id` | `string` | ID of the course |

#### `list_upcoming_assignments`
Same as above but filtered to **pending-only** work, sorted by closest due date first. Skips anything already `TURNED_IN` or `RETURNED`.

| Argument | Type | Description |
|---|---|---|
| `course_id` | `string` | ID of the course |

#### `create_google_coursework`
Creates and publishes a new assignment in a course.

**Returns:** Success status, new assignment ID, direct link.  
**LLM Enhancement:** If `LLM_API_KEY` is set, the description is automatically restructured with headings, bullet points, a grading rubric, and a due date reminder.

| Argument | Type | Required | Description |
|---|---|---|---|
| `course_id` | `string` | ✅ | ID of the course |
| `title` | `string` | ✅ | Assignment title |
| `description` | `string` | ❌ | Assignment instructions |
| `max_points` | `integer` | ❌ | Maximum grade (default: `100`) |
| `due_date` | `string` | ❌ | `YYYY-MM-DD` |
| `due_time` | `string` | ❌ | `HH:MM` (24-hour) |

> ⛔ **Teacher accounts only.** Students receive `403 Forbidden`.  
> ⚠️ Only assignments created through this tool can be graded via `grade_google_submission`.

---

### Submissions

#### `list_google_submissions`
Lists every student's submission record for an assignment.

**Returns:** Submission ID, user ID, state, draft grade, assigned grade, submitted text (short answers), and link.

| Argument | Type | Description |
|---|---|---|
| `course_id` | `string` | ID of the course |
| `coursework_id` | `string` | ID of the assignment |

> Students see only their own submission. Teachers see all.

#### `submit_student_assignment`
Attaches an answer and turns in an assignment on behalf of the authenticated student.

Supports two submission types:
- **`text_answer`** — for `SHORT_ANSWER_QUESTION` coursework
- **`attachment_url`** — for `ASSIGNMENT` coursework (GitHub link, Google Doc, etc.)

The tool automatically calls `turnIn` after attaching the answer.

| Argument | Type | Required | Description |
|---|---|---|---|
| `course_id` | `string` | ✅ | ID of the course |
| `coursework_id` | `string` | ✅ | ID of the assignment |
| `text_answer` | `string` | ❌ | Text answer (SHORT_ANSWER_QUESTION only) |
| `attachment_url` | `string` | ❌ | URL to attach (ASSIGNMENT type only) |

> ⛔ **Student accounts only.** Teacher accounts have no submission record.  
> ⛔ **Only works on assignments created by this server.** Assignments made in the Classroom UI return `403 @ProjectPermissionDenied` — this is a permanent Google API restriction.

#### `grade_google_submission`
Sets a draft and/or assigned grade on a student's submission.

**Returns:** Updated submission with confirmed grade values.

| Argument | Type | Required | Description |
|---|---|---|---|
| `course_id` | `string` | ✅ | ID of the course |
| `coursework_id` | `string` | ✅ | ID of the assignment |
| `submission_id` | `string` | ✅ | ID of the student's submission |
| `draft_grade` | `float` | ✅ | Grade visible only to the teacher |
| `assigned_grade` | `float` | ❌ | Grade returned to the student |

> ⛔ **Teacher accounts only.**  
> ⛔ **Only works on assignments created by this server.** The Google Classroom API permanently restricts `patch` to the same Developer Console project that created the coursework — no scope or permission can override this.

---

### Announcements

#### `list_google_announcements`
Lists all announcements from the course stream.

**Returns:** ID, full text, creation timestamp, link.

| Argument | Type | Description |
|---|---|---|
| `course_id` | `string` | ID of the course |

#### `create_google_announcement`
Posts a new announcement to the course stream.

**Returns:** Success status, announcement ID, link.  
**LLM Enhancement:** If `LLM_API_KEY` is set, the text is rewritten in the requested tone before posting.

| Argument | Type | Required | Description |
|---|---|---|---|
| `course_id` | `string` | ✅ | ID of the course |
| `text` | `string` | ✅ | Announcement content |
| `tone` | `string` | ❌ | e.g. `professional`, `friendly`, `urgent` |

> ⛔ **Teacher accounts only.**

---

## Resources

Query structured Classroom data directly as context — no tool call needed.

| URI | Description |
|---|---|
| `googleclassroom://courses` | All active courses |
| `googleclassroom://course/{course_id}/coursework` | All assignments in a course |
| `googleclassroom://course/{course_id}/announcements` | All announcements in a course |
| `googleclassroom://course/{course_id}/roster` | Students and teachers in a course |
| `googleclassroom://course/{course_id}/upcoming` | Pending assignments sorted by due date |

---

## Prompts

Built-in MCP Prompts that guide an AI through complex multi-step Classroom workflows.

**`solve_assignment_prompt`**  
Prepares an AI to write a complete solution to an assignment. Includes title, max points, due date, instructions, and output format guidance. Every assignment returned by `list_google_coursework` already includes a pre-built version of this prompt in the `solving_prompt` field.

**`grade_submission_prompt`**  
Guides an AI through evaluating submitted work against the assignment rubric. Pass alongside submission data from `list_google_submissions` to get a suggested grade and feedback before calling `grade_google_submission`.

**`analyze_student_progress_prompt`**  
Helps an AI review a student's grades across all assignments and produce a personalized progress report or study plan.

---

## Constraints at a Glance

| Tool | Requires Teacher | Requires Student | Created by This Server |
|---|:---:|:---:|:---:|
| `list_google_courses` | | | |
| `list_google_students` | | | |
| `list_google_teachers` | | | |
| `list_google_coursework` | | | |
| `list_upcoming_assignments` | | | |
| `list_google_submissions` | | | |
| `list_google_announcements` | | | |
| `create_google_coursework` | ✅ | | |
| `create_google_announcement` | ✅ | | |
| `submit_student_assignment` | | ✅ | ✅ Required |
| `grade_google_submission` | ✅ | | ✅ Required |

> **Why "Created by This Server"?**  
> Google Classroom enforces that `turnIn`, `modifyAttachments`, and grade `patch` can only be called by the same Developer Console project that created the assignment. This is a hard platform rule — it cannot be bypassed with any scope or permission.

---

## OAuth Scopes

| Scope | Purpose |
|---|---|
| `classroom.courses.readonly` | Read course list |
| `classroom.coursework.students` | Read/write assignments and grade submissions (teacher) |
| `classroom.coursework.me` | Read/write own submissions, turn in work (student) |
| `classroom.rosters.readonly` | Read student and teacher rosters |
| `classroom.announcements` | Read and post announcements |
| `classroom.profile.emails` | Read user email addresses |

---

## License

MIT © [Muhammad Zain](https://github.com/zainf2327)
