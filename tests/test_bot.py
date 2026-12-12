import bot

ENV_NAMES = (
    "DISCORD_TOKEN",
    "OPENCODE_API_KEY",
    "OPENCODE_BASE_URL",
    "DATABASE_URL",
)


def test_missing_environment_requires_the_opencode_base_url(monkeypatch):
    for name in ENV_NAMES:
        monkeypatch.setattr(bot, name, "set")
    monkeypatch.setattr(bot, "OPENCODE_BASE_URL", None)

    assert bot.missing_environment() == ["OPENCODE_BASE_URL"]


def test_missing_environment_lists_every_unset_value(monkeypatch):
    for name in ENV_NAMES:
        monkeypatch.setattr(bot, name, None)

    assert bot.missing_environment() == list(ENV_NAMES)
