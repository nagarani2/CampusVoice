"""Pydantic models that check input data before it reaches the database."""

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class UserInput(BaseModel):
    """Details needed for any new user."""

    model_config = ConfigDict(str_strip_whitespace=True)

    full_name: str = Field(min_length=2, max_length=100)
    email: EmailStr

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, value: str) -> str:
        return value.lower()


class StudentInput(UserInput):
    """Details needed for a new student (also one row of the CSV file)."""

    roll_number: str = Field(min_length=3, max_length=20, pattern=r"^[A-Za-z0-9-]+$")
    section_name: str = Field(min_length=1, max_length=30)

    @field_validator("roll_number", "section_name")
    @classmethod
    def uppercase_codes(cls, value: str) -> str:
        return value.upper()
