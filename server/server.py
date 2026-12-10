#!/usr/bin/env python3
"""Lightweight, zero-dependency MCP App server for quick file running & folder reveal.
Groups conversation files by Antigravity workspace project folders; writes zero logs/cache to disk.
"""

import ctypes
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote

SERVER_NAME = "file-launcher"
SERVER_VERSION = "2.1.0"
PROTOCOL_VERSION = "2025-03-26"

INLINE_URI = "ui://file-launcher/inline.html"
PANEL_URI = "ui://file-launcher/panel.html"
MCP_APP_MIME = "text/html;profile=mcp-app"

EXECUTABLE_EXTS = {
    ".bat",
    ".cmd",
    ".exe",
    ".ps1",
    ".vbs",
    ".msi",
    ".lnk",
    ".com",
}

BASE_DIR = Path(__file__).resolve().parent
AGY_DIR = Path.home() / ".gemini" / "antigravity"
BRAIN_DIR = AGY_DIR / "brain"
SUMMARIES_DB = AGY_DIR / "conversation_summaries.db"

FILE_URI_RE = re.compile(r'file:///([^\s"\'<>\)`\\#]+)')

# In-memory mtime cache so repeated refreshes do zero redundant disk reads
_transcript_cache: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}


def is_executable_path(path: Path) -> bool:
    return path.suffix.lower() in EXECUTABLE_EXTS


def normalize_path(raw: str) -> Path:
    text = (raw or "").strip().strip('"').strip("'")
    if text.lower().startswith("file:///"):
        text = unquote(text[8:])
    elif text.lower().startswith("file://"):
        text = unquote(text[7:])
    text = text.replace("/", os.sep)
    p = Path(text)
    if not p.is_absolute():
        p = Path.cwd() / p
    return p


def _safe_stat_size(p: Path) -> Optional[int]:
    try:
        return p.stat().st_size
    except OSError:
        return None


def describe_file(raw_path: str, label: Optional[str] = None) -> Dict[str, Any]:
    p = normalize_path(raw_path)
    exists = p.exists()
    is_dir = p.is_dir() if exists else False
    executable = (not is_dir) and is_executable_path(p)
    size = _safe_stat_size(p) if (exists and not is_dir) else None
    return {
        "path": str(p),
        "name": label.strip() if label and label.strip() else (p.name or str(p)),
        "dir": str(p.parent),
        "ext": p.suffix.lower(),
        "exists": exists,
        "isDir": is_dir,
        "executable": executable,
        "size": size,
    }


def _extract_files_from_transcript(conv_id: str, max_files: int = 40) -> List[Dict[str, Any]]:
    tpath = BRAIN_DIR / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
    if not tpath.exists():
        return []
    try:
        mtime = tpath.stat().st_mtime
    except OSError:
        return []

    cached = _transcript_cache.get(conv_id)
    if cached and cached[0] == mtime:
        return cached[1]

    files: List[Dict[str, Any]] = []
    try:
        lines = tpath.read_text(encoding="utf-8", errors="ignore").splitlines()
        seen = set()
        for line in reversed(lines):
            if "file:///" not in line:
                continue
            if '"PLANNER_RESPONSE"' not in line and '"USER_INPUT"' not in line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if obj.get("type") not in ("PLANNER_RESPONSE", "USER_INPUT"):
                continue
            content = obj.get("content")
            if not isinstance(content, str) or "file:///" not in content:
                continue

            for m in reversed(list(FILE_URI_RE.finditer(content))):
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
                if not p.is_absolute():
                    continue
                try:
                    if not p.is_file():
                        continue
                except OSError:
                    continue
                files.append(
                    {
                        "path": str(p),
                        "name": p.name,
                        "dir": str(p.parent),
                        "ext": p.suffix.lower(),
                        "exists": True,
                        "isDir": False,
                        "executable": is_executable_path(p),
                        "size": _safe_stat_size(p),
                    }
                )
                if len(files) >= max_files:
                    break
            if len(files) >= max_files:
                break
    except Exception:
        return []

    _transcript_cache[conv_id] = (mtime, files)
    if len(_transcript_cache) > 80:
        _transcript_cache.clear()
    return files


