from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StrictBool, StringConstraints, model_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Password = Annotated[str, StringConstraints(min_length=12, max_length=128)]
InputPassword = Annotated[str, StringConstraints(min_length=1, max_length=128)]


def check_password(password: str, confirmation: str):
    if password != confirmation:
        raise ValueError("Passwords must match")
    if not (any(char.isupper() for char in password) and any(char.islower() for char in password)
            and any(char.isdigit() for char in password)):
        raise ValueError("Use a mix of uppercase and lowercase letters and at least one digit")


class Login(BaseModel):
    email: EmailStr
    password: InputPassword


class Register(BaseModel):
    full_name: Name
    email: EmailStr
    password: Password
    confirm_password: Password
    invitation: str | None = Field(default=None, max_length=128, repr=False)
    consent: StrictBool = False
    adult: StrictBool = False
    india: StrictBool = False
    non_sensitive: StrictBool = False

    @model_validator(mode="after")
    def strong_password(self):
        check_password(self.password, self.confirm_password)
        return self


class PasswordChange(BaseModel):
    current_password: InputPassword
    password: Password
    confirm_password: Password
    @model_validator(mode="after")
    def strong_password(self):
        check_password(self.password, self.confirm_password)
        return self


class ProfileUpdate(BaseModel):
    full_name: Name


class Profile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str
    created_at: datetime
    updated_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: Profile
