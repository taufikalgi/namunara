from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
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


MAPPINGS = [
    {
        "id": 1,
        "original_message_id": 10,
        "original_channel_id": 1,
        "translated_message_id": 11,
        "translation_channel_id": 2,
    },
    {
        "id": 2,
        "original_message_id": 10,
        "original_channel_id": 1,
        "translated_message_id": 12,
        "translation_channel_id": 3,
    },
]


def async_users(user_ids):
    async def generate():
        for user_id in user_ids:
            yield SimpleNamespace(id=user_id)

    return generate()


class FakeMessage:
    def __init__(self, message_id, reaction_users=()):
        self.id = message_id
        self.reactions = [SimpleNamespace(emoji="👍", users=lambda: async_users(reaction_users))]
        self.added = []
        self.removed = []
        self.channel = None

    async def add_reaction(self, emoji):
        self.added.append(str(emoji))

    async def remove_reaction(self, emoji, member):
        self.removed.append((str(emoji), member))


class FakeChannel:
    def __init__(self, channel_id, message):
        self.id = channel_id
        self.guild = SimpleNamespace(me="bot-member")
        self.message = message
        message.channel = self

    async def fetch_message(self, message_id):
        assert message_id == self.message.id
        return self.message


def make_reaction_cog(channels):
    bot = SimpleNamespace(
        user=SimpleNamespace(id=99),
        get_channel=lambda channel_id: channels.get(channel_id),
        openai_client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace())),
        opencode_model="test-model",
    )
    cog = TranslationCog(bot)
    cog.spawned = []
    cog._spawn = cog.spawned.append
    cog._mapping_refs = AsyncMock(return_value=MAPPINGS)
    return cog


async def run_spawned(cog):
    for spawned in cog.spawned:
        await spawned
    cog.spawned.clear()


class FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def add(self, *args):
        pass

    async def commit(self):
        pass


async def test_unreadable_attachment_does_not_stop_the_message():
    cog, _ = make_cog([])
    unreadable = SimpleNamespace(
        url="u2",
        filename="broken.png",
        size=10,
        read=AsyncMock(side_effect=RuntimeError("CDN unavailable")),
    )
    readable = SimpleNamespace(
        url="u1", filename="fine.png", size=10, read=AsyncMock(return_value=b"image")
    )
    message = make_message(
        id=7,
        reference=None,
        attachments=[unreadable, readable],
        author=SimpleNamespace(bot=False, display_name="Mina"),
        guild=SimpleNamespace(id=100, filesize_limit=25_000_000),
    )
    cog._build_content = AsyncMock(return_value="translated")
    cog._deliver = AsyncMock()
    rows = [
        SimpleNamespace(id=1, guild_id=100, language="English"),
        SimpleNamespace(id=2, guild_id=100, language="Japanese"),
        SimpleNamespace(id=3, guild_id=100, language="Indonesian"),
    ]

    with (
        patch("cogs.translation_cog.async_session", FakeSession),
        patch(
            "cogs.translation_cog.translation_channel_repository.get_translation_channel_by_guild_id",
            AsyncMock(return_value=rows),
        ),
    ):
        await cog.on_message(message)

    assert cog._deliver.await_count == 2
    for call in cog._deliver.await_args_list:
        assert call.args[4] == "translated"
        assert call.args[5] == [("fine.png", b"image")]


async def test_original_delete_uses_the_mapping_lookup_even_for_a_webhook_author():
    cog, _ = make_cog([])
    cog._delete_translations = AsyncMock()
    message = SimpleNamespace(
        id=10, guild=SimpleNamespace(id=100), author=SimpleNamespace(bot=True)
    )

    with (
        patch("cogs.translation_cog.async_session", FakeSession),
        patch(
            "cogs.translation_cog.message_mapping_repository.get_mappings_by_message_id",
            AsyncMock(return_value=[SimpleNamespace(**row) for row in MAPPINGS]),
        ) as lookup,
    ):
        await cog.on_message_delete(message)

    assert lookup.await_args.args[1] == 10
    cog._delete_translations.assert_awaited_once()
    assert cog._delete_translations.await_args.args[0] == MAPPINGS
    assert cog._delete_translations.await_args.args[1] == [10]