def _parse_workspace_folder(workspace_uris_json: str) -> Tuple[str, str]:
    """Return (folder_name, folder_path) from workspace_uris JSON array."""
    try:
        arr = json.loads(workspace_uris_json or "[]")
        if isinstance(arr, list) and arr:
            uri = str(arr[0])
            if uri.lower().startswith("file:///"):
                decoded = unquote(uri[8:]).replace("/", os.sep).rstrip("\\/")
                p = Path(decoded)
                return (p.name or decoded, decoded)
    except Exception:
        pass
    return ("其他对话", "")


USER_REQ_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.S)


def _fallback_conv_title(conv_id: str) -> str:
    tpath = BRAIN_DIR / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
    try:
        with tpath.open("r", encoding="utf-8", errors="ignore") as f:
            for _ in range(6):
                line = f.readline()
                if not line:
                    break
                if '"USER_INPUT"' not in line and "<USER_REQUEST>" not in line:
                    continue
                obj = json.loads(line)
                content = obj.get("content")
                if isinstance(content, str):
                    m = USER_REQ_RE.search(content)
                    raw = m.group(1) if m else content
                    cleaned = " ".join(raw.split())
                    if cleaned:
                        return cleaned[:32] + ("…" if len(cleaned) > 32 else "")
    except Exception:
        pass
    return f"对话 {conv_id[:8]}"


def get_project_file_groups(
    only_executables: bool = False,
    max_conversations: int = 40,
    max_files_per_conv: int = 40,
) -> Dict[str, Any]:
    groups_order: List[str] = []
    groups_map: Dict[str, Dict[str, Any]] = {}

    rows: List[Tuple[str, str, str]] = []
    if SUMMARIES_DB.exists():
        try:
            db_uri = f"file:{SUMMARIES_DB.as_posix()}?mode=ro"
            conn = sqlite3.connect(db_uri, uri=True, timeout=0.6)
            try:
                rows = conn.execute(
                    "SELECT conversation_id, title, workspace_uris "
                    "FROM conversation_summaries "
                    "WHERE parent_conversation_id = '' "
                    "ORDER BY last_modified_time DESC LIMIT ?",
                    (max_conversations,),
                ).fetchall()
            finally:
                conn.close()
        except Exception:
            rows = []

    for conv_id, raw_title, ws_json in rows:
        extracted = _extract_files_from_transcript(conv_id, max_files=max_files_per_conv)
        if not extracted:
            continue

        filtered = [f for f in extracted if (not only_executables or f["executable"])]
        if not filtered:
            continue

        proj_name, proj_path = _parse_workspace_folder(ws_json)
        group_key = (proj_path or proj_name).lower()

        if group_key not in groups_map:
            groups_order.append(group_key)
            groups_map[group_key] = {
                "id": group_key,
                "name": proj_name,
                "path": proj_path,
                "conversations": [],
            }

        title = (raw_title or "").strip() or _fallback_conv_title(conv_id)
        groups_map[group_key]["conversations"].append(
            {
                "id": conv_id,
                "title": title,
                "files": filtered,
            }
        )

    groups = [groups_map[k] for k in groups_order if groups_map[k]["conversations"]]
    return {"groups": groups}


def run_file_native(raw_path: str) -> Tuple[bool, str]:
    p = normalize_path(raw_path)
    if not p.exists():
        return False, f"文件不存在：{p}"
    if p.is_dir():
        return False, f"目标是文件夹而非可执行文件：{p}"
    if not is_executable_path(p):
        return False, f"不支持直接运行此文件类型 ({p.suffix or '无后缀'})，请使用「在文件夹中显示」。"

    folder = str(p.parent)
    ext = p.suffix.lower()

    try:
        if ext == ".ps1":
            creationflags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010)
            subprocess.Popen(
                [
                    "powershell.exe",
                    "-NoExit",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(p),
                ],
                cwd=folder,
                creationflags=creationflags,
                close_fds=True,
            )
            return True, f"已启动：{p.name}"

        if sys.platform == "win32":
            ret = ctypes.windll.shell32.ShellExecuteW(
                None, "open", str(p), None, folder, 1
            )
            if ret <= 32:
                return False, f"Windows 启动失败（错误码 {ret}）：{p.name}"
            return True, f"已启动：{p.name}"

        subprocess.Popen([str(p)], cwd=folder, close_fds=True)
        return True, f"已启动：{p.name}"
    except Exception as exc:
        return False, f"启动失败：{exc}"


