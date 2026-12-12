from services.interactions import (
    build_reply_content,
    can_use_webhook,
    parse_reply_translation,
    plan_attachments,
    plan_delete,
    plan_reply,
    plan_sticker_embeds,
    resolve_reaction_targets,
    should_process_message,
    should_remove_reaction,
)

PARENT = {
    "id": 10,
    "channel_id": 1,
    "guild_id": 100,
    "author_name": "Mina",
    "content": "parent text",
}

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


def test_message_filter_ignores_dms_bots_webhooks_system_and_threads():
    base = dict(
        is_dm=False,
        is_bot=False,
        is_webhook=False,
        is_system=False,
        is_thread=False,
        has_text=True,
        has_attachments=False,
        has_stickers=False,
    )
    assert should_process_message(**base)
    for key in ("is_dm", "is_bot", "is_webhook", "is_system", "is_thread"):
        assert not should_process_message(**{**base, key: True})


def test_message_filter_keeps_attachment_only_and_sticker_only_messages():
    base = dict(
        is_dm=False,
        is_bot=False,
        is_webhook=False,
        is_system=False,
        is_thread=False,
        has_text=False,
        has_attachments=False,
        has_stickers=False,
    )
    assert not should_process_message(**base)
    assert should_process_message(**{**base, "has_attachments": True})
    assert should_process_message(**{**base, "has_stickers": True})


def test_reply_quote_plan_uses_author_link_and_500_character_limit():
    parent = {**PARENT, "content": "x" * 700}

    plan = plan_reply(parent)

    assert plan["has_parent"]
    assert len(plan["parent_text"]) == 500
    assert "**Mina**" in plan["quote_prefix"]
    assert "https://discord.com/channels/100/1/10" in plan["quote_prefix"]
    assert "x" * 500 in plan["quote_prefix"]
    assert "x" * 501 not in plan["quote_prefix"]


def test_reply_quote_plan_does_not_include_a_parent_of_the_parent():
    plan = plan_reply(PARENT)

    assert "grandparent" not in plan["quote_prefix"]
    assert plan["parent_text"] == "parent text"


def test_missing_parent_gets_a_short_note():
    plan = plan_reply(None)

    assert not plan["has_parent"]
    assert plan["parent_text"] == ""
    assert "no longer available" in plan["quote_prefix"]


def test_reply_content_uses_translated_quote_with_author_and_link():
    translation = {"quote": "translated parent", "reply": "translated reply"}

    content = build_reply_content(PARENT, translation)

    assert content == (
        "> **Mina** [original](https://discord.com/channels/100/1/10)\n"
        "> translated parent\n\ntranslated reply"
    )


def test_reply_content_truncates_the_translated_quote():
    content = build_reply_content(PARENT, {"quote": "q" * 700, "reply": "r"})

    assert "\n> " + "q" * 500 + "\n\nr" in content
    assert "q" * 501 not in content


def test_missing_parent_reply_content_uses_the_short_note():
    content = build_reply_content(None, {"quote": "", "reply": "translated"})

    assert content.endswith("translated")
    assert "no longer available" in content


def test_structured_reply_translation_is_parsed():
    payload = {"quote": " quoted ", "reply": " translated "}

    assert parse_reply_translation(payload) == {"quote": " quoted ", "reply": " translated "}


def test_unstructured_reply_translation_signals_fallback():
    assert parse_reply_translation("plain text") is None
    assert parse_reply_translation({"quote": "only quote"}) is None
    assert parse_reply_translation({"quote": 1, "reply": "text"}) is None


def test_reaction_targets_from_original_are_all_translations():
    targets = resolve_reaction_targets(MAPPINGS, 10)

    assert [(t["message_id"], t["channel_id"]) for t in targets] == [(11, 2), (12, 3)]
    assert all(t["is_translation"] for t in targets)


def test_reaction_targets_from_translation_include_original_and_siblings():
    targets = resolve_reaction_targets(MAPPINGS, 11)

    assert [(t["message_id"], t["is_translation"]) for t in targets] == [
        (10, False),
        (12, True),
    ]


def test_reaction_targets_for_unknown_message_are_empty():
    assert resolve_reaction_targets(MAPPINGS, 999) == []


def test_reaction_is_removed_only_without_human_reactions():
    assert should_remove_reaction([], 99)
    assert should_remove_reaction([99], 99)
    assert not should_remove_reaction([5], 99)
    assert not should_remove_reaction([5, 99], 99)


def test_original_delete_removes_every_translation_and_mapping():
    plan = plan_delete(MAPPINGS, [10])

    assert plan["translated_message_ids"] == [11, 12]
    assert plan["mapping_ids"] == [1, 2]


def test_translated_delete_only_removes_its_own_mapping():
    plan = plan_delete(MAPPINGS, [11])

    assert plan["translated_message_ids"] == []
    assert plan["mapping_ids"] == [1]


def test_bulk_delete_deduplicates_mappings():
    plan = plan_delete(MAPPINGS, [10, 11, 12])

    assert plan["translated_message_ids"] == [11, 12]
    assert plan["mapping_ids"] == [1, 2]


def test_attachments_over_the_size_limit_are_skipped():
    files = [
        {"url": "u1", "filename": "small.png", "size": 100},
        {"url": "u2", "filename": "huge.zip", "size": 100_000_000},
    ]

    plan = plan_attachments(files, 25_000_000)

    assert plan["files"] == [files[0]]
    assert plan["skipped"] == [files[1]]


def test_sticker_uses_an_image_embed_with_the_author_name():
    embeds = plan_sticker_embeds([{"name": "wave", "image_url": "https://cdn/sticker.png"}], "Mina")

    assert embeds[0]["title"] == "Sticker from Mina"
    assert embeds[0]["image"]["url"] == "https://cdn/sticker.png"


def test_webhook_requires_manage_webhooks_permission():
    assert can_use_webhook(1 << 29)
    assert not can_use_webhook(0)
