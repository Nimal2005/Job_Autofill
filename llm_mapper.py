import json
import os
from typing import Optional
from pydantic import BaseModel, Field, ValidationError

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None


class FieldMappingResponse(BaseModel):
    value: Optional[str] = Field(
        default=None,
        description="Clean string value to fill into the form field, or null if uncertain."
    )
    confidence: float = Field(ge=0.0, le=1.0)
    needs_human_review: bool = Field(default=False)


class SchemaConstrainedMapper:
    """
    Maps unstructured form labels or screening questions to canonical profile data
    using strict Pydantic JSON validation so malformed output never enters the DOM.
    """

    def __init__(self, profile: dict):
        self.profile = profile
        self.api_key = os.getenv("OPENAI_API_KEY")
        self.client = OpenAI(api_key=self.api_key) if (self.api_key and OpenAI) else None

    def resolve_field(self, label: str, field_type: str, options: list[str] | None = None) -> FieldMappingResponse:
        if not self.client:
            return FieldMappingResponse(value=None, confidence=0.0, needs_human_review=True)

        system_prompt = (
            "You are a deterministic form-field mapper. Given a candidate profile JSON and a web form field, "
            "return ONLY valid JSON matching: {\"value\": string|null, \"confidence\": float, \"needs_human_review\": bool}. "
            "Never invent credentials, dates, or experience. If options are provided, value MUST match one option verbatim."
        )
        user_payload = {
            "field_label": label,
            "field_type": field_type,
            "available_options": options or [],
            "candidate_profile": self.profile,
        }

        try:
            completion = self.client.chat.completions.create(
                model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
                temperature=0.0,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": json.dumps(user_payload)},
                ],
            )
            raw = completion.choices[0].message.content or "{}"
            parsed = FieldMappingResponse.model_validate_json(raw)
            if options and parsed.value and parsed.value not in options:
                return FieldMappingResponse(value=None, confidence=0.0, needs_human_review=True)
            return parsed
        except (ValidationError, Exception):
            return FieldMappingResponse(value=None, confidence=0.0, needs_human_review=True)
