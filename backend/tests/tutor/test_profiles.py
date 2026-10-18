import uuid

import pytest

from app.config import ConfigError
from app.llm.profiles import (
    MIXED,
    PROFILES,
    Choice,
    ModelProfile,
    Task,
    TaskModels,
    Tier,
    TierModels,
    profile_assignment,
)

TIERS = TierModels(smart="big", fast="small")


def test_every_profile_covers_every_task():
    for profile in PROFILES.values():
        assert set(profile.choices) == set(Task)
    with pytest.raises(ValueError, match="no choice"):
        ModelProfile("partial", {Task.MAP: Choice(Tier.SMART, "high")})


def test_a_profile_picks_the_model_and_effort_for_each_task():
    mixed = TaskModels(PROFILES["mixed"], TIERS)
    assert mixed(Task.LESSON) == ("big", MIXED[Task.LESSON].effort)
    assert mixed(Task.DISCUSSION) == ("small", MIXED[Task.DISCUSSION].effort)
    assert TaskModels(PROFILES["fast"], TIERS)(Task.LESSON)[0] == "small"
    assert TaskModels(PROFILES["smart"], TIERS)(Task.DISCUSSION)[0] == "big"


def test_assignment_prefers_the_learners_own_then_the_trial_then_the_default():
    assignment = profile_assignment("mixed", "fast:50")
    in_trial = uuid.UUID(int=10)  # 10 % 100 < 50
    outside = uuid.UUID(int=75)
    assert assignment.profile_for(in_trial, None).name == "fast"
    assert assignment.profile_for(outside, None).name == "mixed"
    assert assignment.profile_for(outside, "smart").name == "smart"
    assert assignment.profile_for(None, None).name == "mixed"  # a visitor
    assert assignment.profile_for(outside, "retired-profile").name == "mixed"


@pytest.mark.parametrize("trial", ["fast", "fast:x", "fast:101", "nope:5"])
def test_bad_trial_settings_are_reported(trial):
    with pytest.raises(ConfigError):
        profile_assignment("mixed", trial)


def test_unknown_default_profile_is_reported():
    with pytest.raises(ConfigError, match="Unknown model profile"):
        profile_assignment("cheap")
