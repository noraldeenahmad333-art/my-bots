import discord
from discord import app_commands
from discord.ext import commands
import json
import os
import re
from datetime import datetime, timezone, timedelta
from difflib import SequenceMatcher

DATA_FILE = "admin_system_data.json"
DEFAULT_PREFIX = "-"
def _load_token() -> str | None:
    val = os.getenv("TOKEN")
    if val and val.strip():
        return val.strip().strip('"').strip("'")
    for env_path in (".env", "/home/container/.env"):
        if os.path.exists(env_path):
            with open(env_path, "r", encoding="utf-8") as ef:
                for line in ef:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    if k.strip() == "TOKEN":
                        return v.strip().strip('"').strip("'")
    return None

TOKEN = _load_token()

DEFAULT_PROMOTION_LEVELS = [
    {
        "from_role_id": 1580702087413506089,
        "to_role_id": 1581292019777802311,
        "required_messages": 500
    },
    {
        "from_role_id": 1581292019777802311,
        "to_role_id": 1580882905717149766,
        "required_messages": 800
    },
    {
        "from_role_id": 1580882905717149766,
        "to_role_id": 1580881061678944296,
        "required_messages": 1200
    },
    {
        "from_role_id": 1580881061678944296,
        "to_role_id": 1580872456309178398,
        "required_messages": 1500
    },
    {
        "from_role_id": 1580872456309178398,
        "to_role_id": 1580870211136000010,
        "required_messages": 2000
    },
    {
        "from_role_id": 1580870211136000010,
        "to_role_id": 1580666524249759898,
        "required_messages": 2500
    }
]


def load_data() -> dict:
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = {}

    data.setdefault("prefixes", {})
    data.setdefault("accepted_roles", {})
    data.setdefault("guild_configs", {})
    data.setdefault("staff_stats", {})
    return data


def save_data(data: dict) -> None:
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)


bot_data = load_data()


def get_guild_config(guild_id: int) -> dict:
    gid = str(guild_id)
    cfg = bot_data["guild_configs"].get(gid)
    if not cfg:
        cfg = {
            "first_staff_role_id": 1580702087413506089,
            "promotion_channel_id": None,
            "promotion_mode": "replace",  # "replace" = يرقّي (يغيّر الرتبة) | "add" = يضيف (يبقي القديمة ويضيف الجديدة)
            "cooldown_days": 2,
            "levels": [dict(lvl) for lvl in DEFAULT_PROMOTION_LEVELS]
        }
        bot_data["guild_configs"][gid] = cfg
        save_data(bot_data)
    else:
        cfg.setdefault("first_staff_role_id", 1580702087413506089)
        cfg.setdefault("promotion_channel_id", None)
        cfg.setdefault("promotion_mode", "replace")
        cfg.setdefault("cooldown_days", 2)
        cfg.setdefault("levels", [dict(lvl) for lvl in DEFAULT_PROMOTION_LEVELS])
    return cfg


def get_staff_record(guild_id: int, user_id: int) -> dict:
    gid = str(guild_id)
    uid = str(user_id)
    bot_data["staff_stats"].setdefault(gid, {})
    rec = bot_data["staff_stats"][gid].get(uid)
    if not rec:
        rec = {
            "messages": 0,
            "promotion_count": 0,
            "last_promotion_at": datetime.now(timezone.utc).isoformat()
        }
        bot_data["staff_stats"][gid][uid] = rec
        save_data(bot_data)
    else:
        rec.setdefault("messages", 0)
        rec.setdefault("promotion_count", 0)
        rec.setdefault("last_promotion_at", datetime.now(timezone.utc).isoformat())
    return rec


def parse_id(raw_text: str) -> int | None:
    if not raw_text:
        return None
    cleaned = re.sub(r"[<@!&#>\s]", "", raw_text.strip())
    if cleaned.isdigit():
        return int(cleaned)
    return None


def _has_ordered_chars(query: str, target: str) -> bool:
    it = iter(target)
    return all(ch in it for ch in query)


