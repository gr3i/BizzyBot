import os
import logging
import discord
from db.session import engine
from db.models import Base
Base.metadata.create_all(engine)
from discord.ext import commands
from dotenv import load_dotenv
from db.session import SessionLocal
from db.models import Verification
from sqlalchemy.exc import SQLAlchemyError

# kvuli VUT API 
from config import Config
from services.vut_api import VutApiClient

# nacteni tokenu a databaze
load_dotenv()
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

logger = logging.getLogger(__name__)

TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = int(os.getenv("GUILD_ID", "0"))


config = Config()

# nastaveni discord intents
intents = discord.Intents.default()
intents.guilds = True
intents.messages = True
intents.reactions = True
intents.members = True
intents.message_content = True
intents.presences = True


bot = commands.Bot(command_prefix="!", intents=intents)

ALLOWED_USER_IDS = {
    685958402442133515,
}

MOD_ROLE_ID = 1358898283782602932

ALLOWED_ROLE_IDS = {
    1358898283782602932,  # MOD
    1370841996977246218,  # SUBMOD
}

ALLOWED_CHANNEL_IDS = {
    1375202476952781011,
    1359627291302301908,
}


def can_use_whois_or_strip(ctx):
    if ctx.guild is None:
        return False

    if ctx.channel.id not in ALLOWED_CHANNEL_IDS:
        return False

    if ctx.author.id in ALLOWED_USER_IDS:
        return True

    return any(
        role.id in ALLOWED_ROLE_IDS
        for role in ctx.author.roles
    )


@bot.command()
@commands.check(can_use_whois_or_strip)
async def whois(ctx, user_id: int):
    """Vrati info o uzivateli a jeho e-mail overeni."""
    member = ctx.guild.get_member(user_id)
    if member is None:
        await ctx.send(f"Uzivatel s ID {user_id} není na tomto serveru.")
        return

    # ORM lookup
    with SessionLocal() as session:
        v = session.query(Verification).filter(Verification.user_id == user_id).order_by(Verification.id.desc()).first()

    if v is None:
        verification_status = "Ověření nebylo zahájeno."
        user_email = "Neznámý"
    else:
        verification_status = "Ověřeno" if v.verified else "Neověřeno"
        user_email = v.mail

    embed = discord.Embed(title=f"Informace o účtu {member.name}", color=discord.Color.blue())
    embed.add_field(name="Uživatelské jméno", value=member.name, inline=True)
    embed.add_field(name="ID", value=member.id, inline=True)
    embed.add_field(name="Ověření", value=verification_status, inline=True)
    embed.add_field(name="E-mail", value=user_email, inline=True)
    if member.avatar:
        embed.set_thumbnail(url=member.avatar.url)
    await ctx.send(embed=embed)


@whois.error
async def whois_error(ctx, error):
    if isinstance(error, commands.CheckFailure):
        await ctx.send(
            "Tento příkaz může použít pouze MOD nebo SUBMOD "
            "v povolených místnostech."
        )

    
@bot.command()
@commands.check(can_use_whois_or_strip)
async def strip(ctx, user_id: int):
    """Smaze verifikaci a odebere role krome MOD."""

    try:
        member = await ctx.guild.fetch_member(user_id)
    except discord.NotFound:
        member = None
    except discord.HTTPException:
        await ctx.send("Nepodařilo se načíst uživatele.")
        return

    is_owner = ctx.author.id == ctx.guild.owner_id

    if user_id == ctx.guild.owner_id:
        await ctx.send("Ownera serveru nelze stripnout.")
        return

    if member is not None:

        # Check role hierarchy
        if not is_owner and member.top_role >= ctx.author.top_role:
            await ctx.send(
                "Nemůžeš odebrat role uživateli se stejnou nebo vyšší rolí."
            )
            return

        # Preserve MOD, @everyone and managed roles
        roles_to_remove = [
            role for role in member.roles
            if not role.is_default()
            and not role.managed
            and role.id != MOD_ROLE_ID
        ]

        if roles_to_remove:
            bot_member = ctx.guild.me

            if (
                bot_member is None
                or not bot_member.guild_permissions.manage_roles
                or any(role >= bot_member.top_role for role in roles_to_remove)
            ):
                await ctx.send("Bot nemá potřebná oprávnění k odebrání rolí.")
                return

            try:
                await member.remove_roles(
                    *roles_to_remove,
                    reason=f"Strip by {ctx.author.id}"
                )
            except discord.HTTPException as e:
                logger.error("Strip error: %s", type(e).__name__)
                await ctx.send(
                    "Nepodařilo se odebrat všechny role. Databáze nebyla změněna."
                )
                return

    elif not is_owner:
        await ctx.send(
            "Záznam uživatele mimo server může odstranit pouze owner."
        )
        return

    # Delete verification records
    try:
        with SessionLocal() as session:
            deleted = (
                session.query(Verification)
                .filter(Verification.user_id == user_id)
                .delete(synchronize_session=False)
            )
            session.commit()
    except SQLAlchemyError as e:
        logger.error("Strip database error: %s", type(e).__name__)
        await ctx.send("Nepodařilo se smazat verifikaci z databáze.")
        return

    await ctx.send(
        f"Strip dokončen. Smazáno z DB: {deleted} záznamů."
    )