async def test_translated_delete_uses_its_own_mapping_group():
    cog, _ = make_cog([])
    cog._delete_translations = AsyncMock()
    message = SimpleNamespace(
        id=11, guild=SimpleNamespace(id=100), author=SimpleNamespace(bot=True)
    )

    with (
        patch("cogs.translation_cog.async_session", FakeSession),
        patch(
            "cogs.translation_cog.message_mapping_repository.get_mappings_by_message_id",
            AsyncMock(return_value=[SimpleNamespace(**row) for row in MAPPINGS]),
        ) as lookup,
    ):
        await cog.on_message_delete(message)

    assert lookup.await_args.args[1] == 11
    cog._delete_translations.assert_awaited_once()
    assert cog._delete_translations.await_args.args[1] == [11]


async def test_delete_still_ignores_direct_messages():
    cog, _ = make_cog([])
    cog._delete_translations = AsyncMock()

    with patch(
        "cogs.translation_cog.message_mapping_repository.get_mappings_by_message_id",
        AsyncMock(),
    ) as lookup:
        await cog.on_message_delete(
            SimpleNamespace(id=10, guild=None, author=SimpleNamespace(bot=False))
        )

    lookup.assert_not_called()
    cog._delete_translations.assert_not_called()


async def test_reaction_add_on_translation_mirrors_to_original_and_sibling():
    source = FakeMessage(11)
    original = FakeMessage(10)
    sibling = FakeMessage(12)
    channels = {
        1: FakeChannel(1, original),
        2: FakeChannel(2, source),
        3: FakeChannel(3, sibling),
    }
    cog = make_reaction_cog(channels)

    await cog.on_reaction_add(SimpleNamespace(message=source, emoji="👍"), SimpleNamespace(id=5))
    await run_spawned(cog)

    assert original.added == ["👍"]
    assert sibling.added == ["👍"]
    assert source.added == []
    assert [
        (target["message_id"], target["is_translation"])
        for target in await cog._reaction_targets(source.id)
    ] == [(10, False), (12, True)]


async def test_reaction_clear_on_translation_mirrors_to_original_and_sibling():
    source = FakeMessage(11)
    original = FakeMessage(10)
    sibling = FakeMessage(12)
    channels = {
        1: FakeChannel(1, original),
        2: FakeChannel(2, source),
        3: FakeChannel(3, sibling),
    }
    cog = make_reaction_cog(channels)

    await cog.on_reaction_clear_emoji(SimpleNamespace(message=source, emoji="👍"))
    await run_spawned(cog)

    assert original.removed == [("👍", "bot-member")]
    assert sibling.removed == [("👍", "bot-member")]
    assert source.removed == []


async def test_bot_reaction_events_are_ignored():
    source = FakeMessage(11)
    original = FakeMessage(10)
    sibling = FakeMessage(12)
    channels = {
        1: FakeChannel(1, original),
        2: FakeChannel(2, source),
        3: FakeChannel(3, sibling),
    }
    cog = make_reaction_cog(channels)
    reaction = SimpleNamespace(message=source, emoji="👍")

    await cog.on_reaction_add(reaction, cog.bot.user)
    await cog.on_reaction_remove(reaction, cog.bot.user)

    assert cog.spawned == []
    assert original.added == [] and original.removed == []
    assert sibling.added == [] and sibling.removed == []


async def test_reaction_removal_clears_the_bot_reaction_at_the_event_message():
    source = FakeMessage(11, reaction_users=[99])
    original = FakeMessage(10)
    sibling = FakeMessage(12)
    channels = {
        1: FakeChannel(1, original),
        2: FakeChannel(2, source),
        3: FakeChannel(3, sibling),
    }
    cog = make_reaction_cog(channels)

    await cog._mirror_reaction_removal(SimpleNamespace(message=source, emoji="👍"))

    assert source.removed == [("👍", "bot-member")]
    assert original.removed == [("👍", "bot-member")]
    assert sibling.removed == [("👍", "bot-member")]