def find_best_role(guild: discord.Guild, role_input: str) -> discord.Role | None:
    raw = role_input.strip()
    if not raw:
        return None

    role_id = parse_id(raw)
    if role_id is not None:
        r = guild.get_role(role_id)
        if r:
            return r

    q = raw.lower()
    candidates = [r for r in guild.roles if not r.is_default()]
    if not candidates:
        return None

    exact = discord.utils.find(lambda r: r.name.lower() == q, candidates)
    if exact:
        return exact

    prefix_match = discord.utils.find(lambda r: r.name.lower().startswith(q), candidates)
    if prefix_match:
        return prefix_match

    contains_match = discord.utils.find(lambda r: q in r.name.lower(), candidates)
    if contains_match:
        return contains_match

    best_role = None
    best_score = -1.0

    for r in candidates:
        name_l = r.name.lower()
        ratio = SequenceMatcher(None, q, name_l).ratio()
        ordered_bonus = 0.25 if _has_ordered_chars(q, name_l) else 0.0
        score = ratio + ordered_bonus
        if score > best_score:
            best_score = score
            best_role = r

    if best_role and best_score >= 0.45:
        return best_role
    return None


async def resolve_member(guild: discord.Guild, query: str) -> discord.Member | None:
    if not query:
        return None
    uid = parse_id(query)
    if uid is not None:
        member = guild.get_member(uid)
        if member:
            return member
        try:
            return await guild.fetch_member(uid)
        except discord.NotFound:
            return None

    q = query.strip().lower()
    return discord.utils.find(
        lambda m: m.name.lower() == q or m.display_name.lower() == q,
        guild.members
    )


def format_promotion_mode(mode: str) -> str:
    if mode == "add":
        return "يضيف (تبقى الرتبة السابقة وتُضاف الجديدة)"
    return "يرقّي (يغيّر الرتبة ويزيل السابقة)"


def build_system_settings_embed(guild: discord.Guild, cfg: dict) -> discord.Embed:
    first_role_id = cfg.get("first_staff_role_id")
    first_role_txt = f"<@&{first_role_id}> (`{first_role_id}`)" if first_role_id else "غير محدد"

    promo_ch_id = cfg.get("promotion_channel_id")
    promo_ch_txt = f"<#{promo_ch_id}> (`{promo_ch_id}`)" if promo_ch_id else "غير محدد"

    mode_txt = format_promotion_mode(cfg.get("promotion_mode", "replace"))
    cooldown_days = cfg.get("cooldown_days", 2)
    levels = cfg.get("levels", [])

    lines = [
        f"**• أول رتبة إدارية (ID):** {first_role_txt}",
        f"**• روم إرسال الترقيات (ID):** {promo_ch_txt}",
        f"**• نوع الترقية:** {mode_txt}",
        f"**• مدة الانتظار بين الترقيات:** `{cooldown_days}` يوم",
        f"**• عدد مراحل الترقية المسجلة:** `{len(levels)}` مرحلة",
        "",
        "**📋 سلم الترقيات الحالي بالتفصيل:**"
    ]

    if not levels:
        lines.append("*لا توجد مراحل ترقية مضافة حالياً. اضغط على **إضافة / تعديل مرحلة** لإضافة مرحلة.*")
    else:
        for idx, lvl in enumerate(levels, start=1):
            from_id = lvl.get("from_role_id")
            to_id = lvl.get("to_role_id")
            req_msgs = lvl.get("required_messages", 0)
            from_txt = f"<@&{from_id}> (`{from_id}`)" if from_id else "غير محدد"
            to_txt = f"<@&{to_id}> (`{to_id}`)" if to_id else "غير محدد"
            lines.append(
                f"**{idx}.** من {from_txt} ⬅️ إلى {to_txt}\n"
                f"    ┗ **الرسائل المطلوبة:** `{req_msgs}` رسالة"
            )

    full_desc = "\n".join(lines)
    if len(full_desc) > 4000:
        full_desc = full_desc[:3990] + "\n..."

    embed = discord.Embed(
        title="⚙️ ضبط إعدادات السيستيم والترقيات — إمبراطورية Tehran",
        description=full_desc,
        color=discord.Color.from_rgb(175, 25, 45),
        timestamp=datetime.now(timezone.utc)
    )
    embed.set_footer(text=f"السيرفر: {guild.name} • تحكم كامل بسلم الترقيات ونمط الترقية")
    return embed


