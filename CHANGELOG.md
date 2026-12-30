# Release notes

## 0.2.0

- Attach local files from a dedicated outbox, Drive files by ID or web links. Stage multiple attachments and review the final turn-in separately.
- Check the active account, switch local profiles, enable read-only mode and view a cross-course student agenda.
- Review every mutation and external LLM call. Tokens are one-use and expire after five minutes.
- Page through Classroom records, report missing status and preserve ungraded coursework. Validate UTC deadlines and grades.
- Remove credential dumping, hardcoded logs and unsupported short-answer writes. Use verified text for grading suggestions.
- Use the `mcp_classroom` package namespace and a tested 1.x MCP SDK range.

### Migration from 0.1.2

Supply a Desktop OAuth client, enable the required APIs and sign in again. Old tokens are ignored. Use the installed `mcp-classroom` executable. Existing `python -m src.server` source checkouts retain a shortcut. Replace automatic announcement tone adjustment with the separate draft tool. Request the study prompt explicitly instead of reading a `solving_prompt` field. Supply `confirmation_token` after reviewing each change. Remove any use of `debug_environment` or `text_answer`.