async def test_reaction_removal_keeps_the_mirror_when_a_human_still_reacted():
    source = FakeMessage(11, reaction_users=[99, 5])
    original = FakeMessage(10)
    sibling = FakeMessage(12)
    channels = {
        1: FakeChannel(1, original),
        2: FakeChannel(2, source),
        3: FakeChannel(3, sibling),
    }
    cog = make_reaction_cog(channels)

    await cog._mirror_reaction_removal(SimpleNamespace(message=source, emoji="👍"))

    assert source.removed == []
    assert original.removed == []
    assert sibling.removed == []


async def test_clear_events_from_own_mirrored_removals_do_not_sync_again():
    source = FakeMessage(11)
    original = FakeMessage(10)
    sibling = FakeMessage(12)
    channels = {
        1: FakeChannel(1, original),
        2: FakeChannel(2, source),
        3: FakeChannel(3, sibling),
    }
    cog = make_reaction_cog(channels)

    await cog._apply_reactions(original.id, "👍", remove=True)
    await run_spawned(cog)
    assert source.removed == [("👍", "bot-member")]
    assert sibling.removed == [("👍", "bot-member")]

    await cog.on_reaction_clear(
        SimpleNamespace(id=source.id), [SimpleNamespace(emoji="👍")]
    )
    await cog.on_reaction_clear_emoji(SimpleNamespace(message=source, emoji="👍"))

    assert cog.spawned == []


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


MANAGE_WEBHOOKS = 1 << 29


def make_delivery_channel(permissions):
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 2
    channel.guild = SimpleNamespace(
        id=100,
        me="bot-member",
        get_channel=lambda channel_id: channel,
    )
    channel.permissions_for.return_value = SimpleNamespace(value=permissions)
    channel.send = AsyncMock(return_value=SimpleNamespace(id=500))
    return channel


def make_delivery_message():
    return SimpleNamespace(
        id=10,
        channel=SimpleNamespace(id=1),
        guild=SimpleNamespace(id=100),
        author=SimpleNamespace(
            display_name="Mina", display_avatar=SimpleNamespace(url="avatar")
        ),
    )


async def deliver(cog, channel):
    await cog._deliver(
        make_delivery_message(),
        channel.guild,
        channel.id,
        "Japanese",
        "hey",
        [],
        [],
    )


def prepare_delivery(cog):
    cog._spawn = lambda coroutine: coroutine.close()
    return patch(
        "cogs.translation_cog.message_mapping_repository.get_mapping_by_original_and_channel",
        AsyncMock(return_value=None),
    )


async def test_deliver_uses_the_webhook_when_permitted():
    cog, _ = make_cog([])
    channel = make_delivery_channel(MANAGE_WEBHOOKS)
    webhook = SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(id=500)))
    cog._webhook_for = AsyncMock(return_value=webhook)

    with (
        patch("cogs.translation_cog.async_session", FakeSession),
        prepare_delivery(cog),
    ):
        await deliver(cog, channel)

    assert webhook.send.await_args.kwargs["content"] == "hey"
    channel.send.assert_not_awaited()


async def test_deliver_sends_directly_without_webhook_permission():
    cog, _ = make_cog([])
    channel = make_delivery_channel(0)
    cog._webhook_for = AsyncMock()

    with (
        patch("cogs.translation_cog.async_session", FakeSession),
        prepare_delivery(cog),
    ):
        await deliver(cog, channel)

    assert channel.send.await_args.kwargs["content"] == "**Mina**\nhey"
    cog._webhook_for.assert_not_awaited()


async def test_deliver_falls_back_when_the_webhook_send_fails():
    cog, _ = make_cog([])
    channel = make_delivery_channel(MANAGE_WEBHOOKS)
    webhook = SimpleNamespace(
        send=AsyncMock(
            side_effect=discord.HTTPException(
                SimpleNamespace(status=500, reason="boom"), "boom"
            )
        )
    )
    cog._webhook_for = AsyncMock(return_value=webhook)

    with (
        patch("cogs.translation_cog.async_session", FakeSession),
        prepare_delivery(cog),
    ):
        await deliver(cog, channel)

    assert channel.send.await_args.kwargs["content"] == "**Mina**\nhey"
