"""Entry for `python -m mcp_windbg.desktop` and for the frozen desktop build."""

from mcp_windbg.desktop import main

if __name__ == "__main__":
    raise SystemExit(main())
