"""Relay in Discord and WhatsApp: one shared layer, one thin adapter per app (docs/chat-apps.md).

Nothing here decides anything itself. Messages take the web chat's intake path and decisions take
the console's path, as the Relay user who linked the account.
"""
