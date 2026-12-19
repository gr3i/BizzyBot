from datetime import datetime, timedelta, timezone
import asyncio
import os
import time
import math
import hmac

import discord
from discord import app_commands
from discord.ext import commands
from sqlalchemy import and_

from db.session import SessionLocal
from db.models import Verification
from utils.mailer import send_verification_mail
from utils.codes import generate_verification_code, hash_verification_code

import re

from utils.verification_ui import (
    CodeActions,
    VerificationPanel,
    PANEL_VUT_ID,
    OWNER_IDS,
)


# ROLE IDs
ROLE_HOST_ID = 1358905374500982995
ROLE_VUT_ID = 1358911329737642014
ROLE_VUT_STAFF_ID = 1431724268160549096
ROLE_DOKTORAND_ID = 1433984072266285097
ROLE_FP_ID = 1466036385017233636
ROLE_MUNI_ID = 1489610996732661880 

# FP year roles (based on rok_studia + typ_studia.zkratka)
FP_B_1 = 1469298142959898840
FP_B_2 = 1469298381200293963
FP_B_3P = 1469298468399878145

FP_N_1 = 1469298670066204702
FP_N_2P = 1469298920562757785

FP_YEAR_ROLE_IDS = {FP_B_1, FP_B_2, FP_B_3P, FP_N_1, FP_N_2P}


# HELPERS 
def extract_fp_study_info(details: dict):
    """
    Returns (rok_studia, typ_studia_zkratka) from vztahy for FP Student.
    If multiple matches, picks highest rok_studia.
    """
    vztahy = details.get("vztahy") or []
    candidates = []

    for vztah in vztahy:
        fak = ((vztah.get("fakulta") or {}).get("zkratka") or "").strip().upper()
        pozice = (vztah.get("pozice") or "").strip().lower()
        if fak != "FP" or pozice != "student":
            continue

        rok = vztah.get("rok_studia")
        typ = ((vztah.get("typ_studia") or {}).get("zkratka") or "").strip().upper()

        if isinstance(rok, int) and typ:
            candidates.append((rok, typ))

    if not candidates:
        return None, None

    candidates.sort(key=lambda x: x[0], reverse=True)
    return candidates[0]

def is_muni_mail(mail: str) -> bool:
    # aliasy pro muni 
    domain = (mail or "").strip().lower().split("@")[-1]
    return domain == "muni.cz" or domain.endswith(".muni.cz")

def pick_fp_year_role_id(rok: int, typ: str):
    """
    Mapping requested:
      - 1 + B -> FP_B_1
      - 2 + B -> FP_B_2
      - >=3 + B -> FP_B_3P
      - 1 + N -> FP_N_1
      - >=2 + N -> FP_N_2P
    """
    typ = (typ or "").strip().upper()

    if typ == "B":
        if rok <= 1:
            return FP_B_1
        if rok == 2:
            return FP_B_2
        return FP_B_3P

    if typ == "N":
        if rok <= 1:
            return FP_N_1
        return FP_N_2P

    return None

EMAIL_COOLDOWN = 60
CODE_EXPIRATION_MINUTES = 30
MAX_FAILED_ATTEMPTS = 5
MAX_EMAILS_PER_HOUR = 5
EMAIL_RATE_WINDOW = 3600
MAX_FAILED_ATTEMPTS_PER_HOUR = 15
FAILED_ATTEMPT_RATE_WINDOW = 3600
MAX_VUT_API_REQUESTS = 5
VUT_API_RATE_WINDOW = 60

