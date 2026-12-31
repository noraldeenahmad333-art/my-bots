import json
import os
import httpx
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

app = FastAPI(title="TAHRAN COMMUNITY Dashboard")

app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SESSION_SECRET", "change-this-secret-in-render"),
    same_site="lax",
    https_only=True,
)

if os.path.isdir("static"):
    app.mount("/static", StaticFiles(directory="static"), name="static")

templates = Jinja2Templates(directory="templates")

CLIENT_ID = os.getenv("DISCORD_CLIENT_ID", "")
CLIENT_SECRET = os.getenv("DISCORD_CLIENT_SECRET", "")
REDIRECT_URI = os.getenv("DISCORD_REDIRECT_URI", "https://my-bots-ctkm.onrender.com/callback")
TARGET_GUILD_ID = os.getenv("TARGET_GUILD_ID", "")
BOT_API_KEY = os.getenv("API_KEY", "")
ADMINISTRATOR = 0x8

CONFIG_STORE = {}


def require_admin(request: Request):
    api_key = request.headers.get("X-API-Key")
    if BOT_API_KEY and api_key == BOT_API_KEY:
        return True
    user = request.session.get("user")
    if not user or not user.get("is_admin"):
        raise HTTPException(
            status_code=403,
            detail="تحتاج صلاحية Administrator في السيرفر لتعديل الإعدادات",
        )
    return True


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request=request, name="index.html", context={})


@app.get("/login")
def login():
    if not CLIENT_ID:
        raise HTTPException(status_code=500, detail="DISCORD_CLIENT_ID غير مضبوط")
    url = (
        "https://discord.com/api/oauth2/authorize"
        f"?client_id={CLIENT_ID}"
        f"&redirect_uri={REDIRECT_URI}"
        "&response_type=code"
        "&scope=identify%20guilds"
    )
    return RedirectResponse(url)


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/")


@app.get("/callback")
async def callback(request: Request, code: str):
    async with httpx.AsyncClient(timeout=15) as client:
        token_res = await client.post(
            "https://discord.com/api/oauth2/token",
            data={
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": REDIRECT_URI,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if token_res.status_code != 200:
            raise HTTPException(status_code=400, detail="فشل تبادل رمز Discord OAuth2")

        access_token = token_res.json().get("access_token")
        headers = {"Authorization": f"Bearer {access_token}"}

        user_res = await client.get("https://discord.com/api/users/@me", headers=headers)
        guilds_res = await client.get("https://discord.com/api/users/@me/guilds", headers=headers)
        if user_res.status_code != 200 or guilds_res.status_code != 200:
            raise HTTPException(status_code=400, detail="تعذر جلب بيانات الحساب أو السيرفرات")

        user = user_res.json()
        guilds = guilds_res.json()

    is_admin = False
    for g in guilds:
        if str(g.get("id")) == str(TARGET_GUILD_ID):
            perms = int(g.get("permissions", 0))
            if g.get("owner") or (perms & ADMINISTRATOR) == ADMINISTRATOR:
                is_admin = True
            break

    request.session["user"] = {
        "id": str(user.get("id", "")),
        "username": user.get("username", "user"),
        "is_admin": is_admin,
    }
    return RedirectResponse("/")


@app.get("/api/me")
def get_me(request: Request):
    user = request.session.get("user")
    if not user:
        return {"logged_in": False, "is_admin": False}
    return {"logged_in": True, **user}


@app.get("/api/config")
def get_config(bot: str = "admin_system"):
    return JSONResponse(CONFIG_STORE.get(bot, {"bot": bot, "commands": {}}))


@app.get("/api/stats")
async def get_stats(bot: str = "admin_system"):
    cfg = CONFIG_STORE.get(bot, {"bot": bot, "commands": {}})
    cfg_file = Path("config.json")
    file_cfg = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    protection = cfg.get("protection") or file_cfg.get("protection") or {}
    merged = {**file_cfg, **cfg, "protection": protection}
    return {
        "bot_name": bot,
        "members": merged.get("members", 0),
        "online": merged.get("online", 0),
        "channels": merged.get("channels", 0),
        "roles": merged.get("roles", 0),
        "config": merged,
    }


@app.post("/api/config", dependencies=[Depends(require_admin)])
async def save_config(request: Request):
    payload = await request.json()
    bot_key = payload.get("bot", "admin_system")
    current = dict(CONFIG_STORE.get(bot_key, {"bot": bot_key, "commands": {}}))
    current.update(payload)
    CONFIG_STORE[bot_key] = current

    cfg_file = Path("config.json")
    file_cfg = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    if "protection" in payload:
        file_cfg["protection"] = payload["protection"]
        cfg_file.write_text(json.dumps(file_cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "bot": bot_key}


@app.post("/api/heartbeat")
async def api_heartbeat():
    return {"ok": True}
