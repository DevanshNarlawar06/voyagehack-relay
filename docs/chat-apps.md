# Relay in Slack, Discord and WhatsApp

HR and employees can use Relay from the chat app they already have open: ask questions, get told
when something needs them, and settle routine tasks. Slack has its own guide, [slack.md](slack.md).
This page covers Discord and WhatsApp, and how anyone connects their account to any of the three.

**Status:** Discord and Slack have been tried with real bots and accounts: connecting, an alert, and a decision
with a reason. WhatsApp is tested against a stand-in for Meta, not yet with a real account.

## What people can do

| Send this | What happens |
|---|---|
| A question, such as "What is my notice period?" | The same answer as Ask Relay on the website |
| `inbox` | Up to five things waiting for you |
| `confidential: ...` | Goes to a named person in HR; no AI reads it |
| `help` | The list of what you can send |
| `disconnect` | Relay forgets this account |

New tasks and reminders arrive on their own, as a direct message to each person who can act on them.

## What stays on the website

| Decided in chat | Decided on the website |
|---|---|
| A document that does not match the record | Hiring and offers |
| An overdue laptop, access card or upload | Resignations, probation, performance |
| A failed routine step | Pay, payroll, PF and ESI |
| A question passed to HR | Personal data requests, confidential reports |

For the right-hand column the chat message says only what kind of decision is waiting, with a link:
no name, no details, no buttons. The server also refuses such a decision if someone sends it by hand.
Anything Relay cannot place counts as sensitive. The rules are in `relay/chat_apps/cards.py`.

"I want to resign" in Discord or WhatsApp goes to HR as a message. It does not start an exit.

The same rule applies in Slack. There, cards go to the team's channel (`#hr-ops` and so on), or by
direct message when a named person has the task. "I want to resign" in a Slack message still starts
the exit; the manager accepts it on the website.

## Connect your account

1. Sign in to Relay, open **Chat apps** and choose **Connect**.
2. Send the code to Relay in that app, for example `link ABCD-2345`.

The code works once, for ten minutes. Whoever sends it is connected as you, so do not share it. One
chat account serves one person. Someone whose employment has ended is disconnected automatically.

## Set up Discord (about 15 minutes, free)

1. Open the [Discord developer portal](https://discord.com/developers/applications), choose **New
   Application** and name it Relay.
2. On the **Bot** page choose **Reset Token**. Put the token in `.env` as `DISCORD_BOT_TOKEN`.
   Leave the privileged intents off: Relay does not need them.
3. On the **OAuth2** page, under the URL generator, tick `bot`, open the URL it gives you and add the
   bot to your company's server. It needs no server permissions.
4. Put an invite link to that server in `DISCORD_INVITE_URL`. People must share a server with the bot
   before it can message them, and must allow direct messages from server members.
5. Run `uv run relay discord` beside the API and the worker.

Discord needs no public web address.

## Set up WhatsApp (about an hour, then Meta's review)

Relay talks to Meta's official Cloud API directly.

1. In [Meta for Developers](https://developers.facebook.com/apps) create a **Business** app and add
   the **WhatsApp** product. Meta gives you a test number, which can write only to numbers you add to
   its list.
2. Fill in `.env`:

   | Name | Where to find it |
   |---|---|
   | `WHATSAPP_PHONE_NUMBER_ID` | WhatsApp > API Setup (the id, not the phone number) |
   | `WHATSAPP_ACCESS_TOKEN` | API Setup for a short-lived one; a system user's token for real use |
   | `WHATSAPP_APP_SECRET` | App settings > Basic |
   | `WHATSAPP_VERIFY_TOKEN` | Make up a long random value |
   | `WHATSAPP_NUMBER` | The number people write to, digits only with country code |

3. Start the API at a public `https://` address.
4. In WhatsApp > Configuration set the callback URL to
   `https://<your API>/api/v1/webhooks/whatsapp`, enter the same verify token, and subscribe to
   **messages**.
5. Run `uv run relay whatsapp` beside the API and the worker. It sends cards and reminders.
6. For real use, verify the business with Meta and add your own number.

### The 24-hour rule

Relay may write freely for 24 hours after a person's last message. After that Meta allows only a
template it has approved. Create one, category **Utility**, for example:

> You have something waiting in Relay. Reply "inbox" to see it.

Put its name in `WHATSAPP_TEMPLATE` (and its language in `WHATSAPP_TEMPLATE_LANGUAGE`). Relay sends it
at most once a day per person, and only if something is waiting; the cards follow once they reply.
Without a template, cards wait until the person writes. Meta charges for templates, so check its
[pricing](https://developers.facebook.com/docs/whatsapp/pricing) before connecting every employee.

### Before using it with real employees

- Meta does not allow general-purpose AI assistants on WhatsApp. Relay answers HR questions for one
  company, which looks like the business use Meta allows, but we have not had that confirmed.
- Routine cards include the person's name, and questions go through Meta or Discord in full. Check
  that your privacy notice covers this. ID numbers in cards are hidden.

## One process instead of several

Set `RELAY_CHAT_APPS_IN_API=true` to run Slack, the Discord bot and the WhatsApp sender inside the API
process, for hosts that allow only one. Use it with a single API process, or messages may be sent
twice. If the host puts idle services to sleep, the Discord bot and reminders stop while it sleeps.

## Good to know

- Account ids and phone numbers are encrypted, and looked up by a hash that uses
  `RELAY_ENCRYPTION_KEY`. If that key changes, everyone has to connect again.
- Files are refused. Documents go through the upload link only.
- Migration `0012` adds four tables and changes none.