def find_applicable_level(member: discord.Member, cfg: dict) -> tuple[int, dict] | None:
    member_role_ids = {r.id for r in member.roles}
    levels = cfg.get("levels", [])
    mode = cfg.get("promotion_mode", "replace")

    if mode == "add":
        # في وضع الإضافة، نبحث عن أول مرحلة يملك رتبتها ولا يملك رتبة الترقية التابعة لها بعد
        for idx, lvl in enumerate(levels):
            has_from = lvl.get("from_role_id") in member_role_ids
            has_to = lvl.get("to_role_id") in member_role_ids
            if has_from and not has_to:
                return idx, lvl

    for idx, lvl in enumerate(levels):
        if lvl.get("from_role_id") in member_role_ids:
            return idx, lvl
    return None


def build_promotion_form_text(
    target_member: discord.Member,
    promo_number: int,
    reason_text: str,
    prev_role: discord.Role | None,
    curr_role: discord.Role,
    proof_text: str
) -> str:
    prev_role_display = prev_role.mention if prev_role else "غير محددة"
    return (
        "**__ الـسلام عـليكم ورحـمـة الله وبـركاتـه __\n"
        "نموذج للترقيات في امبراطورية Tehran \n"
        f"> `-` منشن الشخص : {target_member.mention}\n"
        f"> `-` كم من ترقية : {promo_number}\n"
        f"> `-` سبب الترقية  : {reason_text}\n"
        f">  `-` الرتبة السابقة : {prev_role_display}\n"
        f"> `-` الرتبة الحالية : {curr_role.mention}\n"
        f"> `-` الدليل ( لازم يكون صورة أو انقل الرسالة )  : {proof_text}.**"
    )


async def execute_promotion(
    guild: discord.Guild,
    actor_member: discord.Member,
    target_member: discord.Member,
    cfg: dict,
    source_message: discord.Message | None = None
) -> tuple[bool, str]:
    rec = get_staff_record(guild.id, target_member.id)
    found = find_applicable_level(target_member, cfg)

    if not found:
        return False, f"❌ العضو {target_member.mention} لا يملك أي رتبة مؤهلة للترقية في سلم الترقيات الحالي."

    _, lvl = found
    from_role = guild.get_role(lvl["from_role_id"])
    to_role = guild.get_role(lvl["to_role_id"])
    required_msgs = int(lvl.get("required_messages", 0))
    cooldown_days = int(cfg.get("cooldown_days", 2))
    mode = cfg.get("promotion_mode", "replace")

    if not to_role:
        return False, f"❌ رتبة الترقية (`{lvl['to_role_id']}`) غير موجودة في السيرفر."

    is_admin = bool(actor_member and actor_member.guild_permissions.administrator)
    current_msgs = int(rec.get("messages", 0))
    last_promo_str = rec.get("last_promotion_at")
    now_utc = datetime.now(timezone.utc)

    remaining_days = 0.0
    cooldown_ok = True
    if last_promo_str:
        try:
            last_dt = datetime.fromisoformat(last_promo_str)
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            unlock_dt = last_dt + timedelta(days=cooldown_days)
            if now_utc < unlock_dt:
                cooldown_ok = False
                remaining_days = (unlock_dt - now_utc).total_seconds() / 86400
        except Exception:
            cooldown_ok = True

    msgs_ok = current_msgs >= required_msgs

    if not is_admin and (not msgs_ok or not cooldown_ok):
        reasons = []
        if not msgs_ok:
            reasons.append(f"• الرسائل: `{current_msgs}` / `{required_msgs}` (ينقصه `{required_msgs - current_msgs}` رسالة)")
        if not cooldown_ok:
            reasons.append(f"• المدة الزمنية: لم يكمل `{cooldown_days}` أيام بعد (متبقي تقريباً `{remaining_days:.1f}` يوم)")
        return False, (
            f"❌ {target_member.mention} لا يستوفي شروط الترقية حالياً:\n" + "\n".join(reasons)
        )

    try:
        if mode == "replace" and from_role and from_role in target_member.roles:
            await target_member.remove_roles(from_role, reason="ترقية إدارية - إزالة الرتبة السابقة")
        await target_member.add_roles(to_role, reason="ترقية إدارية - منح رتبة الترقية")
    except discord.Forbidden:
        return False, "❌ ما عندي صلاحية لإدارة الرتب. تأكد أن رتبة البوت أعلى من الرتب المستهدفة."

    new_promo_count = int(rec.get("promotion_count", 0)) + 1
    rec["promotion_count"] = new_promo_count
    rec["messages"] = 0
    rec["last_promotion_at"] = now_utc.isoformat()
    bot_data["staff_stats"][str(guild.id)][str(target_member.id)] = rec
    save_data(bot_data)

    bypass_note = " *(تجاوز الشروط بصلاحية Administrator)*" if (is_admin and (not msgs_ok or not cooldown_ok)) else ""
    mode_note = "إضافة رتبة مع الإبقاء على السابقة" if mode == "add" else "تغيير/استبدال الرتبة"

    promo_ch_id = cfg.get("promotion_channel_id")
    promo_channel = guild.get_channel(int(promo_ch_id)) if promo_ch_id else None

    if isinstance(promo_channel, discord.TextChannel):
        if is_admin and (not msgs_ok or not cooldown_ok):
            reason_str = f"ترقية إدارية عبر {actor_member.mention} (تجاوز الشروط بصلاحية الأدمن)"
        else:
            reason_str = f"إكمال {required_msgs} رسالة ومدة {cooldown_days} أيام"

        if source_message and source_message.attachments:
            proof_str = source_message.attachments[0].url
        elif source_message:
            proof_str = source_message.jump_url
        else:
            proof_str = "تم التحقق عبر نظام الترقيات"

        form_text = build_promotion_form_text(
            target_member=target_member,
            promo_number=new_promo_count,
            reason_text=reason_str,
            prev_role=from_role,
            curr_role=to_role,
            proof_text=proof_str
        )
        try:
            await promo_channel.send(form_text)
        except discord.Forbidden:
            pass

    from_mention = from_role.mention if from_role else f"`{lvl['from_role_id']}`"
    return True, (
        f"🎉 **تمت الترقية بنجاح!**{bypass_note}\n"
        f"• **الإداري:** {target_member.mention}\n"
        f"• **النوع:** {mode_note}\n"
        f"• **من رتبة:** {from_mention}\n"
        f"• **إلى رتبة:** {to_role.mention}\n"
        f"• **الرسائل المحققة:** `{current_msgs}` / `{required_msgs}`"
    )