@strip.error
async def strip_error(ctx, error):
    if isinstance(error, commands.CheckFailure):
        await ctx.send(
            "Tento příkaz může použít pouze MOD nebo SUBMOD "
            "v povolených místnostech."
        )




@bot.event
async def setup_hook():
    print("[setup_hook] start")

    logger.info(
        "VUT API config: use_client_credentials=%s, static_token_fallback=%s, client_id_set=%s, static_token_set=%s",
        config.vut_use_client_credentials,
        config.vut_allow_static_token_fallback,
        bool(config.vut_client_id),
        bool(config.vut_api_key),
    )

    bot.vut_api = VutApiClient(
        api_key=config.vut_api_key,
        owner_id=config.owner_id,
        static_token_owner_id=config.vut_static_token_owner_id,
        client_credentials_author_id=config.vut_client_credentials_author_id,
        use_client_credentials=config.vut_use_client_credentials,
        allow_static_token_fallback=config.vut_allow_static_token_fallback,
        client_id=config.vut_client_id,
        client_secret=config.vut_client_secret,
        token_url=config.vut_token_url,
        scope=config.vut_scope,
        token_auth_method=config.vut_token_auth_method,
        api_base=config.vut_api_base,
    )

    await bot.vut_api.start() 

    guild = discord.Object(id=GUILD_ID)

    for ext in [
        "cogs.create_subject_channels",
        "cogs.channel_descriptions",
        "cogs.hello",
        "cogs.botInfo",
        "cogs.verify",
        "cogs.whois",
        "cogs.role",
        #"cogs.vut_role_sync",
        #"cogs.fp_year_roles",
        #"cogs.fp_year_role_sync",
        #"cogs.migrate_vut_idents",
        #"cogs.exstudent_role_cleanup",
        #"cogs.vut_api_test",
        "cogs.reviews",
        "utils.vyber_oboru",
        "cogs.welcome_todo",
        "cogs.pozvanka",
        "cogs.send_image",
        "cogs.keyword_helper",
        "cogs.jail_cleanup",
        "cogs.room",
        "cogs.on_raw_reaction_add",
        "cogs.bookmark_dm",
        "cogs.say_as_bot",
        "cogs.shower",
        #"onFirstApril.crazy_loop", 
        #"onFirstApril.reverse_reposter",
        #"onFirstApril.random_reaction",
        "onFirstApril.crazy_responder",
        #"onFirstApril.meow_guard", 
        #"onFirstApril.meow_reaction",
        #"onFirstApril.random_cats",
        #"onFirstApril.random_links",
        "cogs.purge", 
        "cogs.prirucka_prvaka_react",
        "cogs.mapa_fektu_react",
        "cogs.fp_help_video_react",
        "cogs.nemas_roli_oboru_react",
        "cogs.vyber_role",
        "cogs.ruleta",
        "cogs.fp_news_watcher",
        "cogs.reminders",
        "cogs.heart_reactions",
        "cogs.subject_search",
    ]:
        try:
            await bot.load_extension(ext)
            print(f"Cog '{ext}' načten")
        except Exception as e:
            print(f"Chyba při načítání '{ext}': {e}")


    # zkopiruj globalni prikazy (napr. z verify/role/botInfo/hello) do guildy
    bot.tree.copy_global_to(guild=guild)

    # sync pouze pro guildu (rychly, bez cekani) <-- snad je to pravda...
    cmds = await bot.tree.sync(guild=guild)
    print(f"[SYNC] {len(cmds)} commands -> {GUILD_ID}: " + ", ".join(sorted(c.name for c in cmds)))



@bot.event
async def on_ready():
    print(f"Bot prihlasen jako {bot.user} (ID: {bot.user.id})")

bot.run(TOKEN)


