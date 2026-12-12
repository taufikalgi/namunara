from types import SimpleNamespace

import httpx
import pytest
from openai import APIStatusError, APITimeoutError

from cogs.translation_cog import TranslationCog

REQUEST = httpx.Request("POST", "https://example.invalid/v1/chat/completions")


class FakeCompletions:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def make_cog(outcomes):
    completions = FakeCompletions(outcomes)
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    bot = SimpleNamespace(openai_client=client, opencode_model="test-model")
    return TranslationCog(bot), completions


def make_message(**overrides):
    values = dict(
        guild=SimpleNamespace(id=100),
        author=SimpleNamespace(bot=False),
        webhook_id=None,
        channel=SimpleNamespace(id=1),
        content="hello",
        attachments=[],
        stickers=[],
    )
    values.update(overrides)
    values["is_system"] = lambda: False
    return SimpleNamespace(**values)


def test_cog_message_filter_ignores_bot_and_webhook_messages():
    cog, _ = make_cog([])
    assert cog._should_process(make_message())

    assert not cog._should_process(make_message(author=SimpleNamespace(bot=True)))
    assert not cog._should_process(make_message(webhook_id=999))


def test_cog_message_filter_accepts_attachment_only_messages():
    cog, _ = make_cog([])

    assert not cog._should_process(make_message(content=""))
    assert cog._should_process(
        make_message(content="", attachments=[SimpleNamespace(filename="a.png")])
    )


def test_configs_use_channel_id_as_the_config_id():
    cog, _ = make_cog([])
    rows = [SimpleNamespace(id=2, guild_id=100, language="Japanese")]

    assert cog._configs(rows) == [
        {"channel_id": 2, "guild_id": 100, "language": "Japanese"}
    ]


async def test_translation_retries_once_after_timeout():
    success = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=" こんにちは "))]
    )
    cog, completions = make_cog([APITimeoutError(REQUEST), success])

    result = await cog._translate("hello", "Japanese")

    assert result == "こんにちは"
    assert len(completions.calls) == 2
    assert completions.calls[0]["model"] == "test-model"
    assert completions.calls[0]["reasoning_effort"] == "low"
    assert completions.calls[0]["timeout"] == 20.0


async def test_translation_does_not_retry_a_client_error():
    error = APIStatusError(
        "bad request", response=httpx.Response(400, request=REQUEST), body=None
    )
    cog, completions = make_cog([error])

    with pytest.raises(APIStatusError):
        await cog._translate("hello", "Japanese")
    assert len(completions.calls) == 1