# ==================== النوافذ والأزرار التفاعلية لضبط الإعدادات ====================

class FirstRoleModal(discord.ui.Modal, title="تحديد أول رتبة إدارية (ID)"):
    role_id_input = discord.ui.TextInput(
        label="ID أول رتبة إدارية",
        placeholder="مثال: 1580702087413506089",
        required=True,
        max_length=50
    )

    def __init__(self, parent_view: "SystemSettingsView"):
        super().__init__()
        self.parent_view = parent_view

    async def on_submit(self, interaction: discord.Interaction):
        rid = parse_id(self.role_id_input.value)
        if rid is None:
            await interaction.response.send_message("❌ يرجى إدخال ID رقمي صحيح للرتبة.", ephemeral=True)
            return

        role = interaction.guild.get_role(rid)
        if not role:
            await interaction.response.send_message(f"❌ لم يتم العثور على رتبة بالـ ID `{rid}` في السيرفر.", ephemeral=True)
            return

        cfg = get_guild_config(interaction.guild.id)
        cfg["first_staff_role_id"] = rid
        bot_data["guild_configs"][str(interaction.guild.id)] = cfg
        save_data(bot_data)

        await interaction.response.edit_message(
            embed=build_system_settings_embed(interaction.guild, cfg),
            view=self.parent_view
        )


class PromotionChannelModal(discord.ui.Modal, title="تحديد روم الترقيات (ID)"):
    channel_id_input = discord.ui.TextInput(
        label="ID روم إرسال استبيان الترقيات",
        placeholder="مثال: 1580702087413506089 أو #الترقيات",
        required=True,
        max_length=50
    )

    def __init__(self, parent_view: "SystemSettingsView"):
        super().__init__()
        self.parent_view = parent_view

    async def on_submit(self, interaction: discord.Interaction):
        cid = parse_id(self.channel_id_input.value)
        if cid is None:
            await interaction.response.send_message("❌ يرجى إدخال ID رقمي صحيح للروم.", ephemeral=True)
            return

        ch = interaction.guild.get_channel(cid)
        if not isinstance(ch, discord.TextChannel):
            await interaction.response.send_message(f"❌ لم يتم العثور على روم كتابي بالـ ID `{cid}`.", ephemeral=True)
            return

        cfg = get_guild_config(interaction.guild.id)
        cfg["promotion_channel_id"] = cid
        bot_data["guild_configs"][str(interaction.guild.id)] = cfg
        save_data(bot_data)

        await interaction.response.edit_message(
            embed=build_system_settings_embed(interaction.guild, cfg),
            view=self.parent_view
        )