def reveal_in_folder_native(raw_path: str) -> Tuple[bool, str]:
    p = normalize_path(raw_path)
    if not p.exists():
        parent = p.parent
        if parent.exists():
            p = parent
        else:
            return False, f"路径不存在：{p}"

    norm = os.path.normpath(str(p))
    try:
        if sys.platform == "win32":
            if p.is_dir():
                subprocess.Popen(["explorer.exe", norm], close_fds=True)
                return True, f"已打开文件夹：{p.name or norm}"
            cmdline = f'explorer.exe /select,"{norm}"'
            subprocess.Popen(cmdline, close_fds=True)
            return True, f"已在文件夹中显示：{p.name}"
        subprocess.Popen(["xdg-open", str(p if p.is_dir() else p.parent)], close_fds=True)
        return True, f"已打开所在目录：{p.name}"
    except Exception as exc:
        return False, f"打开文件夹失败：{exc}"


_html_cache: Dict[str, Tuple[float, str]] = {}


def read_ui_html(filename: str) -> str:
    p = BASE_DIR / filename
    try:
        mtime = p.stat().st_mtime
    except OSError:
        mtime = 0.0
    cached = _html_cache.get(filename)
    if cached and cached[0] == mtime:
        return cached[1]
    text = p.read_text(encoding="utf-8")
    _html_cache[filename] = (mtime, text)
    return text


TOOLS_SPEC = [
    {
        "name": "show_file_actions",
        "title": "文件快捷操作条",
        "description": (
            "Render a compact inline file card at the end of the reply for files mentioned in the turn. "
            "Executable files (.bat, .cmd, .exe, .ps1, .vbs, .msi, .lnk) get both Run and Reveal in Folder icons; "
            "all other files get Reveal in Folder only. Does not execute anything itself."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "files": {
                    "type": "array",
                    "description": "Files to show in the inline file card.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "path": {
                                "type": "string",
                                "description": "Absolute path (or file:/// URI) to the file.",
                            },
                            "label": {
                                "type": "string",
                                "description": "Optional short display label.",
                            },
                        },
                        "required": ["path"],
                    },
                    "minItems": 1,
                }
            },
            "required": ["files"],
        },
        "_meta": {
            "ui": {
                "resourceUri": INLINE_URI,
                "visibility": ["model", "app"],
            }
        },
    },
    {
        "name": "open_file_launcher",
        "title": "文件启动器",
        "description": (
            "Open the side-pane File Launcher showing collapsible cards grouped by workspace project folder."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
        "_meta": {
            "ui": {
                "resourceUri": PANEL_URI,
                "visibility": ["model", "app"],
            },
            "com.google.antigravity/ui": {
                "entrypoints": [
                    {"type": "aux_pane", "title": "文件启动器"},
                ]
            },
        },
    },
    {
        "name": "run_file",
        "title": "运行文件",
        "description": "App-only: launch an executable file natively in its own working directory.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        "_meta": {"ui": {"visibility": ["app"]}},
    },
    {
        "name": "reveal_in_folder",
        "title": "在文件夹中显示",
        "description": "App-only: open Windows Explorer and select the file.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        "_meta": {"ui": {"visibility": ["app"]}},
    },
    {
        "name": "get_project_files",
        "title": "按工作文件夹获取文件",
        "description": "App-only: list files grouped by workspace project folders.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "onlyExecutables": {"type": "boolean"},
            },
        },
        "_meta": {"ui": {"visibility": ["app"]}},
    },
]

RESOURCES_SPEC = [
    {
        "uri": INLINE_URI,
        "name": "File Launcher Inline Card",
        "description": "Inline file card for quick run and reveal.",
        "mimeType": MCP_APP_MIME,
        "_meta": {"ui": {"prefersBorder": False}},
    },
    {
        "uri": PANEL_URI,
        "name": "File Launcher Side Panel",
        "description": "Side-pane launcher with collapsible project folder cards.",
        "mimeType": MCP_APP_MIME,
        "_meta": {"ui": {"prefersBorder": False}},
    },
]


