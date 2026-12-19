import json
import os
from pathlib import Path
from typing import Any
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

API_KEY = os.getenv("DASHBOARD_API_KEY", "change-me-secret").strip()
STATE_FILE = Path(os.getenv("STATE_FILE", "/tmp/dashboard_state.json"))
TEMPLATE_FILE = Path(__file__).resolve().parent / "templates" / "index.html"

app = FastAPI(title="Bots Control Panel")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def load_state() -> dict[str, Any]:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {
        "bots": {
            "tickets": {"online": False, "meta": {}, "pending_commands": []},
            "broadcast": {"online": False, "meta": {}, "pending_commands": []},
            "admin_system": {"online": False, "meta": {}, "pending_commands": []},
        }
    }


def save_state(state: dict[str, Any]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def verify_key(x_api_key: str | None) -> None:
    if not x_api_key or x_api_key.strip() != API_KEY:
        raise HTTPException(status_code=401, detail="Unauthorized")


class HeartbeatPayload(BaseModel):
    bot_name: str
    online: bool = True
    meta: dict[str, Any] = {}


class CommandPayload(BaseModel):
    bot_name: str
    command: str
    args: dict[str, Any] = {}


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return TEMPLATE_FILE.read_text(encoding="utf-8")


@app.get("/api/state")
def get_state() -> dict[str, Any]:
    return load_state()


@app.post("/api/heartbeat")
def heartbeat(payload: HeartbeatPayload, x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
    verify_key(x_api_key)
    state = load_state()
    bots = state.setdefault("bots", {})
    entry = bots.setdefault(payload.bot_name, {"pending_commands": []})
    entry["online"] = payload.online
    entry["meta"] = payload.meta
    pending = list(entry.get("pending_commands", []))
    entry["pending_commands"] = []
    save_state(state)
    return {"ok": True, "commands": pending}


@app.post("/api/command")
def queue_command(payload: CommandPayload, x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
    verify_key(x_api_key)
    state = load_state()
    bots = state.setdefault("bots", {})
    entry = bots.setdefault(payload.bot_name, {"online": False, "pending_commands": []})
    entry.setdefault("pending_commands", []).append({"command": payload.command, "args": payload.args})
    save_state(state)
    return {"ok": True}


@app.get("/api/stats")
def api_stats(bot: str = Query(default="admin_system")):
    state = load_state()
    entry = state.get("bots", {}).get(bot, {})
    meta = entry.get("meta", {}) if isinstance(entry, dict) else {}
    return {
        "bot": bot,
        "online": entry.get("online", False),
        "bot_name": meta.get("bot_name", bot),
        "members": meta.get("members", 0),
        "online_members": meta.get("online", 0),
        "channels": meta.get("channels", 0),
        "roles": meta.get("roles", 0),
        "config": meta.get("config", {}),
    }

@app.post("/api/config")
def api_config(payload: dict[str, Any], x_api_key: str | None = Header(default=None)):
    verify_key(x_api_key)
    bot_name = payload.get("bot", payload.get("bot_name", "admin_system"))
    args = {k: v for k, v in payload.items() if k not in ("bot", "bot_name")}
    return queue_command(CommandPayload(bot_name=bot_name, command="update_config", args=args), x_api_key=x_api_key)

@app.post("/api/embed")
def api_embed(payload: dict[str, Any], x_api_key: str | None = Header(default=None)):
    verify_key(x_api_key)
    bot_name = payload.get("bot", payload.get("bot_name", "admin_system"))
    return queue_command(CommandPayload(bot_name=bot_name, command="send_embed", args=payload), x_api_key=x_api_key)
