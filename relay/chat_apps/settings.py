"""Keys and addresses for the chat apps, from the environment or `.env`. Blank means switched off."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict

from relay.config import REPO_ROOT


class ChatAppSettings(BaseSettings):
    """Everything the chat apps read from the environment."""

    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    slack_bot_token: str = ""
    slack_app_token: str = ""  # opens the connection to Slack, so no public address is needed
    discord_bot_token: str = ""
    discord_invite_url: str = ""  # the server people join so the bot may message them
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_app_secret: str = ""  # signs every webhook, so without it nothing is accepted
    whatsapp_verify_token: str = ""
    whatsapp_number: str = ""  # digits only, with country code, for the "open WhatsApp" link
    whatsapp_template: str = ""  # approved template used when the 24-hour window is closed
    whatsapp_template_language: str = "en"
    relay_console_origin: str = "http://localhost:3000"
    # Small hosts: run Slack, the Discord bot and the WhatsApp sender inside the API process.
    relay_chat_apps_in_api: bool = False

    @property
    def whatsapp_ready(self) -> bool:
        """True when Relay can both receive and answer WhatsApp messages."""
        return bool(
            self.whatsapp_access_token
            and self.whatsapp_phone_number_id
            and self.whatsapp_app_secret
            and self.whatsapp_verify_token
        )

    def ready(self, app: str) -> bool:
        """True when `app` has the keys it needs."""
        return {
            "slack": bool(self.slack_bot_token and self.slack_app_token),
            "discord": bool(self.discord_bot_token),
            "whatsapp": self.whatsapp_ready,
        }[app]
