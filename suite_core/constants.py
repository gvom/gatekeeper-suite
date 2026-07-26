"""Versioned constants shared by runtime and tooling."""
SUITE_VERSION = "2.0.0"
SCHEMA_VERSION = 2
MANIFEST_FILENAME = "installation.json"
DRAFT_FILENAME = "setup-draft.json"
TRANSACTION_DIRNAME = "transactions"
PROFILE_DIRNAME = "profiles"
RECOVERY_DIRNAME = "recovery"

# Telegram chat IDs are integers; groups and channels are negative. Supplying the bot
# @username instead is the classic misconfiguration, and Telegram refuses delivery
# without reporting a local error.
TELEGRAM_CHAT_ID_REGEX = r"^-?\d+$"