class AddOrEditLevelModal(discord.ui.Modal, title="إضافة / تعديل مرحلة ترقية"):
    from_role_input = discord.ui.TextInput(
        label="ID الرتبة الحالية (من)",
        placeholder="مثال: 1580702087413506089",
        required=True,
        max_length=50
    )
    messages_count_input = discord.ui.TextInput(
        label="كم رسالة للترقية؟",
        placeholder="مثال: 500",
        required=True,
        max_length=10
    )
    to_role_input = discord.ui.TextInput(
        label="ID رتبة الترقية اللي بعدها (إلى)",
        placeholder="مثال: 1581292019777802311",
        required=True,
        max_length=50
    )

    def __init__(self, parent_view: "SystemSettingsView"):
        super().__init__()
        self.parent_view = parent_view

    async def on_submit(self, interaction: discord.Interaction):
        from_id = parse_id(self.from_role_input.value)
        to_id = parse_id(self.to_role_input.value)
        msgs_raw = self.messages_count_input.value.strip()

        if from_id is None or to_id is None:
            await interaction.response.send_message("❌ تأكد من كتابة ID رقمي صحيح للرتبتين.", ephemeral=True)
            return

        if not msgs_raw.isdigit() or int(msgs_raw) <= 0:
            await interaction.response.send_message("❌ عدد الرسائل لازم يكون رقماً صحيحاً أكبر من 0.", ephemeral=True)
            return

        cfg = get_guild_config(interaction.guild.id)
        new_entry = {
            "from_role_id": from_id,
            "to_role_id": to_id,
            "required_messages": int(msgs_raw)
        }

        replaced = False
        for i, existing in enumerate(cfg["levels"]):
            if existing.get("from_role_id") == from_id:
                cfg["levels"][i] = new_entry
                replaced = True
                break

        if not replaced:
            cfg["levels"].append(new_entry)

        bot_data["guild_configs"][str(interaction.guild.id)] = cfg
        save_data(bot_data)

        await interaction.response.edit_message(
            embed=build_system_settings_embed(interaction.guild, cfg),
            view=self.parent_view
        )


