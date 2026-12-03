# Linux core A/B

`eval-linux.yml` builds `examples/linux-scenarios` on an Ubuntu runner, crashes or hangs it once
per scenario, and asks Claude (Sonnet 5.5) for the root cause of each core three times with the
existing gdb MCP server (`mcp-gdb`, base) and three times with this server (triage). The key
(case to scenario) stays out of the cases. Results land on the `ab-results` branch.
