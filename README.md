# BizzyBot — BUT FBM Discord Bot

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

BizzyBot is a custom Discord bot developed for the **unofficial student community of the Brno University of Technology – Faculty of Business and Management (BUT FBM)**.

Designed around the needs of students, it combines university account verification, better subject channel search, automated role management, faculty news and everyday student utilities in a single Discord bot.

**[Join the Discord server](https://discord.gg/TnDwKvSPHG)** · **[About the community](https://gr3i.github.io/fp_discord.html)**

## Key Features

### Subject Channel Search

A custom interactive search engine that helps students find subject channels by their name, abbreviation or description without navigating through numerous categories.

For a detailed feature comparison with Discord's native Browse Channels, including the scoring system, similarity calculation and practical test results, see **[Browse Channels vs. BizzyBot](text_files/browse_channels_function.md)** (in Czech).

### Interactive Verification & Onboarding

New members can verify directly from an interactive panel in the server's verification channel (`#jail`). Built with Discord Components V2, the panel uses persistent buttons and modal forms to simplify onboarding.

- University account verification using a VUT ID or login and an email verification code.
- Email verification for guests and users outside VUT.
- Contextual help with direct links to Outlook and the Microsoft email quarantine.
- Presence-aware support that prioritizes online, Do Not Disturb and idle members of the moderation team, with a limited fallback contact list.
- Private verification responses and automatic keyword-based assistance.
- Traditional `/verify` commands remain available, including for members upgrading their existing verification status.
- A DM onboarding checklist helps newly verified members navigate the community.

### University Integration & Role Management

- Integration with the VUT Person API for university account lookup and affiliation-based verification.
- Automatic assignment of the `Verified` role and the appropriate affiliation role: `Host`, `MUNI`, `VUT`, `FP`, `Doktorand` or `VUT STAFF`.
- Automatic academic year role assignment and synchronization for FBM students.
- Periodic role synchronization and former-student role cleanup.
- Role hierarchy checks to prevent verification from downgrading an existing affiliation.
- Restricted staff tools for verification lookups and role management.

### Faculty News & Events

- Automated monitoring of faculty news and events.
- Duplicate detection to reduce repeated announcements.
- Staff tools for reviewing pending items, checking sources and viewing statistics.

### Student Utilities

| Feature | Description |
| --- | --- |
| Faculty room finder | Locate rooms using visual floor maps. |
| Subject reviews | Read, submit and manage student reviews of courses. |
| Reminders | Create and manage personal reminders. |
| Message bookmarks | Save useful messages via DM. |
| Role selection | Manage available self-assignable roles. |
| Help resources | Keyword-triggered guidance, including a server navigation video and the freshman handbook. |
| Invite QR code | Share the community invitation. |

## Selected Commands

| Command | Description |
| --- | --- |
| `/verify vut` | Start university account verification. |
| `/verify host` | Start guest email verification. |
| `/verify code` | Submit an email verification code. |
| `/room` | Locate a room at the faculty. |
| `/hodnoceni` | Browse and manage subject reviews. |
| `/reminder` | Create, list or cancel reminders. |
| `/role` | Manage self-assignable roles. |
| `/roleinfo` | Display information about server roles. |
| `/pozvanka` | Display the server invitation QR code. |
| `/bot info` | Display bot status and runtime information. |

Restricted commands include `/whois`, `/verifypanel`, `/subjectsearchpanel`, `/fpnewscheck`, `/fpeventcheck`, `/fppending` and `/fpstats`.

## Project Structure

```text
BizzyBot/
├── .github/workflows/  # Automated deployment
├── assets/             # Faculty floor maps and visual assets
├── cogs/               # Commands, event listeners and background tasks
├── db/                 # SQLAlchemy models and database session
├── services/           # VUT API and faculty news/event integrations
├── text_files/         # Community resources and feature documentation
├── tools/              # Development utilities
├── utils/              # Verification UI, email and shared helpers
├── bot.py              # Application entry point
├── config.py           # Environment-based configuration
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

## Technologies & Deployment

- Python 3.11+
- discord.py >= 2.6.4, < 3
- SQLAlchemy 2.x and SQLite
- aiohttp, requests, Beautiful Soup and Pillow
- Docker and Docker Compose
- GitHub Actions for automated deployment

The production deployment runs in Docker on Oracle Cloud. Docker Compose provides automatic container restarts and persistent database storage.

### Configuration

Create a `.env` file with the appropriate credentials and configuration, for example:

```dotenv
DISCORD_TOKEN=your_discord_token
GUILD_ID=your_guild_id
OWNER_ID=your_owner_id
DATABASE_URL=sqlite:///db/app.db
SENDER_MAIL=your_sender_email
SENDER_PASSWORD=your_smtp_password
VUT_API_KEY=your_vut_api_key
```

VUT API authentication also supports OAuth 2.0 client credentials. See `config.py` for the available settings. Enable the Server Members, Message Content and Presence privileged intents in the Discord Developer Portal.

This bot is tailored to a specific community. Deploying it on another server requires adapting server-specific channel, role and user IDs in the source code, as well as obtaining the appropriate API credentials.

### Running locally

```bash
pip install -r requirements.txt
python bot.py
```

### Running with Docker

```bash
docker compose up --build -d
```

## Security & Privacy

- Unique email-based verification and role hierarchy checks.
- Permission-aware channel search with private results.
- Restricted administrative and moderation commands.
- Verification codes are intended only for the account holder and must never be shared with staff.
- Credentials are configured through environment variables rather than committed to the repository.

## Contact & License

For suggestions, questions or bug reports, contact [gr3i](https://github.com/gr3i) or open an issue in this repository.

Released under the [MIT License](LICENSE).

### Inspiration

[Rubbergod Bot — BUT FIT Discord](https://github.com/vutfitdiscord/rubbergod)