"""Pydantic request/response schemas for the Amble avatar endpoints.

All models are frozen (``ConfigDict(frozen=True)``) so callers can't mutate them after
construction (rule 59). Field-length limits come from constants.py so the DB,
the API docs, and the tests agree on one set of numbers (rule 16).
"""

from typing import Annotated, Any, Literal

from pydantic import Field, SerializerFunctionWrapHandler, model_serializer

from app.common.schema import FrozenModel

from .constants import MAX_ATTRIBUTE_LENGTH, MIN_ATTRIBUTE_LENGTH

Gender = Literal["boy", "girl"]
# An option id such as "afro" or "sunglasses". The frontend owns the list of
# ids (it draws them); the API checks only the shape, as for the fields above.
OptionId = Annotated[str, Field(min_length=MIN_ATTRIBUTE_LENGTH, max_length=MAX_ATTRIBUTE_LENGTH)]


class AvatarHalfSchema(FrozenModel):
    gender: Gender
    skin_tone: str = Field(min_length=MIN_ATTRIBUTE_LENGTH, max_length=MAX_ATTRIBUTE_LENGTH)
    hairstyle: str = Field(min_length=MIN_ATTRIBUTE_LENGTH, max_length=MAX_ATTRIBUTE_LENGTH)
    clothing: str = Field(min_length=MIN_ATTRIBUTE_LENGTH, max_length=MAX_ATTRIBUTE_LENGTH)
    # Optional, added 2026-12-22. Avatars saved before then have none of them
    # and look as they always did; an unset option is left out of the JSON
    # rather than sent as null.
    hair_color: OptionId | None = None
    clothing_color: OptionId | None = None
    eye_color: OptionId | None = None
    accessory: OptionId | None = None
    facial_hair: OptionId | None = None

    @model_serializer(mode="wrap")
    def _leave_out_unset_options(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        return {key: value for key, value in handler(self).items() if value is not None}


class AvatarSchema(FrozenModel):
    left: AvatarHalfSchema
    right: AvatarHalfSchema


class AvatarResponse(FrozenModel):
    avatar: AvatarSchema | None = None
    exists: bool


class AvatarUpdateRequest(FrozenModel):
    avatar: AvatarSchema
