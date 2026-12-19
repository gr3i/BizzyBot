import re
import unicodedata
from difflib import SequenceMatcher

import discord
from discord import app_commands
from discord.ext import commands
import logging

logger = logging.getLogger(__name__)


OWNER_IDS = {685958402442133515}
ACCENT_COLOR = 0x5865F2
MAX_RESULTS = 15


def normalize(text: str) -> str:
    text = unicodedata.normalize('NFKD', text.casefold())
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[a-z0-9]+', text))


def match_score(query, code, texts):
    q = normalize(query)
    if not q:
        return 0
    compact = q.replace(' ', '')
    c = normalize(code).replace(' ', '')
    if compact == c:
        return 100
    if c.startswith(compact):
        return 90
    if compact in c:
        return 75
    best = 0
    for text in texts:
        t = normalize(text)
        if q == t:
            best = max(best, 96)
        elif q in t:
            best = max(best, 85 if any(w.startswith(q) for w in t.split()) else 80)
        elif all(any(w.startswith(part) for w in t.split()) for part in q.split()):
            best = max(best, 82)
        elif len(q) >= 4:
            for candidate in [t, *t.split()]:
                ratio = SequenceMatcher(None, q, candidate).ratio()
                if ratio >= 0.84:
                    best = max(best, int(60 * ratio))
    if len(compact) >= 4 and SequenceMatcher(None, compact, c).ratio() >= 0.84:
        best = max(best, 55)
    return best


def search_subjects(guild, member, query):
    results = []
    for channel in guild.channels:
        # Categories are headings, not destinations. Never reveal hidden channels
        if isinstance(channel, discord.CategoryChannel):
            continue
        if not channel.permissions_for(member).view_channel:
            continue
        name = channel.name
        # Search the actual name, the subject code, and the visible channel topic
        code = name.rsplit('-', 1)[0] if name.endswith(('-public', '-private')) else name
        score = match_score(query, code, [name, getattr(channel, 'topic', '') or ''])
        if score:
            results.append((score, channel))
    return sorted(results, key=lambda row: (-row[0], row[1].name.casefold(), row[1].id))



class SearchButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label='Vyhledat předmět', emoji='🔍',
                         style=discord.ButtonStyle.primary,
                         custom_id='fp:subject_search:open:v1')

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_modal(SubjectSearchModal())


class SubjectSearchModal(discord.ui.Modal, title='Vyhledat předmět'):
    query = discord.ui.Label(
        text='Název nebo zkratka předmětu',
        description='Nemusíš znát celý název ani používat diakritiku.',
        component=discord.ui.TextInput(
            placeholder='Např. Právo, matematika, MA1P',
            min_length=2, max_length=80, required=True,
        ),
    )

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message('Vyhledávání je dostupné pouze na serveru.', ephemeral=True)
            return
        query = self.query.component.value.strip()
        if len(normalize(query).replace(' ', '')) < 2:
            await interaction.response.send_message('Zadej alespoň dva znaky.', ephemeral=True)
            return
        results = search_subjects(interaction.guild, interaction.user, query)
        view = SearchResults(results)
        await interaction.response.send_message(view=view, ephemeral=True,
                                                allowed_mentions=discord.AllowedMentions.none())


class SearchPanel(discord.ui.LayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(discord.ui.Container(
            discord.ui.TextDisplay('## Vyhledávač předmětů\n'
                                   'Najdi místnost svého předmětu během pár sekund.\n'
                                   'Stačí zadat název nebo zkratku.'),
            discord.ui.TextDisplay('**Příklady:** `matematika` · `Právo` · `MA1P`'),
            discord.ui.Separator(),
            discord.ui.ActionRow(SearchButton()),
            discord.ui.TextDisplay('-# FP Discord • Studijní rozcestník'),
            accent_colour=ACCENT_COLOR,
        ))


class SearchResults(discord.ui.LayoutView):
    def __init__(self, results):
        super().__init__(timeout=900)
        if not results:
            text = ('## 🔎 Žádné výsledky\n'
                    'Nenašel jsem odpovídající místnost, ke které máš přístup.\n'
                    'Zkus kratší název nebo zkratku předmětu.')
        else:
            lines = [f'## 🔎 Výsledky vyhledávání\nNalezeno místností: **{len(results)}**']
            lines.append('\n'.join(f'• {channel.mention}' for _, channel in results[:MAX_RESULTS]))
            if len(results) > MAX_RESULTS:
                lines.append(f'-# Zobrazeno {MAX_RESULTS} z {len(results)}. Upřesni hledání.')
            text = '\n\n'.join(lines)
        self.add_item(discord.ui.Container(
            discord.ui.TextDisplay(text),
            discord.ui.Separator(),
            discord.ui.TextDisplay(
                '**Tip:** Pro přesnější vyhledávání použij '
                'zkratku svého předmětu, kterou najdeš ve VUT IS.'
            ),
            discord.ui.ActionRow(SearchButton()),
            discord.ui.TextDisplay('-# Výsledky vidíš pouze ty.'),
            accent_colour=ACCENT_COLOR,
        ))


class SubjectSearch(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.panel = None

    async def cog_load(self):
        # Register a persistent callback on every startup, including Docker restarts
        self.panel = SearchPanel()
        self.bot.add_view(self.panel)

    async def cog_unload(self):
        if self.panel is not None:
            self.panel.stop()

    @app_commands.command(name='subjectsearchpanel', description='Vytvoří nebo aktualizuje panel vyhledávání předmětů.')
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(channel='Místnost pro vyhledávací panel', message_id='ID existujícího panelu při aktualizaci')
    async def publish_panel(self, interaction: discord.Interaction,
                            channel: discord.TextChannel, message_id: str | None = None):
        if interaction.user.id not in OWNER_IDS:
            await interaction.response.send_message('Tento příkaz může použít pouze owner.', ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            if message_id is not None:
                if not message_id.isdecimal():
                    await interaction.followup.send('Neplatné ID zprávy.', ephemeral=True)
                    return
                message = await channel.fetch_message(int(message_id))
                if message.author.id != self.bot.user.id or not message.flags.components_v2:
                    await interaction.followup.send('Vyber existující Components V2 panel BizzyBota.', ephemeral=True)
                    return
                old_view = discord.ui.LayoutView.from_message(message)
                if not any(getattr(item, 'custom_id', None) == 'fp:subject_search:open:v1'
                           for item in old_view.walk_children()):
                    await interaction.followup.send('Tato zpráva není vyhledávací panel.', ephemeral=True)
                    return
                await message.edit(view=SearchPanel())
            else:
                message = await channel.send(view=SearchPanel())
        except (discord.HTTPException, ValueError) as error:
            logger.error("Subject search panel error: %s", type(error).__name__)
            await interaction.followup.send(
                'Panel se nepodařilo uložit.',
                ephemeral=True
            )
            return
        
        await interaction.followup.send(f'Panel je připraven: {message.jump_url}', ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(SubjectSearch(bot))