import logging

import discord
from discord import app_commands
from discord.ext import commands

logger = logging.getLogger(__name__)

ALLOWED_USER_IDS = {
    685958402442133515,
}

ALLOWED_ROLE_IDS = {
    1358898283782602932, # MOD
    1359508102222975087, # SHADOW MOD
    1370841996977246218, # SUBMOD
    1370842282084925541, # SHADOW SUBMOD
}


ALLOWED_CHANNEL_IDS = {
    1375202476952781011, 
    1359627291302301908
}


def fmt(value):
    if value is None or value == "":
        return "Neuvedeno"
    return discord.utils.escape_markdown(str(value))


class Whois(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(
        name="whois",
        description="Zobrazí informace o osobě z VUT API. (Příkaz mohou použít pouze modi.)",
    )
    @app_commands.describe(
        ident="VUT ID nebo login",
    )
    @app_commands.guild_only()
    async def whois(
        self,
        interaction: discord.Interaction,
        ident: str,
    ):
        member = interaction.user

        # kontrola povolene mistnosti
        if interaction.channel_id not in ALLOWED_CHANNEL_IDS:
            await interaction.response.send_message(
                "Tento příkaz nelze použít v této místnosti. (Příkaz mohou použít pouze modi.)",
                ephemeral=True,
            )
            return

        # kontrola opravneni
        is_allowed_user = member.id in ALLOWED_USER_IDS
        has_allowed_role = any(
            role.id in ALLOWED_ROLE_IDS
            for role in member.roles
        )

        if not (is_allowed_user or has_allowed_role):
            await interaction.response.send_message(
                "Nemáš oprávnění použít tento příkaz.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=False)

        ident = ident.strip().lower()

        # ziskani dat z VUT API
        try:
            details = await self.bot.vut_api.get_user_details(ident)

        except Exception:
            logger.exception("Whois VUT API request failed")
            await interaction.followup.send(
                "Při komunikaci s VUT API nastala chyba.",
                ephemeral=True,
            )
            return

        if not details:
            await interaction.followup.send(
                "Osoba nebyla ve VUT systému nalezena.",
                ephemeral=True,
            )
            return

        # sestaveni celeho jmena
        full_name = " ".join(
            str(details[key])
            for key in (
                "tituly_pred",
                "jmeno_krestni",
                "jmeno_dalsi",
                "prijmeni",
                "tituly_za",
            )
            if details.get(key)
        )

        emails = "\n".join(
            f"`{fmt(email)}`"
            for email in (details.get("emaily") or [])
        ) or "Neuvedeno"

        # vytvoreni hlavniho kontejneru
        container = discord.ui.Container(
            accent_colour=discord.Colour.from_rgb(228, 0, 43),
        )

        container.add_item(
            discord.ui.TextDisplay("## VUT / WHOIS")
        )

        container.add_item(discord.ui.Separator())

        container.add_item(
            discord.ui.TextDisplay(
                f"### {fmt(full_name)}\n"
                f"**VUT ID:** `{fmt(details.get('id'))}`\n"
                f"**Login:** `{fmt(details.get('login'))}`"
            )
        )

        container.add_item(
            discord.ui.TextDisplay(
                f"**E-mailové adresy**\n{emails}"
            )
        )

        # zpracovani vsech vztahu k VUT
        vztahy = details.get("vztahy") or []

        for index, vztah in enumerate(vztahy, start=1):
            fakulta = vztah.get("fakulta") or {}
            obor = vztah.get("obor") or {}
            program = vztah.get("program") or {}
            typ = vztah.get("typ_studia") or {}

            section_name = (
                "Studium" if typ else "Vztah k VUT"
            )

            container.add_item(discord.ui.Separator())

            container.add_item(
                discord.ui.TextDisplay(
                    f"### {index:02d} / {section_name}\n"
                    f"**Fakulta:** `{fmt(fakulta.get('zkratka'))}`\n"
                    f"{fmt(fakulta.get('nazev'))}\n\n"
                    f"**Pozice:** {fmt(vztah.get('pozice'))}\n"
                    f"**Typ studia:** {fmt(typ.get('popis'))} "
                    f"(`{fmt(typ.get('zkratka'))}`)\n"
                    f"**Ročník:** `{fmt(vztah.get('rok_studia'))}`\n"
                    f"**Začátek studia:** "
                    f"`{fmt(vztah.get('zacatek_studia'))}`\n\n"
                    f"**Studijní program:** "
                    f"`{fmt(program.get('zkratka'))}`\n"
                    f"{fmt(program.get('nazev'))}\n\n"
                    f"**Studijní obor:** "
                    f"`{fmt(obor.get('zkratka'))}`\n"
                    f"{fmt(obor.get('nazev'))}\n\n"
                    f"**Zaměření:** "
                    f"{fmt(obor.get('zamereni_nazev'))}"
                )
            )

        container.add_item(discord.ui.Separator())

        container.add_item(
            discord.ui.TextDisplay(
                "-# BizzyBot · VUT API"
            )
        )

        # sestaveni vysledneho rozhrani
        view = discord.ui.LayoutView()
        view.add_item(container)

        await interaction.followup.send(
            view=view,
            ephemeral=False,
            allowed_mentions=discord.AllowedMentions.none(),
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(Whois(bot))