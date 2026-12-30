"""Source checkout shortcut for python -m src.server."""
from .mcp_classroom.server import main

if __name__ == "__main__":
    raise SystemExit(main())
