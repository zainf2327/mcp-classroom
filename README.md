# MCP Classroom

A local [Model Context Protocol](https://modelcontextprotocol.io/) server for Google Classroom. Check deadlines across courses, inspect submissions, prepare feedback and submit files with a preview before each change. Uses stdio and Python 3.10+.

**Upgrading from 0.1.2?** Supply your own Desktop OAuth client and sign in again. Version 0.2.0 removes the environment debug tool and adds a preview before each change. Existing integrations should pass the returned `confirmation_token` only after user approval.

[PyPI package](https://pypi.org/project/mcp-classroom/) · [Server source](src/mcp_classroom/server.py) · [Package entry point](pyproject.toml)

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

## Install and sign in

1. Create a Google Cloud project, enable **Google Classroom API**, configure the OAuth consent screen and create a [Desktop app OAuth client](https://developers.google.com/identity/protocols/oauth2/native-app). Add your account as a test user if your app is in testing. For local file uploads enable **Google Drive API** in that same project.
2. Create a virtual environment and install the package from PyPI.

```sh
python -m venv .venv
# Activate using .venv/Scripts/Activate.ps1 on Windows or source .venv/bin/activate on Unix
python -m pip install --upgrade mcp-classroom
```

3. Supply `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` through the MCP client's environment or a private `.env` in the server's working directory. The source archive includes an `.env.example` template. Use only a trusted working directory. Keep credentials and tokens out of source control.
4. Add the installed executable to your MCP client. Replace placeholder values and the absolute path. On macOS and Linux the executable is under `.venv/bin/`.

```json
{
  "mcpServers": {
    "google-classroom": {
      "command": "C:/path/to/mcp-classroom/.venv/Scripts/mcp-classroom.exe",
      "env": {
        "GOOGLE_CLIENT_ID": "YOUR_DESKTOP_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET": "YOUR_DESKTOP_CLIENT_SECRET",
        "CLASSROOM_EMAIL": "student@example.edu",
        "CLASSROOM_PROFILE": "school",
        "CLASSROOM_UPLOAD_DIR": "C:/Users/Student/ClassroomOutbox"
      }
    }
  }
}
```

5. Run `mcp-classroom --check` with the same environment to check local settings without printing credential values or signing in. Restart the client and call `classroom_account`. Sign in on the computer running the server. Check the displayed email before working. The loopback flow waits up to two minutes. Allow that much time for the first MCP request. The default `GOOGLE_REDIRECT_URI=http://127.0.0.1:0` selects a free port.

For browsing only, set `CLASSROOM_READ_ONLY=true`. It requests read scopes, disables changes and blocks provider calls. Leave `CLASSROOM_UPLOAD_DIR` unset unless you need local uploads. Choose separate `CLASSROOM_PROFILE` values for separate accounts. Set `CLASSROOM_EMAIL` to reject a login with a different primary email.

Tokens are stored in the current user's `~/.mcp-classroom/` directory by profile, expected email, OAuth client and scopes. Restrict access to this directory using your OS account permissions. After changing settings, restart the server. To switch accounts, run `mcp-classroom --logout` with the same settings before switching. This clears the local profile token. Revoke grants separately in your Google Account. The legacy shared `tokens.json` is ignored.

## Client configuration

These minimal configurations use `uvx mcp-classroom` over stdio. Set the Google credentials in the environment inherited by the server or add the `env` block shown above. For a first session, set `CLASSROOM_READ_ONLY=true`.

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

## Submit a file

Put a copy of your finished work in a **dedicated outbox** on the machine running the server. Keep private files out of that folder. Use a relative path inside the folder. The default limit is 25 MiB per file. Change `CLASSROOM_MAX_FILE_MB` to a value from 1 to 100. Hidden paths, parent traversal, links to filesystem targets and common credential files are rejected.

For example, ask your assistant to preview a submission for the correct course and assignment. The first call to `submit_student_assignment` looks like this.

```json
{
  "course_id": "123",
  "coursework_id": "456",
  "file_path": "week-4/report.pdf",
  "turn_in": true
}
```

Review the account, course ID, assignment, existing attachments, filename and size. On approval, repeat the exact call with the returned `confirmation_token`. Tokens live in the server process, expire after five minutes and are consumed on use. A change to file bytes, target or displayed details requires a new preview. The server uploads a copy using a [resumable Drive upload](https://developers.google.com/workspace/drive/api/guides/manage-uploads), adds the Drive attachment and verifies the attachment list before turn-in. It does not create public sharing links. [Turning in transfers ownership of attached Drive files to the teacher](https://developers.google.com/workspace/classroom/reference/rest/v1/courses.courseWork.studentSubmissions/turnIn).

Choose one input per call.

| Input | Use |
| --- | --- |
| `file_path` | Upload a local copy from the configured outbox |
| `drive_file_id` | Attach an existing Drive file by ID. This can transfer the original file on turn-in. |
| `attachment_url` | Attach an HTTP or HTTPS link. Check access for your teacher. |
| `use_existing: true` | Turn in work already attached after inspecting the preview |

For multiple files, use `turn_in: false` to attach each one, then preview `use_existing: true` with `turn_in: true`. Each change needs its own approval. Google limits submissions to [20 attachments](https://developers.google.com/workspace/classroom/reference/rest/v1/courses.courseWork.studentSubmissions/modifyAttachments). The API must associate the submission with the OAuth developer project. Work created in the Classroom UI or by another project can be blocked. Answer short-answer and multiple-choice questions in Classroom.

If the result is `check_required`, inspect the listed stage, Drive and Classroom before retrying. The last request may have succeeded despite a timeout. Use the returned Drive ID if the copy exists or `use_existing` if already attached. A failed attach can leave a private copy in Drive. Nothing is automatically deleted.

## Tools and examples

| Goal | Tools |
| --- | --- |
| Check the signed-in account | `classroom_account` |
| Find classes and people | `list_google_courses`, `list_google_students`, `list_google_teachers` |
| See assignments and announcements | `list_google_coursework`, `list_google_announcements` |
| Plan deadlines | `student_agenda` for all active student courses, `list_upcoming_assignments` for one course |
| Inspect visible grades, answers and file metadata | `list_google_submissions` |
| Prepare a draft with an external LLM | `polish_classroom_text` |
| Publish exactly the reviewed text | `create_google_coursework`, `create_google_announcement` |
| Submit work or update grades | `submit_student_assignment`, `grade_google_submission` |

List calls accept `limit` (1–500) and `offset` (starting at 0). With a limit, the response contains `items`, `total` and `next_offset`. Without paging, lists of up to 500 records return an array. The agenda includes overdue work and sorts undated work last. Unknown status is never treated as new.

- “Show my overdue work and the next five deadlines across my classes.”
- “Preview attaching my report without turning it in.”
- “Draft a lab announcement, show me the final text and wait for approval.”
- “Compare the submitted text with the rubric and propose feedback for teacher review.”

Assignment dates use UTC `YYYY-MM-DD` and `HH:MM`. A date without a time defaults to 23:59 UTC. Zero maximum points means ungraded. The grade tool updates the draft and optionally the assigned grade. [Returning work](https://developers.google.com/workspace/classroom/reference/rest/v1/courses.courseWork.studentSubmissions/return) is a separate action in Classroom.

All changes and provider requests use the same preview and approval pattern. **Configure the host to require human approval for these tools.** A model with unrestricted tool access can see and reuse a preview token. The token binds reviewed data to a request and cannot establish who approved it.

### Optional LLM drafts

Configure `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL_ID` for an OpenAI-compatible chat completions endpoint over HTTPS or loopback HTTP. Only `polish_classroom_text` sends the text and tone to this provider, after preview. Review the resulting draft separately before publishing it. The MCP host can send any retrieved Classroom data to its own model. Check your institution's rules before sharing student records.

### Resources and prompts

- `googleclassroom://courses`
- `googleclassroom://course/{course_id}/coursework`
- `googleclassroom://course/{course_id}/announcements`
- `googleclassroom://course/{course_id}/roster`
- `googleclassroom://course/{course_id}/upcoming`

Use `solve_assignment_prompt` for guided study, `analyze_student_progress_prompt` for filtered history and `grade_submission_prompt` for feedback on verified text. The grading prompt declines missing or ungraded evidence. Review attachment-only submissions manually. No prompt executes a write.

### Permissions

The server requests read-only course and roster access, profile email access, coursework access for self and students, and announcements access. Read-only mode uses the read-only variants for coursework and announcements. Local uploads add [drive.file](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) for files used by the app. Google account role, project association and school administrator policies still apply.

## Development

From a source checkout, install with `python -m pip install .` or use the locked development environment below.

```sh
uv sync --locked --extra test
uv run --locked --extra test pytest
uv build
uv audit --frozen
```

Tests use fake services and a local stdio handshake. No Google credentials are required. Before releasing, verify interactive consent, an attachment-only upload, turn-in and grading on a disposable assignment created through the same Google Cloud project.

[MIT license](https://opensource.org/license/mit)
