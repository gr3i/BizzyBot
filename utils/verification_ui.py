import discord

VERIFICATION_CHANNEL_ID = 1358876461825523863
MOD_ROLE_ID = 1358898283782602932
OWNER_IDS = {685958402442133515}
ACCENT_COLOR = 0x5865F2

PANEL_VUT_ID = "fp:verify:vut:v1"
PANEL_HOST_ID = "fp:verify:host:v1"
PANEL_CODE_ID = "fp:verify:code:v1"
PANEL_HELP_ID = "fp:verify:help:v1"


class VerificationModal(discord.ui.Modal):
    def __init__(self, cog, mode: str):
        self.cog = cog
        self.mode = mode

        if mode == "vut":
            title, label, placeholder = (
                "Ověření přes VUT", "VUT ID nebo login", "123456 nebo xlogin00"
            )
            min_length, max_length = 1, 80
        elif mode == "host":
            title, label, placeholder = (
                "Ověření hosta", "E-mail", "např. jmeno@example.cz"
            )
            min_length, max_length = 3, 254
        else:
            title, label, placeholder = (
                "Ověřovací kód", "Kód z e-mailu", "ABC123"
            )
            min_length, max_length = 6, 6

        super().__init__(title=title, timeout=300)

        self.value = discord.ui.TextInput(
            placeholder=placeholder,
            min_length=min_length,
            max_length=max_length,
            required=True,
        )

        self.add_item(
            discord.ui.Label(text=label, component=self.value)
        )

    async def on_submit(self, interaction: discord.Interaction):
        value = self.value.value.strip()

        if self.mode == "vut":
            await self.cog.start_vut(interaction, value)
        elif self.mode == "host":
            await self.cog.start_host(interaction, value)
        else:
            await self.cog.submit_code(interaction, value)


class VerificationButton(discord.ui.Button):
    def __init__(self, cog, mode: str):
        self.cog = cog
        self.mode = mode

        labels = {
            "vut": ("VUT účet", PANEL_VUT_ID, discord.ButtonStyle.primary),
            "host": ("Host", PANEL_HOST_ID, discord.ButtonStyle.secondary),
            "code": ("Zadat kód", PANEL_CODE_ID, discord.ButtonStyle.secondary),
            "help": ("Potřebuji pomoc", PANEL_HELP_ID, discord.ButtonStyle.secondary),
        }

        label, custom_id, style = labels[mode]

        super().__init__(
            label=label,
            custom_id=custom_id,
            style=style,
        )

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "Ověření je dostupné pouze na serveru.",
                ephemeral=True,
            )
            return

        if self.mode == "help":
            await send_help(interaction)
        else:
            await interaction.response.send_modal(
                VerificationModal(self.cog, self.mode)
            )


class VerificationPanel(discord.ui.LayoutView):
    def __init__(self, cog):
        super().__init__(timeout=None)

        self.add_item(discord.ui.Container(
            discord.ui.TextDisplay(
                "## Ověření účtu\n"
                "Vyber způsob ověření."
            ),
            discord.ui.ActionRow(
                VerificationButton(cog, "vut"),
                VerificationButton(cog, "host"),
            ),
            discord.ui.Separator(),
            discord.ui.ActionRow(
                VerificationButton(cog, "code"),
                VerificationButton(cog, "help"),
            ),
            accent_colour=ACCENT_COLOR,
        ))


class CodeActions(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=900)

        code = VerificationButton(cog, "code")
        code.style = discord.ButtonStyle.primary

        self.add_item(code)
        self.add_item(VerificationButton(cog, "help"))


class ContactModerator(discord.ui.Button):
    def __init__(self):
        super().__init__(
            label="Kontaktovat moderátora",
            style=discord.ButtonStyle.secondary,
        )

    async def callback(self, interaction: discord.Interaction):
        role = (
            interaction.guild.get_role(MOD_ROLE_ID)
            if interaction.guild else None
        )

        members = sorted(
            (member for member in role.members if not member.bot),
            key=lambda member: member.display_name.casefold(),
        ) if role else []

        if members:
            contacts = ", ".join(member.mention for member in members[:20])
            content = (
                f"Napiš soukromou zprávu někomu z moderátorů:\n"
                f"{contacts}\n\n"
            )
        else:
            content = ""

        content += (
            f"O pomoc můžeš požádat také v <#{VERIFICATION_CHANNEL_ID}>.\n"
            "Nikomu neposílej svůj ověřovací kód."
        )

        await interaction.response.send_message(
            content,
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )


class HelpActions(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=900)

        self.add_item(discord.ui.Button(
            label="Outlook",
            url="https://outlook.office.com/mail/",
        ))

        self.add_item(discord.ui.Button(
            label="Karanténa",
            url="https://security.microsoft.com/quarantine",
        ))

        self.add_item(ContactModerator())


async def send_help(interaction: discord.Interaction):
    await interaction.response.send_message(
        "**Nepřišel ti kód?** Zkontroluj spam. U VUT se přihlas "
        "do školního Outlooku a zkontroluj také karanténu. "
        "Pokud v ní e-mail najdeš, klikni na Uvolnit (Release) "
        "nebo Požádat o uvolnění (Request release).\n\n"
        "**Stále to nejde?** Můžeš se ověřit jako Host i se školním "
        "e-mailem a požádat moderátora o VUT roli.",
        view=HelpActions(),
        ephemeral=True,
        allowed_mentions=discord.AllowedMentions.none(),
    )