from pydantic import BaseModel, Field, field_validator


class Email(BaseModel):
    Subject: str
    Sender: str
    ReceivedDate: str
    Preview: str
    MessageId: str = Field(..., min_length=1)

    @field_validator("MessageId")
    @classmethod
    def validate_message_id(cls, value: str) -> str:
        """Normalize MessageId and reject whitespace-only values."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("MessageId must not be empty.")
        return cleaned


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)
