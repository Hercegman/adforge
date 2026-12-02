"""Data shapes shared by all stages."""

from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, Field


class Camera(StrEnum):
    """Camera move applied to a still image (Ken Burns effect) in assembly."""

    zoom_in = "zoom_in"
    zoom_out = "zoom_out"
    pan_left = "pan_left"
    pan_right = "pan_right"
    static = "static"


class Brief(BaseModel):
    """Input: what the ad is about. Loaded from a YAML file in `briefs/`."""

    product_name: str
    facts: list[str] = Field(min_length=1)
    platform: str = "reels"
    tone: str = "friendly, confident"
    language: str = "en"
    # Optional photo of the product. Sent with every image call so the product
    # looks the same in each scene. Path is relative to the brief file.
    reference_image: Path | None = None
    seed: int | None = None


class Scene(BaseModel):
    visual_prompt: str = Field(description="What the image shows. No text in the image.")
    voiceover: str = Field(description="One spoken sentence for this scene.")
    seconds: float = Field(description="Target scene length in seconds, 2 to 6.")
    camera: Camera


class Script(BaseModel):
    """Output of the script stage. The LLM must return exactly this JSON shape."""

    title: str
    scenes: list[Scene]


class Verdict(BaseModel):
    """Output of the VLM judge for one image. VLM = vision language model: an LLM
    that takes an image as input and answers questions about it."""

    score: float = Field(description="Overall quality from 0.0 (unusable) to 1.0 (perfect).")
    defects: list[str] = Field(
        description="Concrete visible problems, one short phrase each. Empty if none."
    )