def handle_tool_call(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name == "show_file_actions":
        raw_files = args.get("files") or []
        items: List[Dict[str, Any]] = []
        seen = set()
        for entry in raw_files:
            if isinstance(entry, str):
                info = describe_file(entry)
            elif isinstance(entry, dict) and entry.get("path"):
                info = describe_file(str(entry["path"]), entry.get("label"))
            else:
                continue
            key = info["path"].lower()
            if key not in seen:
                seen.add(key)
                items.append(info)
        summary = ", ".join(item["name"] for item in items) if items else "无文件"
        return {
            "content": [{"type": "text", "text": f"已显示快捷操作条：{summary}"}],
            "structuredContent": {"files": items},
        }

    if name == "open_file_launcher":
        data = get_project_file_groups(only_executables=False)
        return {
            "content": [
                {
                    "type": "text",
                    "text": f"已打开文件启动器（共 {len(data['groups'])} 个工作文件夹有文件）。",
                }
            ],
            "structuredContent": data,
        }

    if name == "get_project_files":
        only_exec = bool(args.get("onlyExecutables", False))
        data = get_project_file_groups(only_executables=only_exec)
        return {
            "content": [{"type": "text", "text": f"已加载 {len(data['groups'])} 个文件夹"}],
            "structuredContent": data,
        }

    if name == "run_file":
        ok, msg = run_file_native(str(args.get("path", "")))
        return {
            "content": [{"type": "text", "text": msg}],
            "structuredContent": {"ok": ok, "message": msg},
            "isError": not ok,
        }

    if name == "reveal_in_folder":
        ok, msg = reveal_in_folder_native(str(args.get("path", "")))
        return {
            "content": [{"type": "text", "text": msg}],
            "structuredContent": {"ok": ok, "message": msg},
            "isError": not ok,
        }

    return {
        "content": [{"type": "text", "text": f"未知工具：{name}"}],
        "isError": True,
    }


def write_message(payload: Dict[str, Any]) -> None:
    line = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    sys.stdout.buffer.write(line.encode("utf-8"))
    sys.stdout.buffer.flush()


def handle_request(msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    req_id = msg.get("id")
    method = msg.get("method", "")
    params = msg.get("params") or {}

    if method == "initialize":
        client_ver = params.get("protocolVersion") or PROTOCOL_VERSION
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": client_ver,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                },
                "serverInfo": {
                    "name": SERVER_NAME,
                    "version": SERVER_VERSION,
                },
            },
        }

    if method in ("notifications/initialized", "notifications/cancelled"):
        return None

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_SPEC}}

    if method == "tools/call":
        result = handle_tool_call(
            str(params.get("name", "")), params.get("arguments") or {}
        )
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": RESOURCES_SPEC}}

    if method == "resources/read":
        uri = str(params.get("uri", ""))
        if uri == INLINE_URI:
            html = read_ui_html("inline.html")
        elif uri == PANEL_URI:
            html = read_ui_html("panel.html")
        else:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": f"Unknown resource URI: {uri}"},
            }
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": MCP_APP_MIME,
                        "text": html,
                        "_meta": {"ui": {"prefersBorder": False}},
                    }
                ]
            },
        }

    if req_id is None:
        return None

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> None:
    stdin = sys.stdin.buffer
    while True:
        raw = stdin.readline()
        if not raw:
            break
        text = raw.decode("utf-8", errors="replace").strip()
        if not text:
            continue
        try:
            msg = json.loads(text)
        except json.JSONDecodeError:
            continue
        try:
            response = handle_request(msg)
        except Exception as exc:
            if msg.get("id") is not None:
                response = {
                    "jsonrpc": "2.0",
                    "id": msg["id"],
                    "error": {"code": -32603, "message": str(exc)},
                }
            else:
                response = None
        if response is not None:
            write_message(response)


if __name__ == "__main__":
    main()
