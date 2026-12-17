"""Konstanter for Skoleintra."""

from datetime import timedelta

DOMAIN = "skoleintra"

CONF_HOST = "host"
CONF_CHILDREN = "children"

HOST_SUFFIX = ".skoleintra.dk"

# Hentes hver halve time i dagtimerne og ellers først igen næste morgen.
UPDATE_INTERVAL = timedelta(minutes=30)
DAY_START_HOUR = 6
DAY_END_HOUR = 22

MAX_CONVERSATIONS = 25
MAX_MESSAGES = 40
MAX_NOTICES = 40
MESSAGE_DAYS = 30
RECENT_DAYS = 7
MAX_TEXT = 20000
# Så mange dage bliver en overskreden lektie stående på listen.
HOMEWORK_PAST_DAYS = 3

EVENT_NEW_MESSAGE = "skoleintra_ny_besked"
EVENT_NEW_NOTICE = "skoleintra_nyt_opslag"
ISSUE_CONTACTS = "confirm_contacts"
