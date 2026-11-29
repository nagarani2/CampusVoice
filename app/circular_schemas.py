"""Pydantic models for circular details."""

from pydantic import BaseModel, ConfigDict, Field

# Longest text allowed in each field. The screen uses the same limits.
LIMITS = {
    "title": 200,
    "target_audience": 500,
    "important_dates": 2000,
    "student_actions": 3000,
    "summary_en": 3000,
    "summary_te": 3000,
}


class ImportantDate(BaseModel):
    date: str = Field(
        description="YYYY-MM-DD if a full date is given, else the original wording"
    )
    description: str = Field(description="What happens on or by this date")


class CircularDetails(BaseModel):
    """The structure we ask Gemini to return."""

    title: str
    target_audience: str = Field(description="Who the circular is meant for")
    important_dates: list[ImportantDate] = Field(
        description="Important dates and deadlines; empty if none"
    )
    student_actions: list[str] = Field(
        description="Things students must do; empty if none"
    )
    summary_en: str = Field(description="Short summary in simple English")
    summary_te: str = Field(description="The same summary in Telugu script")


class CircularInput(BaseModel):
    """Details approved by a faculty member, checked before saving."""

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=3, max_length=LIMITS["title"])
    target_audience: str = Field(min_length=2, max_length=LIMITS["target_audience"])
    # Not every circular has dates or actions, so these may be empty.
    important_dates: str = Field(default="", max_length=LIMITS["important_dates"])
    student_actions: str = Field(default="", max_length=LIMITS["student_actions"])
    summary_en: str = Field(min_length=10, max_length=LIMITS["summary_en"])
    # Optional, so manual entry works without a Telugu keyboard.
    summary_te: str = Field(default="", max_length=LIMITS["summary_te"])
