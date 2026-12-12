from collections.abc import Sequence
from typing import TypedDict

QUOTE_LIMIT = 500
MANAGE_WEBHOOKS = 1 << 29


class ParentMessage(TypedDict):
    id: int
    channel_id: int
    guild_id: int
    author_name: str
    content: str


class ReplyPlan(TypedDict):
    quote_prefix: str
    parent_text: str
    has_parent: bool


class ReplyTranslation(TypedDict):
    quote: str
    reply: str


class MappingRef(TypedDict):
    id: int
    original_message_id: int
    original_channel_id: int
    translated_message_id: int
    translation_channel_id: int


class ReactionTarget(TypedDict):
    message_id: int
    channel_id: int
    is_translation: bool


class DeletePlan(TypedDict):
    translated_message_ids: list[int]
    mapping_ids: list[int]


class AttachmentRef(TypedDict):
    url: str
    filename: str
    size: int


class AttachmentCopyPlan(TypedDict):
    files: list[AttachmentRef]
    skipped: list[AttachmentRef]


class StickerRef(TypedDict):
    name: str
    image_url: str


def should_process_message(
    *,
    is_dm: bool,
    is_bot: bool,
    is_webhook: bool,
    is_system: bool,
    is_thread: bool,
    has_text: bool,
    has_attachments: bool,
    has_stickers: bool,
) -> bool:
    if is_dm or is_bot or is_webhook or is_system or is_thread:
        return False
    return has_text or has_attachments or has_stickers


def plan_reply(parent: ParentMessage | None) -> ReplyPlan:
    if parent is None:
        return {
            "quote_prefix": "> *Original message is no longer available.*\n\n",
            "parent_text": "",
            "has_parent": False,
        }
    parent_text = parent["content"][:QUOTE_LIMIT]
    link = (
        f"https://discord.com/channels/{parent['guild_id']}/"
        f"{parent['channel_id']}/{parent['id']}"
    )
    return {
        "quote_prefix": f"> **{parent['author_name']}** [original]({link})\n> {parent_text}\n\n",
        "parent_text": parent_text,
        "has_parent": True,
    }


def build_reply_content(parent: ParentMessage | None, translation: ReplyTranslation) -> str:
    if parent is None:
        return plan_reply(None)["quote_prefix"] + translation["reply"]
    quote = translation["quote"][:QUOTE_LIMIT]
    link = (
        f"https://discord.com/channels/{parent['guild_id']}/"
        f"{parent['channel_id']}/{parent['id']}"
    )
    return f"> **{parent['author_name']}** [original]({link})\n> {quote}\n\n{translation['reply']}"


def parse_reply_translation(payload: object) -> ReplyTranslation | None:
    if not isinstance(payload, dict):
        return None
    quote = payload.get("quote")
    reply = payload.get("reply")
    if not isinstance(quote, str) or not isinstance(reply, str):
        return None
    return {"quote": quote, "reply": reply}


def resolve_reaction_targets(
    mappings: Sequence[MappingRef], message_id: int
) -> list[ReactionTarget]:
    matched = [
        mapping
        for mapping in mappings
        if message_id
        in (mapping["original_message_id"], mapping["translated_message_id"])
    ]
    original_ids = {mapping["original_message_id"] for mapping in matched}
    group = [
        mapping for mapping in mappings if mapping["original_message_id"] in original_ids
    ]
    targets: dict[int, ReactionTarget] = {}
    for mapping in group:
        original_id = mapping["original_message_id"]
        translation_id = mapping["translated_message_id"]
        targets.setdefault(
            original_id,
            {
                "message_id": original_id,
                "channel_id": mapping["original_channel_id"],
                "is_translation": False,
            },
        )
        targets.setdefault(
            translation_id,
            {
                "message_id": translation_id,
                "channel_id": mapping["translation_channel_id"],
                "is_translation": True,
            },
        )
    targets.pop(message_id, None)
    return list(targets.values())


def should_remove_reaction(reacted_user_ids: Sequence[int], bot_user_id: int) -> bool:
    return not any(user_id != bot_user_id for user_id in reacted_user_ids)


def plan_delete(
    mappings: Sequence[MappingRef], deleted_message_ids: Sequence[int]
) -> DeletePlan:
    by_original: dict[int, list[MappingRef]] = {}
    for mapping in mappings:
        by_original.setdefault(mapping["original_message_id"], []).append(mapping)

    mapping_ids: set[int] = set()
    translated_ids: set[int] = set()
    for message_id in deleted_message_ids:
        for mapping in by_original.get(message_id, []):
            mapping_ids.add(mapping["id"])
            translated_ids.add(mapping["translated_message_id"])
        for mapping in mappings:
            if mapping["translated_message_id"] == message_id:
                mapping_ids.add(mapping["id"])
                break

    return {
        "translated_message_ids": sorted(translated_ids),
        "mapping_ids": sorted(mapping_ids),
    }


def plan_attachments(
    attachments: Sequence[AttachmentRef], size_limit: int
) -> AttachmentCopyPlan:
    files = [attachment for attachment in attachments if attachment["size"] <= size_limit]
    skipped = [attachment for attachment in attachments if attachment["size"] > size_limit]
    return {"files": files, "skipped": skipped}


def plan_sticker_embeds(stickers: Sequence[StickerRef], author_name: str) -> list[dict]:
    return [
        {
            "title": f"Sticker from {author_name}",
            "image": {"url": sticker["image_url"]},
        }
        for sticker in stickers
    ]


def can_use_webhook(permissions: int) -> bool:
    return bool(permissions & MANAGE_WEBHOOKS)