class Verify(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.panel = None
        self.email_cooldowns = {}
        self.email_request_history = {}
        self.failed_attempt_history = {}
        self.active_verifications = set()
        self.active_verification_emails = set()
        self.vut_api_request_history = {}

    async def check_vut_api_rate_limit(self, interaction):
        now = time.monotonic()
        user_id = interaction.user.id

        for key in list(self.vut_api_request_history):
            self.vut_api_request_history[key] = [
                timestamp
                for timestamp in self.vut_api_request_history[key]
                if now - timestamp < VUT_API_RATE_WINDOW
            ]

            if not self.vut_api_request_history[key]:
                del self.vut_api_request_history[key]

        history = self.vut_api_request_history.get(user_id, [])

        if len(history) >= MAX_VUT_API_REQUESTS:
            await interaction.followup.send(
                "Příliš mnoho požadavků na VUT ověření. Zkus to později.",
                ephemeral=True
            )
            return False

        self.vut_api_request_history.setdefault(user_id, []).append(now)

        return True

    async def check_email_cooldown(self, interaction, email):
        now = time.monotonic()

        self.email_cooldowns = {
            key: expiry
            for key, expiry in self.email_cooldowns.items()
            if expiry > now
        }

        for key in list(self.email_request_history):
            self.email_request_history[key] = [
                timestamp
                for timestamp in self.email_request_history[key]
                if now - timestamp < EMAIL_RATE_WINDOW
            ]

            if not self.email_request_history[key]:
                del self.email_request_history[key]

        user_key = ("user", interaction.user.id)
        email_key = ("email", email.lower().strip())

        remaining = max(
            self.email_cooldowns.get(user_key, 0) - now,
            self.email_cooldowns.get(email_key, 0) - now,
            0
        )

        if remaining > 0:
            await interaction.followup.send(
                f"O nový kód můžeš požádat za {math.ceil(remaining)} s.",
                ephemeral=True
            )
            return False

        for key in (user_key, email_key):
            history = self.email_request_history.get(key, [])

            if len(history) >= MAX_EMAILS_PER_HOUR:
                await interaction.followup.send(
                    "Byl dosažen hodinový limit ověřovacích e-mailů. Zkus to později.",
                    ephemeral=True
                )
                return False

        self.email_cooldowns[user_key] = now + EMAIL_COOLDOWN
        self.email_cooldowns[email_key] = now + EMAIL_COOLDOWN

        for key in (user_key, email_key):
            self.email_request_history.setdefault(key, []).append(now)

        return True

    async def cog_load(self):
        self.panel = VerificationPanel(self)
        self.bot.add_view(self.panel)

    async def cog_unload(self):
        if self.panel is not None:
            self.panel.stop()

    @app_commands.command(name="verifypanel", description="Vytvoří nebo aktualizuje panel ověření.")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(
        channel="Místnost pro panel",
        message_id="ID existujícího panelu"
    )
    async def publish_panel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        message_id: str | None = None
    ):
        if interaction.user.id not in OWNER_IDS:
            await interaction.response.send_message(
                "Tento příkaz může použít pouze owner.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)

        try:
            if message_id is None:
                message = await channel.send(
                    view=VerificationPanel(self)
                )
            else:
                if not message_id.isdecimal():
                    await interaction.followup.send(
                        "Neplatné ID zprávy.",
                        ephemeral=True,
                    )
                    return

                message = await channel.fetch_message(int(message_id))

                if message.author.id != self.bot.user.id or not message.flags.components_v2:
                    await interaction.followup.send(
                        "Vyber existující panel ověření od BizzyBota.",
                        ephemeral=True,
                    )
                    return

                old_view = discord.ui.LayoutView.from_message(message)

                if not any(
                    getattr(item, "custom_id", None) == PANEL_VUT_ID
                    for item in old_view.walk_children()
                ):
                    await interaction.followup.send(
                        "Tato zpráva není panelem ověření.",
                        ephemeral=True,
                    )
                    return

                await message.edit(view=VerificationPanel(self))

        except (discord.HTTPException, ValueError):
            await interaction.followup.send(
                "Panel se nepodařilo uložit. Zkontroluj oprávnění a ID zprávy.",
                ephemeral=True,
            )
            return

        await interaction.followup.send(
            f"Panel je připraven: {message.jump_url}",
            ephemeral=True,
        )

    async def _run_verification(self, interaction, operation, *args):
        user_id = interaction.user.id

        if user_id in self.active_verifications:
            await interaction.response.send_message(
                "Již probíhá tvoje ověření. Počkej na jeho dokončení.",
                ephemeral=True
            )
            return

        self.active_verifications.add(user_id)

        try:
            return await operation(interaction, *args)
        finally:
            self.active_verifications.discard(user_id)

    async def start_vut(self, interaction, id_login):
        return await self._run_verification(
            interaction, self._start_vut, id_login
        )

    async def start_host(self, interaction, mail):
        return await self._run_verification(
            interaction, self._start_host, mail
        )

    async def submit_code(self, interaction, code):
        return await self._run_verification(
            interaction, self._submit_code, code
        )

    async def _defer_member(self, interaction: discord.Interaction) -> bool:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "Ověření je dostupné pouze na serveru.",
                ephemeral=True,
            )
            return False

        await interaction.response.defer(
            ephemeral=True,
            thinking=True,
        )
        return True

    verify = app_commands.Group(
        name="verify",
        description="Ověření uživatele"
    )

    @verify.command(name="vut", description="Zadej své VUT ID (6 číslic) nebo login (např. xlogin00).")
    @app_commands.describe(id_login="VUT ID nebo login (např. 123456 nebo xlogin00)")
    async def verify_vut(self, interaction: discord.Interaction, id_login: str):
        await self.start_vut(interaction, id_login)

    async def _start_vut(self, interaction: discord.Interaction, id_login: str):
        if not await self._defer_member(interaction):
            return

        user_id = interaction.user.id
        ident_norm = id_login.strip().lower()
        if not ident_norm or len(ident_norm) > 80 or not re.fullmatch(r"[a-z0-9._-]+", ident_norm):
            await interaction.followup.send(
                "Zadej platné VUT ID nebo login (bez e-mailové domény).",
                ephemeral=True,
            )
            return
        
        if not await self.check_vut_api_rate_limit(interaction):
            return

        verification_code = generate_verification_code()

        # 1) call VUT API
        try:
            details = await self.bot.vut_api.get_user_details(ident_norm)
        except Exception as e:
            print(f"[VERIFY] VUT API error: {type(e).__name__}")
            await interaction.followup.send(
                "Chyba při komunikaci s VUT API. Zkus to později.",
                ephemeral=True
            )
            return

        if not details:
            await interaction.followup.send(
                "Tento identifikátor (ID/login) nebyl ve VUT systému nalezen.",
                ephemeral=True
            )
            return

        emails_api = [e.strip().lower() for e in (details.get("emaily") or [])]
        if not emails_api:
            await interaction.followup.send(
                "K tomuto VUT účtu nejsou v API uvedené žádné e-maily.",
                ephemeral=True
            )
            return

        # preferuj studentsky email (@stud.*), jinak fallback na prvni
        target_email = None
        for e in emails_api:
            if "@stud." in e:
                target_email = e
                break
        if target_email is None:
            target_email = emails_api[0]

        print(f"[VERIFY] Sending verification mail to: {target_email}")

        with SessionLocal() as session:
            # 2) if ident already verified by someone else -> stop
            dup = (
                session.query(Verification)
                .filter(
                    and_(
                        Verification.verified == True,
                        Verification.user_id != user_id,
                        Verification.mail.endswith(f"||{ident_norm}"),
                    )
                )
                .first()
            )
            if dup:
                await interaction.followup.send(
                    "Tento identifikátor (ID/login) už je ověřen jiným uživatelem.",
                    ephemeral=True
                )
                return

            if not await self.check_email_cooldown(interaction, target_email):
                return

            # delete old unverified attempts of this user
            session.query(Verification).filter(
                and_(Verification.user_id == user_id, Verification.verified == False)
            ).delete(synchronize_session=False)

            # store "mail||ident" (no extra data)
            stored_value = f"{target_email}||{ident_norm}"
            v = Verification(
                user_id=user_id,
                mail=stored_value,
                verification_code=hash_verification_code(verification_code, user_id),
                verified=False
            )
            session.add(v)
            session.commit()

        # 3) send code
        try:
            await asyncio.wait_for(
                asyncio.to_thread(send_verification_mail, target_email, verification_code),
                timeout=15
            )
            masked = target_email[:3] + "…" + target_email.split("@")[-1]
            await interaction.followup.send(
                f"Ověřovací kód byl odeslán na **{masked}**. (Zkontroluj i složku SPAM.)",
                view=CodeActions(self),
                ephemeral=True
            )
        except asyncio.TimeoutError:
            await interaction.followup.send(
                "Odesílání e-mailu trvalo příliš dlouho. Zkus to prosím znovu.",
                ephemeral=True
            )
        except OSError as e:
            print(f"[VERIFY] Mail connection error: {type(e).__name__}")
            await interaction.followup.send(
                "Nelze se připojit k poštovnímu serveru. Zkus to později.",
                ephemeral=True
            )
        except Exception as e:
            print(f"[VERIFY] Mail error: {type(e).__name__}")
            await interaction.followup.send(
                "Došlo k chybě při odesílání e-mailu. Zkus to později.",
                ephemeral=True
            )

    @verify.command(name="host", description="Ověření e-mailem pro hosty (mimo VUT).")
    @app_commands.describe(mail="E-mail, kam poslat ověřovací kód.")
    async def verify_host(self, interaction: discord.Interaction, mail: str):
        await self.start_host(interaction, mail)

    async def _start_host(self, interaction: discord.Interaction, mail: str):
        if not await self._defer_member(interaction):
            return

        user_id = interaction.user.id
        mail_norm = mail.strip().lower()
        if len(mail_norm) > 254 or not re.fullmatch(r"[^@\s|<>(),;:]+@[^@\s|<>(),;:]+[.][^@\s|<>(),;:]+", mail_norm):
            await interaction.followup.send(
                "Zadej platný e-mail.",
                ephemeral=True,
            )
            return
        verification_code = generate_verification_code()

        with SessionLocal() as session:
            dup = (
                session.query(Verification)
                .filter(
                    and_(
                        Verification.verified == True,
                        Verification.user_id != user_id,
                        (Verification.mail == mail_norm) | (Verification.mail.like(f"{mail_norm}||%")),
                    )
                )
                .first()
            )
            if dup:
                await interaction.followup.send(
                    "Tento e-mail je již použit jiným ověřeným uživatelem.",
                    ephemeral=True
                )
                return

            if not await self.check_email_cooldown(interaction, mail_norm):
                return

            session.query(Verification).filter(
                and_(Verification.user_id == user_id, Verification.verified == False)
            ).delete(synchronize_session=False)

            v = Verification(
                user_id=user_id,
                mail=mail_norm,
                verification_code=hash_verification_code(verification_code, user_id),
                verified=False
            )
            session.add(v)
            session.commit()

        try:
            await asyncio.wait_for(
                asyncio.to_thread(send_verification_mail, mail_norm, verification_code),
                timeout=15
            )
            masked = mail_norm[:3] + "…" + mail_norm.split("@")[-1]
            await interaction.followup.send(
                f"Ověřovací kód byl odeslán na **{masked}**. (Zkontroluj i složku SPAM.)",
                view=CodeActions(self),
                ephemeral=True
            )
        except asyncio.TimeoutError:
            await interaction.followup.send(
                "Odesílání e-mailu trvalo příliš dlouho. Zkus to prosím znovu.",
                ephemeral=True
            )
        except OSError as e:
            print(f"[VERIFY] Mail connection error: {type(e).__name__}")
            await interaction.followup.send(
                "Nelze se připojit k poštovnímu serveru. Zkus to později.",
                ephemeral=True
            )
        except Exception as e:
            print(f"[VERIFY] Mail error: {type(e).__name__}")
            await interaction.followup.send(
                "Došlo k chybě při odesílání e-mailu. Zkus to později.",
                ephemeral=True
            )

    @verify.command(name="code", description="Zadej ověřovací kód.")
    async def verify_code(self, interaction: discord.Interaction, code: str):
        await self.submit_code(interaction, code)

    async def _submit_code(self, interaction: discord.Interaction, code: str):
        if not await self._defer_member(interaction):
            return

        code = code.strip().upper()

        user_id = interaction.user.id

        with SessionLocal() as session:
            v = (
                session.query(Verification)
                .filter(Verification.user_id == user_id)
                .order_by(Verification.id.desc())
                .first()
            )

            if v is None:
                await interaction.followup.send(
                    "Zatím nemáš kód. V panelu ověření vyber VUT účet nebo Host.",
                    ephemeral=True,
                )
                return

            if v.verified:
                await interaction.followup.send("Již jsi ověřen.", ephemeral=True)
                return

            now = datetime.now(timezone.utc).replace(tzinfo=None)

            if now >= v.created_at + timedelta(minutes=CODE_EXPIRATION_MINUTES):
                await interaction.followup.send(
                    "Platnost ověřovacího kódu vypršela. Vyžádej si nový kód.",
                    ephemeral=True
                )
                return

            if v.failed_attempts >= MAX_FAILED_ATTEMPTS:
                await interaction.followup.send(
                    "Překročil jsi maximální počet pokusů. Vyžádej si nový kód.",
                    ephemeral=True
                )
                return

            if not v.verification_code.startswith("hmac:v1:"):
                await interaction.followup.send(
                    "Vyžádej si prosím nový ověřovací kód.",
                    ephemeral=True
                )
                return

            attempt_now = time.monotonic()

            for key in list(self.failed_attempt_history):
                self.failed_attempt_history[key] = [
                    timestamp
                    for timestamp in self.failed_attempt_history[key]
                    if attempt_now - timestamp < FAILED_ATTEMPT_RATE_WINDOW
                ]

                if not self.failed_attempt_history[key]:
                    del self.failed_attempt_history[key]

            history = self.failed_attempt_history.get(user_id, [])

            if len(history) >= MAX_FAILED_ATTEMPTS_PER_HOUR:
                await interaction.followup.send(
                    "Byl dosažen hodinový limit pokusů o ověření. Zkus to později.",
                    ephemeral=True
                )
                return

            if not hmac.compare_digest(
                hash_verification_code(code, user_id),
                v.verification_code
            ):
                v.failed_attempts += 1
                session.commit()

                self.failed_attempt_history.setdefault(user_id, []).append(attempt_now)

                if len(self.failed_attempt_history[user_id]) >= MAX_FAILED_ATTEMPTS_PER_HOUR:
                    await interaction.followup.send(
                        "Byl dosažen hodinový limit pokusů o ověření. Zkus to později.",
                        ephemeral=True
                    )
                    return

                remaining = MAX_FAILED_ATTEMPTS - v.failed_attempts

                if remaining == 0:
                    await interaction.followup.send(
                        "Překročil jsi maximální počet pokusů. Vyžádej si nový kód.",
                        ephemeral=True
                    )
                else:
                    await interaction.followup.send(
                        f"Chybný kód. Zbývající počet pokusů: {remaining}.",
                        view=CodeActions(self),
                        ephemeral=True
                    )
                return

            ver_id = v.id
            stored_value = v.mail  # "mail||ident" OR just "mail"

        parts = stored_value.split("||", 1)
        mail_value = parts[0].strip().lower()
        ident_value = parts[1].strip().lower() if len(parts) == 2 else None

        if mail_value in self.active_verification_emails:
            await interaction.followup.send(
                "Ověření tohoto e-mailu již probíhá. Zkus to později.",
                ephemeral=True
            )
            return

        self.active_verification_emails.add(mail_value)

        try:
            return await self._complete_verification(
                interaction, user_id, ver_id, mail_value, ident_value
            )
        finally:
            self.active_verification_emails.discard(mail_value)

    async def _complete_verification(
        self, interaction, user_id, ver_id, mail_value, ident_value
    ):
        specific_role_id = None

        with SessionLocal() as session:
            dup = (
                session.query(Verification)
                .filter(
                    Verification.verified == True,
                    Verification.user_id != user_id,
                    (
                        (Verification.mail == mail_value)
                        | Verification.mail.startswith(
                            f"{mail_value}||", autoescape=True
                        )
                    )
                )
                .first()
            )

        if dup:
            await interaction.followup.send(
                "Tento e-mail je již použit jiným ověřeným uživatelem.",
                ephemeral=True
            )
            return

        # runtime only
        fp_year_role_id = None

        if ident_value:
            try:
                details = await self.bot.vut_api.get_user_details(ident_value)
                if details:
                    emails_api = [e.strip().lower() for e in (details.get("emaily") or [])]
                    vztahy = details.get("vztahy") or []

                    if mail_value in emails_api and vztahy:
                        typy_studia = set()
                        has_fp_student_study = False

                        for vztah in vztahy:
                            typ_studia_info = vztah.get("typ_studia") or {}
                            zkratka_typu = (typ_studia_info.get("zkratka") or "").strip().upper()

                            fakulta_info = vztah.get("fakulta") or {}
                            fak_zkr = (fakulta_info.get("zkratka") or "").strip().upper()

                            pozice = (vztah.get("pozice") or "").strip().lower()

                            if zkratka_typu:
                                typy_studia.add(zkratka_typu)

                            if (
                                fak_zkr == "FP"
                                and pozice == "student"
                                and zkratka_typu in {"B", "N", "C4"}
                            ):
                                has_fp_student_study = True

                        # FP studium ma prioritu
                        if has_fp_student_study:
                            specific_role_id = ROLE_FP_ID

                            rok, typ = extract_fp_study_info(details)
                            if rok is not None and typ is not None:
                                fp_year_role_id = pick_fp_year_role_id(rok, typ)

                        elif "D" in typy_studia:
                            specific_role_id = ROLE_DOKTORAND_ID

                        elif typy_studia and typy_studia.issubset({"B", "N", "C4"}):
                            specific_role_id = ROLE_VUT_ID

                        else:
                            specific_role_id = ROLE_VUT_STAFF_ID

            except Exception as e:
                print(f"[VUT API] Role verification error: {type(e).__name__}")

        if specific_role_id is None:
            if is_muni_mail(mail_value):
                specific_role_id = ROLE_MUNI_ID
            else:
                specific_role_id = ROLE_HOST_ID

        trust_roles_priority = {
            ROLE_HOST_ID: 0,
            ROLE_MUNI_ID: 1,
            ROLE_VUT_ID: 2,
            ROLE_FP_ID: 3,
            ROLE_DOKTORAND_ID: 4,
            ROLE_VUT_STAFF_ID: 5,
        }

        guild = interaction.guild

        verified_role = discord.utils.get(guild.roles, name="Verified")
        if not verified_role:
            verified_role = await guild.create_role(name="Verified")

        if verified_role not in interaction.user.roles:
            await interaction.user.add_roles(verified_role)

        current_trust_roles = [r for r in interaction.user.roles if r.id in trust_roles_priority]

        current_best_role = None
        current_best_priority = -1
        for r in current_trust_roles:
            prio = trust_roles_priority[r.id]
            if prio > current_best_priority:
                current_best_priority = prio
                current_best_role = r

        new_role_priority = trust_roles_priority[specific_role_id]

        if current_best_role is not None:
            if current_best_priority > new_role_priority:
                to_remove = [
                    r for r in current_trust_roles
                    if r.id != current_best_role.id
                ]

                if current_best_role.id != ROLE_FP_ID:
                    to_remove.extend(
                        r for r in interaction.user.roles
                        if r.id in FP_YEAR_ROLE_IDS
                    )

                if to_remove:
                    await interaction.user.remove_roles(*to_remove)

                with SessionLocal() as session:
                    rec = session.get(Verification, ver_id)
                    if rec and not rec.verified:
                        session.delete(rec)
                        session.commit()

                await interaction.followup.send(
                    f"Ověření bylo úspěšné. Tvá role zůstává '{current_best_role.name}' (vyšší úroveň důvěry).",
                    ephemeral=True
                )
                return
            else:
                to_remove = [
                    r for r in current_trust_roles
                    if r.id != specific_role_id
                ]
                if to_remove:
                    await interaction.user.remove_roles(*to_remove)

        specific_role = guild.get_role(specific_role_id)
        if specific_role is None:
            await interaction.followup.send(
                "Chyba: cílová role na serveru neexistuje (špatné ROLE_ID nebo role byla smazána).",
                ephemeral=True
            )
            return

        if specific_role not in interaction.user.roles:
            await interaction.user.add_roles(specific_role)

        if specific_role_id != ROLE_FP_ID:
            to_remove = [
                r for r in interaction.user.roles
                if r.id in FP_YEAR_ROLE_IDS
            ]
            if to_remove:
                await interaction.user.remove_roles(*to_remove)

        # Add FP year role (runtime decision only)
        if specific_role_id == ROLE_FP_ID and fp_year_role_id:
            year_role = guild.get_role(fp_year_role_id)
            if year_role:
                # remove other FP year roles so user has only one
                to_remove = [r for r in interaction.user.roles if r.id in FP_YEAR_ROLE_IDS and r.id != fp_year_role_id]
                if to_remove:
                    await interaction.user.remove_roles(*to_remove)

                if year_role not in interaction.user.roles:
                    await interaction.user.add_roles(year_role)

        with SessionLocal() as session:
            rec = session.get(Verification, ver_id)
            if rec:
                rec.verified = True
                rec.verification_code = ""
                (
                    session.query(Verification)
                    .filter(
                        Verification.user_id == user_id,
                        Verification.id != ver_id
                    )
                    .delete(synchronize_session=False)
                )
                session.commit()

        role_name = specific_role.name if specific_role else "neznamou roli"
        extra = ""
        if specific_role_id == ROLE_FP_ID and fp_year_role_id:
            yr = guild.get_role(fp_year_role_id)
            if yr:
                extra = f" a také '{yr.name}'"

        await interaction.followup.send(
            f"Ověření bylo úspěšné! Byly ti přidělené role 'Verified' a '{role_name}'{extra}.",
            ephemeral=True
        )


async def setup(bot):
    await bot.add_cog(Verify(bot))

    GUILD_ID = int(os.getenv("GUILD_ID", "0"))
    if GUILD_ID:
        guild = discord.Object(id=GUILD_ID)
        bot.tree.add_command(Verify.verify, guild=guild)
        print(f"[verify] group 'verify' registered for guild {GUILD_ID}")
    else:
        bot.tree.add_command(Verify.verify)
        print("[verify] group 'verify' registered (global)")
