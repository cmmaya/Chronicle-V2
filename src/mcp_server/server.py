"""Chronicle MCP server (BU187): lets coding agents read your sessions.

Started by the agent (``chronicle --mcp``) and speaks the Model Context Protocol
over stdio: newline-delimited JSON-RPC 2.0 on stdin/stdout. It is a small
hand-written implementation, so no extra dependency is needed.

Rules: local only, read-only (the database is opened with SQLite ``mode=ro``
and ``query_only``), off by default, no write tools, every result capped in
size, stdout carries protocol messages only (logs go to stderr).

Preferences (``preferences.json``, edited from Settings by BU188):
- ``mcp_enabled`` (bool, default False)
- ``mcp_tools`` (list of tool names, default: all)
- ``mcp_allow_transcripts`` (bool, default False): whether transcript text,
  not only summaries, can be read.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..assistant.tools import AssistantRetrievalTools
from ..storage.database import Database

logger = logging.getLogger(__name__)

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "chronicle"
MAX_RESULT_CHARS = 20000
MAX_ITEMS = 50
MAX_TRANSCRIPT_LINES = 200
ENABLE_HINT = ("Chronicle's MCP server is turned off. Turn it on in Chronicle "
               "(Settings > Connect to Claude Code / Codex), then restart this client.")

PREF_ENABLED = "mcp_enabled"
PREF_TOOLS = "mcp_tools"
PREF_TRANSCRIPTS = "mcp_allow_transcripts"

_SESSION_PROP = {"type": ["integer", "string"],
                 "description": "Session id, or part of the session name (newest match wins)."}

TOOL_DEFS: Dict[str, Dict[str, Any]] = {
    "search_sessions": {
        "description": "Search meeting and lecture sessions by text (names, summaries, and "
                       "transcripts when allowed).",
        "properties": {"query": {"type": "string"},
                       "folder": {"type": "integer", "description": "Optional folder id."},
                       "limit": {"type": "integer", "description": "Max results (up to 50)."}},
        "required": ["query"],
    },
    "list_sessions": {
        "description": "List sessions, newest first.",
        "properties": {"folder": {"type": "integer", "description": "Optional folder id."},
                       "since": {"type": "string",
                                 "description": "Only sessions starting on/after this date (YYYY-MM-DD)."},
                       "limit": {"type": "integer", "description": "Max results (up to 50)."}},
        "required": [],
    },
    "get_summary": {
        "description": "Get the summaries of a session.",
        "properties": {"session": _SESSION_PROP},
        "required": ["session"],
    },
    "get_transcript": {
        "description": "Get a session transcript (needs transcript access in Chronicle). "
                       "from/to are seconds from the session start; at most 200 lines per call.",
        "properties": {"session": _SESSION_PROP,
                       "from": {"type": "number"}, "to": {"type": "number"}},
        "required": ["session"],
    },
    "ask_session": {
        "description": "Return the passages of one session most relevant to a question "
                       "(summaries, plus transcript lines when allowed). Chronicle does not "
                       "answer; use the passages to answer.",
        "properties": {"session": _SESSION_PROP, "question": {"type": "string"}},
        "required": ["session", "question"],
    },
    "list_screenshots": {
        "description": "List the screenshots of a session with their descriptions.",
        "properties": {"session": _SESSION_PROP},
        "required": ["session"],
    },
    "get_action_items": {
        "description": "Get the action items of a session.",
        "properties": {"session": _SESSION_PROP},
        "required": ["session"],
    },
}
ALL_TOOLS = tuple(TOOL_DEFS)
TRANSCRIPT_TOOLS = frozenset({"get_transcript"})


class ReadOnlyDatabase(Database):
    """The Chronicle database opened so that nothing can be written.

    Connections use SQLite's ``mode=ro`` URI plus ``PRAGMA query_only``; the
    schema is never created or migrated. Reading while the desktop app writes
    works because the file runs in WAL mode.
    """

    def __init__(self, db_path: str):
        super().__init__(db_path)
        if not Path(db_path).is_file():
            raise FileNotFoundError(db_path)

    def _open_connection(self) -> sqlite3.Connection:
        uri = Path(self.db_path).resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = ON")
        with self._lock:
            self._connections.append((threading.current_thread(), conn))
        return conn

    def connect(self) -> sqlite3.Connection:
        self._connected = True
        self._schema_ready = True  # never create or migrate anything
        return self.connection


def load_settings(prefs_path: Optional[Path] = None) -> Dict[str, Any]:
    """Read the MCP preferences; a missing or broken file means 'off'."""
    if prefs_path is None:
        from .. import paths
        prefs_path = paths.preferences_path()
    prefs: Dict[str, Any] = {}
    try:
        with open(prefs_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            prefs = data
    except (OSError, ValueError):
        pass
    tools = prefs.get(PREF_TOOLS)
    if isinstance(tools, list):
        tools = [t for t in tools if t in TOOL_DEFS]
    else:
        tools = list(ALL_TOOLS)
    return {"enabled": prefs.get(PREF_ENABLED) is True,
            "tools": tools,
            "allow_transcripts": prefs.get(PREF_TRANSCRIPTS) is True}


def _cap(text: str, limit: int = MAX_RESULT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n...[truncated: result too long, narrow your request]"


def _limit(value: Any, default: int = 20) -> int:
    try:
        return max(1, min(int(value), MAX_ITEMS))
    except (TypeError, ValueError):
        return default


class ToolError(Exception):
    """A problem the agent should see in plain words."""


class ChronicleMcpServer:
    def __init__(self, db, settings: Dict[str, Any]):
        self._db = db
        self._tools = AssistantRetrievalTools(db)
        self.enabled = bool(settings.get("enabled"))
        self.allow_transcripts = bool(settings.get("allow_transcripts"))
        allowed = settings.get("tools", ALL_TOOLS)
        self.tool_names: List[str] = [
            t for t in ALL_TOOLS
            if self.enabled and t in allowed
            and (self.allow_transcripts or t not in TRANSCRIPT_TOOLS)]

    # ------------------------------------------------------------ protocol
    def tool_list(self) -> List[Dict[str, Any]]:
        return [{"name": n, "description": TOOL_DEFS[n]["description"],
                 "inputSchema": {"type": "object", "properties": TOOL_DEFS[n]["properties"],
                                 "required": TOOL_DEFS[n]["required"]}}
                for n in self.tool_names]

    def handle(self, message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Return the JSON-RPC response for a request, or None for a notification."""
        method = message.get("method")
        msg_id = message.get("id")
        is_request = "id" in message
        try:
            if method == "initialize":
                result = {"protocolVersion": PROTOCOL_VERSION,
                          "capabilities": {"tools": {}},
                          "serverInfo": {"name": SERVER_NAME, "version": "1.0"}}
                if not self.enabled:
                    result["instructions"] = ENABLE_HINT
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.tool_list()}
            elif method == "tools/call":
                result = self._call(message.get("params") or {})
            elif is_request:
                return {"jsonrpc": "2.0", "id": msg_id,
                        "error": {"code": -32601, "message": f"Method not found: {method}"}}
            else:
                return None
        except Exception:  # noqa: BLE001 - never crash the stdio loop
            logger.exception("MCP request failed")
            if not is_request:
                return None
            return {"jsonrpc": "2.0", "id": msg_id,
                    "error": {"code": -32603, "message": "Chronicle could not handle this request."}}
        if not is_request:
            return None
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    def _call(self, params: Dict[str, Any]) -> Dict[str, Any]:
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            if not self.enabled:
                raise ToolError(ENABLE_HINT)
            if name not in self.tool_names:
                raise ToolError(f"The tool '{name}' is not available. It may be turned off in "
                                "Chronicle's settings.")
            if not isinstance(args, dict):
                raise ToolError("Tool arguments must be an object.")
            data = getattr(self, "_tool_" + name)(args)
            text = json.dumps(data, ensure_ascii=False, indent=1, default=str)
            return {"content": [{"type": "text", "text": _cap(text)}], "isError": False}
        except ToolError as exc:
            return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        except ValueError as exc:
            return {"content": [{"type": "text", "text": f"Invalid request: {exc}"}], "isError": True}
        except Exception:  # noqa: BLE001
            logger.exception("MCP tool %s failed", name)
            return {"content": [{"type": "text",
                                 "text": "Chronicle could not read that. Check that the Chronicle "
                                         "data folder is available and try again."}],
                    "isError": True}

    # ------------------------------------------------------------ helpers
    def _resolve(self, ref: Any) -> Dict[str, Any]:
        if isinstance(ref, bool) or ref is None or ref == "":
            raise ToolError("Give a session id or part of its name (see list_sessions).")
        text = str(ref).strip()
        if text.isdigit():
            session = self._db.get_session(int(text))
            if session:
                return session
        needle = text.lower()
        for s in self._db.list_sessions():  # newest first
            if needle in str(s.get("name", "")).lower():
                return s
        raise ToolError(f"No session matches '{text}'. Use list_sessions to see the available ones.")

    @staticmethod
    def _brief(s: Dict[str, Any]) -> Dict[str, Any]:
        return {k: s.get(k) for k in ("id", "name", "start_time", "end_time", "status")}

    @staticmethod
    def _no_error(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if rows and isinstance(rows[0], dict) and "error" in rows[0]:
            raise ToolError("Chronicle could not search right now. Try again in a moment.")
        return rows

    # -------------------------------------------------------------- tools
    def _tool_search_sessions(self, a: Dict[str, Any]) -> Dict[str, Any]:
        query = a.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ToolError("Give a non-empty 'query'.")
        rows = self._no_error(self._tools.find_sessions(
            query, _limit(a.get("limit")), folder_id=a.get("folder")))
        out = []
        for r in rows:
            item = {"id": r["id"], "name": r["name"], "start_time": r["start_time"],
                    "matched_summary": r.get("matched_summary")}
            if self.allow_transcripts:
                item["matched_transcript"] = r.get("matched_transcript")
            out.append(item)
        return {"sessions": out}

    def _tool_list_sessions(self, a: Dict[str, Any]) -> Dict[str, Any]:
        since = None
        if a.get("since"):
            try:
                since = datetime.fromisoformat(str(a["since"])).timestamp()
            except ValueError:
                raise ToolError("'since' must be a date like 2026-03-31.")
        # The retrieval tool caps its own limit at 50; date filtering needs more.
        rows = self._no_error(self._db_sessions(a.get("folder")))
        if since is not None:
            rows = [r for r in rows if (r.get("start_time") or 0) >= since]
        return {"sessions": rows[:_limit(a.get("limit"))]}

    def _db_sessions(self, folder: Any) -> List[Dict[str, Any]]:
        scope = {"folder_id": folder} if folder is not None else {}
        return [{k: r.get(k) for k in ("id", "name", "start_time", "end_time", "status",
                                       "transcription_status", "summary_status")}
                for r in self._db.list_sessions(**scope)]

    def _tool_get_summary(self, a: Dict[str, Any]) -> Dict[str, Any]:
        s = self._resolve(a.get("session"))
        summaries = self._db.get_summaries(s["id"])
        return {"session": self._brief(s),
                "summaries": [{"type": x.get("summary_type"), "content": x.get("content")}
                              for x in summaries[:MAX_ITEMS]]}

    def _tool_get_transcript(self, a: Dict[str, Any]) -> Dict[str, Any]:
        s = self._resolve(a.get("session"))
        start = s.get("start_time") or 0
        lo = a.get("from")
        hi = a.get("to")
        for v in (lo, hi):
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))):
                raise ToolError("'from' and 'to' are seconds from the session start.")
        lines = []
        for t in self._db.get_transcripts(s["id"]):
            offset = (t.get("timestamp") or 0) - start
            if (lo is not None and offset < lo) or (hi is not None and offset > hi):
                continue
            lines.append({"offset_seconds": offset, "speaker": t.get("speaker") or t.get("source"),
                          "text": t.get("text")})
        out = {"session": self._brief(s), "lines": lines[:MAX_TRANSCRIPT_LINES],
               "total_lines_in_range": len(lines)}
        if len(lines) > MAX_TRANSCRIPT_LINES:
            out["note"] = ("More lines follow; call again with 'from' set after the last "
                           "offset_seconds.")
        return out

    def _tool_ask_session(self, a: Dict[str, Any]) -> Dict[str, Any]:
        question = a.get("question")
        if not isinstance(question, str) or not question.strip():
            raise ToolError("Give a non-empty 'question'.")
        s = self._resolve(a.get("session"))
        ctx = self._tools.get_session_context(s["id"], question)
        if "error" in ctx:
            raise ToolError("Chronicle could not read that session. Try again in a moment.")
        out = {"session": self._brief(s),
               "summaries": [{"type": x["summary_type"], "content": x["content"]}
                             for x in ctx["summaries"][:MAX_ITEMS]],
               "screenshots": [{"timestamp": x.get("timestamp"), "description": x.get("description")}
                               for x in ctx["screenshots"][:MAX_ITEMS]]}
        if self.allow_transcripts:
            out["transcript_passages"] = [{"timestamp": x["timestamp"], "text": x["text"]}
                                          for x in ctx["transcripts"][:MAX_ITEMS]]
        else:
            out["note"] = "Transcript passages are hidden; summaries only."
        return out

    def _tool_list_screenshots(self, a: Dict[str, Any]) -> Dict[str, Any]:
        s = self._resolve(a.get("session"))
        shots = self._db.get_screenshots(s["id"])
        return {"session": self._brief(s), "total": len(shots),
                "screenshots": [{"timestamp": x.get("timestamp"), "filepath": x.get("filepath"),
                                 "description": x.get("description")} for x in shots[:MAX_ITEMS]]}

    def _tool_get_action_items(self, a: Dict[str, Any]) -> Dict[str, Any]:
        s = self._resolve(a.get("session"))
        try:  # BU198 table; databases from before schema v12 do not have it
            rows = self._db.list_action_items(s["id"])
        except Exception:  # noqa: BLE001
            rows = []
        if rows:
            return {"session": self._brief(s),
                    "action_items": [{"id": x["id"], "task": x["text"], "owner": x["owner"],
                                      "due_date": x["due_date"], "done": bool(x["done"])}
                                     for x in rows[:MAX_ITEMS]],
                    "note": None}
        items = [x for x in self._db.get_summaries(s["id"])
                 if "action" in str(x.get("summary_type", "")).lower()]
        return {"session": self._brief(s),
                "action_items": [x.get("content") for x in items[:MAX_ITEMS]],
                "note": None if items else "No action items have been generated for this session."}


def serve(server: ChronicleMcpServer, stdin=None, stdout=None) -> None:
    """Run the stdio loop until stdin closes."""
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            response = {"jsonrpc": "2.0", "id": None,
                        "error": {"code": -32700, "message": "Parse error"}}
        else:
            if not isinstance(message, dict):
                response = {"jsonrpc": "2.0", "id": None,
                            "error": {"code": -32600, "message": "Invalid request"}}
            else:
                response = server.handle(message)
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            stdout.flush()


def run(db_path: Optional[str] = None, prefs_path: Optional[Path] = None) -> int:
    """Entry point for ``chronicle --mcp``. Never starts the UI."""
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    if db_path is None:
        from .. import paths
        db_path = str(paths.db_path())
    try:
        db = ReadOnlyDatabase(db_path)
        db.connect()
    except Exception as exc:  # noqa: BLE001
        print("Chronicle has no database to read yet. Open Chronicle and record or import "
              f"a session first. ({type(exc).__name__})", file=sys.stderr)
        return 1
    try:
        serve(ChronicleMcpServer(db, load_settings(prefs_path)))
    finally:
        db.disconnect()
    return 0
