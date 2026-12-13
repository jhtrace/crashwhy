# Explore a dump in the desktop app

The desktop app is the [dump viewer](dump-viewer.md) as a native window: no browser, no local
web server. It opens on its own start page, reads the dump on a background thread, and lays
its windows out like a desktop debugger's.

## Install

On Windows, run `crashwhy-setup-<version>.exe` from the
[latest release](https://github.com/jhtrace/crashwhy/releases/latest). It installs for your user
only, with no admin prompt, into `%LOCALAPPDATA%\Programs\crashwhy`, and adds:

- **crashwhy** to the Start menu.
- `.dmp` files opening in crashwhy, if you leave that box ticked. Windows may still ask which
  program to use the first time; pick crashwhy and **Always**.
- `crashwhy.exe`, the [MCP server](crash-dump.md) and browser viewer, for AI clients.

From source, on any system with Qt support:

```bash
uv tool install "crashwhy[gui] @ git+https://github.com/jhtrace/crashwhy"
crashwhy gui                                  # start empty, then File > Open
crashwhy gui ./core --executable ./myapp      # open this dump straight away
```

`crashwhy gui` takes the same options as `crashwhy view` (`--source-dir`, `--symbols`,
`--kind`, `--executable`, `--vmlinux`).

## Open a dump

Use **File > Open** (Ctrl+O), **File > Open with options** (Ctrl+Shift+O) to give source folders
and symbols, a dump from the recent list, or drop a dump on the window. While the debugger reads
the dump a box shows how long it has been working; the first Windows dump can take minutes while
symbols download. If Microsoft's debugger is missing, the app offers to install WinDbg.

## The windows

The windows and what they show are the same as in the
[browser viewer](dump-viewer.md#what-is-on-the-page). Here each is a docked pane: drag its title
to dock it elsewhere or onto another pane to tab them, double-click the title to float it, and
close or reopen it from the **View** tab. **Reset layout** puts everything back. The layout, the
watch list and the script are kept between runs; the recent list and your notes are shared with
the browser viewer.

Only the panes on screen read from the debugger, and what they read is kept per frame, so
clicking back to a frame is instant. A debugger command in Command, or a script, makes those
panes read again.

| Key | Does |
| :-- | :--- |
| Ctrl+O | Open a dump |
| Ctrl+Shift+O | Open with source and symbol options |
| F6 | Command prompt |
| Ctrl+G | Memory address |