class SystemSettingsView(discord.ui.View):
    def __init__(self, author_id: int):
        super().__init__(timeout=600)
        self.author_id = author_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("❌ هذا اللوح خاص بمن فتح ضبط الإعدادات.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="تحديد أول رتبة (ID)", style=discord.ButtonStyle.primary, row=0)
    async def set_first_role_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(FirstRoleModal(self))

    @discord.ui.button(label="تحديد روم الترقيات (ID)", style=discord.ButtonStyle.primary, row=0)
    async def set_promo_channel_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(PromotionChannelModal(self))

    @discord.ui.button(label="تبديل: يرقّي / يضيف", style=discord.ButtonStyle.secondary, row=0)
    async def toggle_mode_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        cfg = get_guild_config(interaction.guild.id)
        current_mode = cfg.get("promotion_mode", "replace")
        cfg["promotion_mode"] = "add" if current_mode == "replace" else "replace"
        bot_data["guild_configs"][str(interaction.guild.id)] = cfg
        save_data(bot_data)

        await interaction.response.edit_message(
            embed=build_system_settings_embed(interaction.guild, cfg),
            view=self
        )

    @discord.ui.button(label="إضافة / تعديل مرحلة ترقية", style=discord.ButtonStyle.success, row=1)
    async def add_level_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(AddOrEditLevelModal(self))

    @discord.ui.button(label="حذف آخر مرحلة", style=discord.ButtonStyle.secondary, row=1)
    async def remove_last_level_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        cfg = get_guild_config(interaction.guild.id)
        if not cfg["levels"]:
            await interaction.response.send_message("❌ لا توجد مراحل لحذفها.", ephemeral=True)
            return
        cfg["levels"].pop()
        bot_data["guild_configs"][str(interaction.guild.id)] = cfg
        save_data(bot_data)
        await interaction.response.edit_message(
            embed=build_system_settings_embed(interaction.guild, cfg),
            view=self
        )

    @discord.ui.button(label="تحميل سلم Tehran الافتراضي", style=discord.ButtonStyle.danger, row=1)
    async def reset_default_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        cfg = get_guild_config(interaction.guild.id)
        cfg["first_staff_role_id"] = 1580702087413506089
        cfg["cooldown_days"] = 2
        cfg["levels"] = [dict(lvl) for lvl in DEFAULT_PROMOTION_LEVELS]
        bot_data["guild_configs"][str(interaction.guild.id)] = cfg
        save_data(bot_data)
        await interaction.response.edit_message(
            embed=build_system_settings_embed(interaction.guild, cfg),
            view=self
        )


# ==================== تهيئة البوت ====================

intents = discord.Intents.default()
intents.guilds = True
intents.members = True
intents.messages = True
intents.message_content = True


def get_prefix(bot, message):
    if not message.guild:
        return DEFAULT_PREFIX
    return bot_data["prefixes"].get(str(message.guild.id), DEFAULT_PREFIX)


bot = commands.Bot(command_prefix=get_prefix, intents=intents)


# ==================== منطق تنفيذ الأوامر المشترك ====================

async def action_set_accept_role(guild: discord.Guild, role: discord.Role) -> str:
    bot_data["accepted_roles"][str(guild.id)] = role.id
    save_data(bot_data)
    return f"✅ تم تحديد رتبة المقبولين لتكون: {role.mention}"


async def action_accept_member(guild: discord.Guild, member: discord.Member) -> str:
    role_id = bot_data["accepted_roles"].get(str(guild.id))
    if not role_id:
        return "❌ لم يتم تحديد رتبة المقبولين بعد! اكتب `رتب_المقبول @الرتبة` أولاً."

    role = guild.get_role(role_id)
    if not role:
        return "❌ الرتبة المحددة غير موجودة في السيرفر."

    try:
        await member.add_roles(role, reason="قبول عضو في الإدارة")
        return f"🎉 **مبروك القبول!** تم قبول {member.mention} ومنحه رتبة {role.mention}."
    except discord.Forbidden:
        return "❌ ما عندي صلاحية لإعطاء هاي الرتبة. ارفع رتبة البوت فوق الرتبة المطلوبة."


async def action_give_role(guild: discord.Guild, member: discord.Member, role_query: str) -> str:
    target_role = find_best_role(guild, role_query)
    if target_role is None:
        return f"❌ ما لقيت رتبة قريبة من `{role_query}`."

    cleaned_input = role_query.strip().lower()
    raw_id = parse_id(role_query)
    matched_note = ""
    if raw_id != target_role.id and target_role.name.lower() != cleaned_input:
        matched_note = f" *(أقرب مطابقة: `{target_role.name}`)*"

    try:
        if target_role in member.roles:
            await member.remove_roles(target_role, reason="إزالة رتبة عبر أمر role")
            return f"🗑️ تم إزالة رتبة {target_role.mention} من {member.mention}.{matched_note}"
        else:
            await member.add_roles(target_role, reason="إعطاء رتبة عبر أمر role")
            return f"✅ تم إعطاء رتبة {target_role.mention} إلى {member.mention}.{matched_note}"
    except discord.Forbidden:
        return "❌ ما عندي صلاحية لإدارة هاي الرتبة. ارفع رتبة البوت فوق الرتبة المطلوبة."


async def action_stats(guild: discord.Guild, target: discord.Member) -> discord.Embed:
    cfg = get_guild_config(guild.id)
    rec = get_staff_record(guild.id, target.id)
    found = find_applicable_level(target, cfg)

    msgs = int(rec.get("messages", 0))
    cooldown_days = int(cfg.get("cooldown_days", 2))
    last_promo_str = rec.get("last_promotion_at")
    now_utc = datetime.now(timezone.utc)

    time_status = "جاهز ✅"
    try:
        last_dt = datetime.fromisoformat(last_promo_str)
        if last_dt.tzinfo is None:
            last_dt = last_dt.replace(tzinfo=timezone.utc)
        unlock_dt = last_dt + timedelta(days=cooldown_days)
        if now_utc < unlock_dt:
            rem_h = (unlock_dt - now_utc).total_seconds() / 3600
            time_status = f"متبقي `{rem_h:.1f}` ساعة"
    except Exception:
        pass

    if found:
        _, lvl = found
        req = int(lvl.get("required_messages", 0))
        next_role = guild.get_role(lvl.get("to_role_id"))
        next_txt = next_role.mention if next_role else f"`{lvl.get('to_role_id')}`"
        progress_txt = f"`{msgs}` / `{req}` رسالة\n• **الرتبة التالية:** {next_txt}\n• **شرط اليومين:** {time_status}"
    else:
        progress_txt = f"`{msgs}` رسالة\n• **ملاحظة:** خارج مراحل الترقية الحالية"

    embed = discord.Embed(
        title=f"📊 سجل الإداري — {target.display_name}",
        description=f"• **العضو:** {target.mention}\n• **الرسائل الحالية:** {progress_txt}",
        color=discord.Color.blurple()
    )
    return embed


# ==================== الأوامر بدون بادئة أو سلاش (مباشرة) + أوامر البادئة/Slash ====================

@bot.event
async def on_message(message: discord.Message):
    if message.author.bot or not message.guild:
        return

    guild = message.guild
    member = message.author if isinstance(message.author, discord.Member) else guild.get_member(message.author.id)
    if not member:
        return

    content = message.content.strip()
    lower_parts = content.split(maxsplit=2)
    cmd_word = lower_parts[0].lower() if lower_parts else ""

    if cmd_word in ("مقبول", "قبول"):
        if not member.guild_permissions.manage_roles:
            await message.reply("❌ ما عندك صلاحية لاستخدام هذا الأمر.", mention_author=False)
            return
        if len(lower_parts) < 2:
            await message.reply("❌ اكتب: `مقبول @العضو`", mention_author=False)
            return
        target = await resolve_member(guild, lower_parts[1])
        if not target:
            await message.reply("❌ ما قدرت ألقى هذا العضو.", mention_author=False)
            return
        res = await action_accept_member(guild, target)
        await message.reply(res, mention_author=False)
        return

    if cmd_word in ("رتب_المقبول", "رتبة_المقبول"):
        if not member.guild_permissions.administrator:
            await message.reply("❌ ما عندك صلاحية لاستخدام هذا الأمر.", mention_author=False)
            return
        if len(lower_parts) < 2:
            await message.reply("❌ اكتب: `رتب_المقبول @الرتبة` أو `رتب_المقبول ID_الرتبة`", mention_author=False)
            return
        target_role = find_best_role(guild, lower_parts[1])
        if not target_role:
            await message.reply("❌ ما لقيت هاي الرتبة.", mention_author=False)
            return
        res = await action_set_accept_role(guild, target_role)
        await message.reply(res, mention_author=False)
        return

    if cmd_word == "role":
        if not member.guild_permissions.manage_roles:
            await message.reply("❌ ما عندك صلاحية لاستخدام هذا الأمر.", mention_author=False)
            return
        raw_after = content[len(lower_parts[0]):].strip()
        tokens = raw_after.split(maxsplit=1)
        if len(tokens) < 2:
            await message.reply("❌ اكتب: `role @العضو اسم_الرتبة_أو_منشنها`", mention_author=False)
            return
        target = await resolve_member(guild, tokens[0])
        if not target:
            await message.reply("❌ ما قدرت ألقى هذا العضو.", mention_author=False)
            return
        res = await action_give_role(guild, target, tokens[1])
        await message.reply(res, mention_author=False)
        return

    if cmd_word in ("ضبط_الاعدادات", "ضبط_الإعدادات", "الاعدادات", "الإعدادات"):
        if not member.guild_permissions.administrator:
            await message.reply("❌ هذا الأمر خاص بالإدارة العليا (Administrator).", mention_author=False)
            return
        cfg = get_guild_config(guild.id)
        view = SystemSettingsView(author_id=message.author.id)
        await message.reply(embed=build_system_settings_embed(guild, cfg), view=view, mention_author=False)
        return

    if cmd_word in ("ترقية", "ترقيه"):
        target = member
        if len(lower_parts) >= 2:
            found_target = await resolve_member(guild, lower_parts[1])
            if not found_target:
                await message.reply("❌ ما قدرت ألقى هذا العضو.", mention_author=False)
                return
            target = found_target

        if target.id != member.id and not member.guild_permissions.manage_roles and not member.guild_permissions.administrator:
            await message.reply("❌ ما عندك صلاحية لترقية أعضاء آخرين.", mention_author=False)
            return

        cfg = get_guild_config(guild.id)
        _, res_msg = await execute_promotion(guild, member, target, cfg, source_message=message)
        await message.reply(res_msg, mention_author=False)
        return

    if cmd_word in ("رسائلي", "سجلي", "احصائياتي", "إحصائياتي"):
        target = member
        if len(lower_parts) >= 2 and member.guild_permissions.manage_roles:
            found_m = await resolve_member(guild, lower_parts[1])
            if found_m:
                target = found_m
        emb = await action_stats(guild, target)
        await message.reply(embed=emb, mention_author=False)
        return

    prefix = get_prefix(bot, message)
    if not content.startswith(prefix):
        rec = get_staff_record(guild.id, message.author.id)
        rec["messages"] = int(rec.get("messages", 0)) + 1
        bot_data["staff_stats"][str(guild.id)][str(message.author.id)] = rec
        save_data(bot_data)

    await bot.process_commands(message)


# ==================== أوامر Hybrid / Slash / Prefix كنسخة احتياطية ====================

@bot.hybrid_command(name="ضبط_الاعدادات", description="فتح لوحة ضبط إعدادات السيستيم وسلم الترقيات")
@commands.has_permissions(administrator=True)
async def cmd_setup_system(ctx: commands.Context):
    cfg = get_guild_config(ctx.guild.id)
    view = SystemSettingsView(author_id=ctx.author.id)
    await ctx.send(embed=build_system_settings_embed(ctx.guild, cfg), view=view)


@bot.hybrid_command(name="رتب_المقبول", description="تحديد رتبة المقبولين في الإدارة")
@app_commands.describe(role="الرتبة المخصصة للمقبولين")
@commands.has_permissions(administrator=True)
async def cmd_set_accept_role(ctx: commands.Context, role: discord.Role):
    res = await action_set_accept_role(ctx.guild, role)
    await ctx.send(res)


@bot.hybrid_command(name="مقبول", description="قبول عضو ومنحه رتبة المقبولين")
@app_commands.describe(member="العضو المقبول")
@commands.has_permissions(manage_roles=True)
async def cmd_accept_member(ctx: commands.Context, member: discord.Member):
    res = await action_accept_member(ctx.guild, member)
    await ctx.send(res)


@bot.hybrid_command(name="role", description="إعطاء أو إزالة رتبة لعضو ببحث ذكي")
@app_commands.describe(member="العضو المستهدف", role="الرتبة (منشن، ID، أو اسم)")
@commands.has_permissions(manage_roles=True)
async def cmd_role(ctx: commands.Context, member: discord.Member, *, role: str):
    res = await action_give_role(ctx.guild, member, role)
    await ctx.send(res)


@bot.hybrid_command(name="ترقية", description="ترقية نفسك أو إداري آخر")
@app_commands.describe(member="الإداري المراد ترقيته (اختياري، يرقّيك إذا تركته فارغاً)")
async def cmd_promote(ctx: commands.Context, member: discord.Member = None):
    actor = ctx.author if isinstance(ctx.author, discord.Member) else ctx.guild.get_member(ctx.author.id)
    if not actor:
        return
    target = member or actor
    if target.id != actor.id and not actor.guild_permissions.manage_roles and not actor.guild_permissions.administrator:
        await ctx.send("❌ ما عندك صلاحية لترقية أعضاء آخرين.")
        return
    cfg = get_guild_config(ctx.guild.id)
    _, res = await execute_promotion(ctx.guild, actor, target, cfg, source_message=ctx.message)
    await ctx.send(res)


@bot.hybrid_command(name="رسائلي", description="عرض عدد الرسائل وحالة الترقية")
@app_commands.describe(member="عضو محدد (اختياري)")
async def cmd_stats(ctx: commands.Context, member: discord.Member = None):
    target = member or ctx.author
    if isinstance(target, discord.Member):
        emb = await action_stats(ctx.guild, target)
        await ctx.send(embed=emb)


@bot.event
async def on_ready():
    print(f"Admin System Bot ready: {bot.user} ({bot.user.id})")
    try:
        synced = await bot.tree.sync()
        print(f"Synced {len(synced)} slash/hybrid command(s)")
    except Exception as e:
        print(f"Sync error: {e}")


bot.run(TOKEN)

