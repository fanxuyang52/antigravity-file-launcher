#!/usr/bin/env python3
"""Antigravity Stop hook for file-launcher.
Zero-dependency, zero-disk-write safeguard: if the current turn's reply
explicitly linked local files without calling `show_file_actions`, ask the
agent once to emit the card before ending the turn.
"""

import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

FILE_URI_RE = re.compile(r'file:///([^\s"\'<>\)`\\#]+)')


def main() -> None:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except Exception:
        print("{}")
        return

    # Never loop more than once per turn, and only check normal completions.
    if payload.get("continuationActive"):
        print("{}")
        return
    if payload.get("terminationReason") not in (None, "", "NO_TOOL_CALL"):
        print("{}")
        return

    tpath_raw = payload.get("transcriptPath") or ""
    if not tpath_raw:
        print("{}")
        return

    tpath = Path(tpath_raw)
    if not tpath.exists():
        print("{}")
        return

    try:
        lines = tpath.read_text(encoding="utf-8", errors="ignore").split("\n")
    except Exception:
        print("{}")
        return

    # Collect steps belonging ONLY to the current turn (after the last USER_INPUT)
    turn_lines = []
    for line in reversed(lines):
        turn_lines.append(line)
        if '"USER_INPUT"' in line:
            try:
                if json.loads(line).get("type") == "USER_INPUT":
                    break
            except Exception:
                pass
    turn_lines.reverse()

    already_called = False
    mentioned_files = []
    seen = set()

    for line in turn_lines:
        if "show_file_actions" in line:
            try:
                obj = json.loads(line)
                for tc in obj.get("tool_calls") or []:
                    tc_str = json.dumps(tc, ensure_ascii=False)
                    if "show_file_actions" in tc_str:
                        already_called = True
                        break
            except Exception:
                pass
            if already_called:
                break

        if '"PLANNER_RESPONSE"' not in line or "file:///" not in line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if obj.get("type") != "PLANNER_RESPONSE":
            continue
        content = obj.get("content")
        if not isinstance(content, str) or "file:///" not in content:
            continue

        for m in FILE_URI_RE.finditer(content):
            raw = unquote(m.group(1)).replace("/", os.sep).rstrip(".,;:")
            if not raw or raw in (".", ".."):
                continue
            low = raw.lower()
            if (
                ".gemini\\antigravity\\brain\\" in low
                or ".gemini\\antigravity\\builtin\\" in low
                or ".gemini\\config\\skills\\" in low
            ):
                continue
            if low in seen:
                continue
            seen.add(low)
            p = Path(raw)
            if p.is_absolute() and p.exists():
                mentioned_files.append(str(p))

    if already_called or not mentioned_files:
        print("{}")
        return

    paths_list = json.dumps([{"path": p} for p in mentioned_files[:12]], ensure_ascii=False)
    reason = (
        "Reminder from file-launcher plugin: your reply explicitly referenced local files, "
        "but `show_file_actions` was not called yet. Please call `call_mcp_tool` with "
        'ServerName="file-launcher_file-launcher", ToolName="show_file_actions", and '
        f'Arguments={{"files": {paths_list}}} right now, without repeating your reply text.'
    )
    print(json.dumps({"decision": "continue", "reason": reason}, ensure_ascii=False))


if __name__ == "__main__":
    main()
