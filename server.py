import json
import os
from pathlib import Path
import httpx
from fastapi import FastAPI, Request, HTTPException, Depends, Form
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
TARGET_GUILD_ID = os.getenv("TARGET_GUILD_ID", "").strip()
BOT_API_KEY = os.getenv("API_KEY", "")
ADMIN_KEY = os.getenv("ADMIN_KEY", "2027")
ADMIN_USER_IDS = {
    x.strip() for x in os.getenv("ADMIN_USER_IDS", "").split(",") if x.strip()
}
ADMINISTRATOR = 0x8
MANAGE_GUILD = 0x20

CONFIG_STORE = {}


def require_admin(request: Request):
    api_key = request.headers.get("X-API-Key")
    if BOT_API_KEY and api_key == BOT_API_KEY:
        return True
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401, detail="سجّل دخولك أولاً")
    if user.get("is_admin") or str(user.get("id", "")) in ADMIN_USER_IDS:
        return True
    raise HTTPException(
        status_code=403,
        detail="تحتاج صلاحية Administrator لتعديل الإعدادات",
    )


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request=request, name="index.html", context={})


@app.get("/admin-login", response_class=HTMLResponse)
async def admin_login_page(request: Request):
    return HTMLResponse("""
    <!DOCTYPE html>
    <html lang="ar" dir="rtl">
    <head>
      <meta charset="UTF-8">
      <meta name="viewport" content="width=device-width, initial-scale=1.0">
      <title>تسجيل دخول الأدمن</title>
      <style>
        body { background:#0f172a; color:#f8fafc; font-family:sans-serif; display:flex; align-items:center; justify-content:center; min-height:100vh; margin:0; }
        .card { background:#1e293b; padding:24px; border-radius:14px; width:90%; max-width:360px; box-shadow:0 10px 30px rgba(0,0,0,.4); }
        h2 { margin:0 0 16px; font-size:20px; text-align:center; }
        input { width:100%; box-sizing:border-box; padding:12px; margin:8px 0 14px; border-radius:8px; border:1px solid #334155; background:#0f172a; color:#fff; font-size:15px; }
        button { width:100%; padding:12px; border:0; border-radius:8px; background:#10b981; color:#fff; font-size:16px; font-weight:bold; cursor:pointer; }
        a { display:block; text-align:center; margin-top:12px; color:#38bdf8; text-decoration:none; font-size:14px; }
      </style>
    </head>
    <body>
      <form class="card" method="post" action="/admin-login">
        <h2>🔐 دخول الأدمن</h2>
        <input type="text" name="username" placeholder="اليوزر (مثال: 8rcp)" required>
        <input type="password" name="key" placeholder="مفتاح الدخول" required>
        <button type="submit">دخول كآدمن</button>
        <a href="/">رجوع للوحة</a>
      </form>
    </body>
    </html>
    """)


@app.post("/admin-login")
async def admin_login_submit(request: Request, username: str = Form(...), key: str = Form(...)):
    if key.strip() != ADMIN_KEY:
        return HTMLResponse(
            "<h3 style='font-family:sans-serif;text-align:center;margin-top:40px;color:#ef4444;'>❌ المفتاح غير صحيح</h3>"
            "<p style='text-align:center;'><a href='/admin-login'>رجوع</a></p>",
            status_code=403,
        )
    request.session["user"] = {
        "id": username.strip(),
        "username": username.strip(),
        "is_admin": True,
    }
    return RedirectResponse("/", status_code=303)


@app.get("/login")
def login():
    if not CLIENT_ID:
        return RedirectResponse("/admin-login")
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

    user_id = str(user.get("id", ""))
    is_admin = user_id in ADMIN_USER_IDS

    for g in guilds:
        gid = str(g.get("id", ""))
        if TARGET_GUILD_ID and gid != TARGET_GUILD_ID:
            continue
        perms = int(g.get("permissions", 0))
        if g.get("owner") or (perms & ADMINISTRATOR) == ADMINISTRATOR or (perms & MANAGE_GUILD) == MANAGE_GUILD:
            is_admin = True
            if TARGET_GUILD_ID:
                break

    request.session["user"] = {
        "id": user_id,
        "username": user.get("username", "user"),
        "is_admin": is_admin,
    }
    return RedirectResponse("/")


@app.get("/api/me")
def get_me(request: Request):
    user = request.session.get("user")
    if not user:
        return {"logged_in": False, "is_admin": False}
    is_admin = bool(user.get("is_admin")) or str(user.get("id", "")) in ADMIN_USER_IDS
    return {"logged_in": True, **user, "is_admin": is_admin}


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
