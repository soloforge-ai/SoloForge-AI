"""Versioned text-content contracts shared by intake, API and generation.

Pure validation only: this module never authorizes or dispatches generation.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


class ContentSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: Literal[1]
    platform: Literal["threads"]
    channel_id: Literal["@aiaize"]
    media_type: Literal["text"]
    post_count: Literal[5]
    sequence_type: Literal["connected"]
    content_constraints: list[Annotated[str, StringConstraints(
        strip_whitespace=True, min_length=1, max_length=500,
    )]] = Field(default_factory=list, max_length=10)

    @field_validator("version", "post_count", mode="before")
    @classmethod
    def exact_integer(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("Must be an integer")
        return value


class TextPost(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    position: int = Field(ge=1, le=5)
    text: Annotated[str, StringConstraints(
        strip_whitespace=True, min_length=1, max_length=500,
    )]


class TextSequence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    posts: list[TextPost] = Field(min_length=5, max_length=5)

    @field_validator("posts")
    @classmethod
    def ordered(cls, posts: list[TextPost]) -> list[TextPost]:
        if [post.position for post in posts] != [1, 2, 3, 4, 5]:
            raise ValueError("Posts must be ordered exactly 1 through 5")
        return posts


def draft_revision(package: dict) -> int:
    revision = package.get("draft_revision")
    if type(revision) is not int or revision < 0:
        raise ValueError("Invalid draft revision")
    return revision
