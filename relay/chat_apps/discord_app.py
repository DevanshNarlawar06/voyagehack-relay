"""The Discord bot: direct messages only, over Discord's gateway, so it needs no public address.

Cards never go to a server channel, where other people could read them.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import discord

from relay.chat_apps.accounts import Sender
from relay.chat_apps.cards import Card, label
from relay.chat_apps.service import NO_FILES, ChatApps, Content, Outcome

log = logging.getLogger(__name__)
_DANGER = ("reject", "override", "fail", "refer")
_MAX_CONTENT, _MAX_EMBED, _MAX_TITLE = 2000, 4000, 250
_MAX_BUTTONS = 25


def sender_of(user: discord.abc.User) -> Sender:
    """A Discord account. Its id is also where to write to."""
    return Sender(key=str(user.id), address=str(user.id))


class ReasonForm(discord.ui.Modal):
    """Asks why, for a reject, an override or going against the suggestion."""

    reason: discord.ui.TextInput[ReasonForm] = discord.ui.TextInput(
        label="Reason", style=discord.TextStyle.paragraph, max_length=1000
    )

    def __init__(self, task_id: str, option: str) -> None:
        """Remember which decision the reason is for."""
        super().__init__(title=label(option)[:45])
        self.task_id, self.option = task_id, option

    async def on_submit(self, interaction: discord.Interaction[Any]) -> None:
        """Decide with the reason given."""
        await interaction.response.defer()
        await _decide(interaction, self.task_id, self.option, str(self.reason.value))


class DecideButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"relay:(?P<task>[0-9a-f-]{36}):(?P<option>[a-z0-9_]{1,50})",
):
    """One option on a card. It carries only the task and option, so it survives a restart."""

    def __init__(self, task_id: str, option: str) -> None:
        """Draw the button for one option."""
        danger = any(word in option for word in _DANGER)
        super().__init__(
            discord.ui.Button(
                label=label(option)[:80],
                style=discord.ButtonStyle.danger if danger else discord.ButtonStyle.primary,
                custom_id=f"relay:{task_id}:{option}",
            )
        )
        self.task_id, self.option = task_id, option

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction[Any], item: discord.ui.Item[Any], match: re.Match[str]
    ) -> DecideButton:
        """Rebuild the button from the id Discord sends back."""
        return cls(match["task"], match["option"])

    async def callback(self, interaction: discord.Interaction[Any]) -> None:
        """Decide, or ask why first. Discord allows three seconds before the first answer."""
        service: ChatApps = interaction.client.service
        found = await asyncio.to_thread(
            service.check, sender_of(interaction.user), self.task_id, self.option
        )
        if found.kind == "needs_reason":
            await interaction.response.send_modal(ReasonForm(self.task_id, self.option))
        elif found.kind == "ready":
            await interaction.response.defer()
            await _decide(interaction, self.task_id, self.option, "")
        else:
            await interaction.response.send_message(found.text)


async def _decide(
    interaction: discord.Interaction[Any], task_id: str, option: str, reason: str
) -> None:
    service: ChatApps = interaction.client.service
    outcome: Outcome = await asyncio.to_thread(
        service.decide, sender_of(interaction.user), task_id, option, reason
    )
    if outcome.kind == "decided":
        done = discord.Embed(title=outcome.title[:_MAX_TITLE], description=outcome.text)
        await interaction.edit_original_response(embed=done, view=None)
    else:
        await interaction.followup.send(outcome.text)


def draw(content: Content) -> dict[str, Any]:
    """Arguments for Discord's `send`: plain text, or a card with one button per option."""
    if isinstance(content, str):
        return {"content": content[:_MAX_CONTENT]}
    escape = discord.utils.escape_markdown
    embed = discord.Embed(
        title=escape(content.title)[:_MAX_TITLE],
        description=escape(content.body)[:_MAX_EMBED],
        url=content.url,
    )
    view = discord.ui.View(timeout=None)
    for option in content.options[: _MAX_BUTTONS - 1]:
        view.add_item(DecideButton(content.task_id, option))
    view.add_item(discord.ui.Button(label="Open in Relay", url=content.url))
    return {"embed": embed, "view": view}


class RelayBot(discord.Client):
    """Moves text and cards between Discord and `ChatApps`."""

    def __init__(self, service: ChatApps, *, poll_seconds: float = 5.0) -> None:
        """Ask Discord only for direct messages; reading other messages is never requested."""
        intents = discord.Intents.none()
        intents.guilds = True
        intents.dm_messages = True
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.service, self._poll_seconds = service, poll_seconds
        self._poster: asyncio.Task[None] | None = None

    async def setup_hook(self) -> None:
        """Register the buttons and start sending what is waiting."""
        self.add_dynamic_items(DecideButton)
        self._poster = asyncio.create_task(self._post_forever())

    async def on_message(self, message: discord.Message) -> None:
        """Answer a person's direct message."""
        if message.author.bot or message.guild is not None:
            return
        if not message.content:
            await message.channel.send(NO_FILES)
            return
        try:
            answers = await asyncio.to_thread(
                self.service.receive, sender_of(message.author), message.content
            )
        except Exception:  # never log the message itself
            log.exception("discord: a message could not be handled")
            answers = ["Something went wrong on our side. Please try again."]
        for answer in answers:
            await message.channel.send(**draw(answer))

    async def _post_forever(self) -> None:
        await self.wait_until_ready()
        while not self.is_closed():
            try:
                await self.post_waiting()
            except Exception:
                log.exception("discord: sending failed; trying again")
            await asyncio.sleep(self._poll_seconds)

    async def post_waiting(self) -> int:
        """Send every new card and reminder once; returns how many were sent."""
        loop = asyncio.get_running_loop()

        def send(address: str, content: Content) -> None:
            asyncio.run_coroutine_threadsafe(self._send(address, content), loop).result(30)

        return await asyncio.to_thread(self.service.deliver, send)

    async def _send(self, address: str, content: Content) -> None:
        user = await self.fetch_user(int(address))
        await user.send(**draw(content))


__all__ = ["Card", "DecideButton", "ReasonForm", "RelayBot", "draw", "sender_of"]
