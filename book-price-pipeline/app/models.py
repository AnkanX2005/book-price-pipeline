"""The schema: cleaning and validation rules for one book."""
import hashlib
import re
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

RATING_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


class Book(BaseModel):
    url: str = Field(pattern=r"^https?://")
    title: str = Field(min_length=1)
    price_pence: int = Field(ge=0, validation_alias="price")
    rating: int = Field(ge=1, le=5)
    in_stock: bool = Field(validation_alias="availability")

    @field_validator("title", mode="before")
    @classmethod
    def clean_title(cls, value):
        return " ".join(value.split()) if isinstance(value, str) else value

    @field_validator("price_pence", mode="before")
    @classmethod
    def clean_price(cls, value):
        """'£51.77' -> 5177. Money is stored as whole pence, never as float."""
        match = re.search(r"\d+(\.\d{1,2})?", str(value).replace(",", "")) if value else None
        if not match:
            raise ValueError(f"no price in {value!r}")
        return int(Decimal(match.group(0)) * 100)

    @field_validator("rating", mode="before")
    @classmethod
    def clean_rating(cls, value):
        """'star-rating Three' -> 3."""
        for word in str(value).lower().split():
            if word in RATING_WORDS:
                return RATING_WORDS[word]
        raise ValueError(f"no rating in {value!r}")

    @field_validator("in_stock", mode="before")
    @classmethod
    def clean_stock(cls, value):
        text = str(value).lower()
        if "in stock" in text:
            return True
        if "out of stock" in text:
            return False
        raise ValueError(f"unknown availability {value!r}")

    def content_hash(self) -> str:
        """A fingerprint of the fields that can change. Same hash = nothing changed."""
        payload = f"{self.title}|{self.price_pence}|{self.rating}|{self.in_stock}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
