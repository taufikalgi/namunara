from services.languages import is_valid_language
from services.planner import ChannelConfig, group_by_language, plan_fanout


def config(channel_id: int, language: str) -> ChannelConfig:
    return {"channel_id": channel_id, "guild_id": 100, "language": language}


def test_plan_fanout_excludes_source_channel():
    configs = [config(1, "English"), config(2, "Japanese"), config(3, "French")]

    plan = plan_fanout(configs, 1)

    assert plan == {
        "source_channel_id": 1,
        "targets": [config(2, "Japanese"), config(3, "French")],
    }


def test_plan_fanout_with_no_config_has_no_targets():
    assert plan_fanout([], 1) == {"source_channel_id": 1, "targets": []}


def test_group_by_language_groups_each_language_once():
    targets = [config(2, "Japanese"), config(3, "French"), config(4, "Japanese")]

    units = group_by_language(targets, "hello")

    assert units == [
        {"language": "Japanese", "text": "hello", "channel_ids": [2, 4]},
        {"language": "French", "text": "hello", "channel_ids": [3]},
    ]


def test_group_by_language_with_no_targets_is_empty():
    assert group_by_language([]) == []


def test_duplicate_language_channels_share_one_translation():
    targets = [config(2, "Japanese"), config(3, "Japanese"), config(4, "Japanese")]

    units = group_by_language(targets, "hi")

    assert len(units) == 1
    assert units[0]["language"] == "Japanese"
    assert units[0]["channel_ids"] == [2, 3, 4]


def test_canonical_languages_are_valid():
    assert is_valid_language("Japanese")
    assert is_valid_language("English")
    assert not is_valid_language("japanese")
    assert not is_valid_language("Klingon")
