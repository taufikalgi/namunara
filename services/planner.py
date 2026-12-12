from collections.abc import Sequence
from typing import TypedDict


class ChannelConfig(TypedDict):
    channel_id: int
    guild_id: int
    language: str


class FanoutPlan(TypedDict):
    source_channel_id: int
    targets: list[ChannelConfig]


class TranslationUnit(TypedDict):
    language: str
    text: str
    channel_ids: list[int]


def plan_fanout(configs: Sequence[ChannelConfig], source_channel_id: int) -> FanoutPlan:
    return {
        "source_channel_id": source_channel_id,
        "targets": [config for config in configs if config["channel_id"] != source_channel_id],
    }


def group_by_language(targets: Sequence[ChannelConfig], text: str = "") -> list[TranslationUnit]:
    channel_ids: dict[str, list[int]] = {}
    for target in targets:
        channel_ids.setdefault(target["language"], []).append(target["channel_id"])
    return [
        {"language": language, "text": text, "channel_ids": ids}
        for language, ids in channel_ids.items()
    ]
