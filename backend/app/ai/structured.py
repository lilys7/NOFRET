"""schema-constrained generation with local pydantic validation and bounded retries."""

import json
import logging
from typing import Any

from pydantic import BaseModel, ValidationError

from app.ai.errors import ProviderOutputError
from app.ai.interfaces import JsonLLM

logger = logging.getLogger(__name__)


def generate_structured[T: BaseModel](
    llm: JsonLLM,
    *,
    system: str,
    prompt: str,
    schema: type[T],
    max_retries: int = 2,
    json_schema: dict[str, Any] | None = None,
) -> T:
    """ask the llm for json matching `schema`; re-prompt with the validation error on failure.

    provider unavailability errors propagate immediately and are not retried here.
    """
    wire_schema = json_schema or schema.model_json_schema()
    attempt_prompt = prompt
    last_error = ""
    for attempt in range(max_retries + 1):
        raw = llm.complete_json(system=system, prompt=attempt_prompt, json_schema=wire_schema)
        try:
            return schema.model_validate(json.loads(raw))
        except (json.JSONDecodeError, ValidationError) as exc:
            last_error = str(exc)[:2000]
            logger.warning("structured output invalid (attempt %d): %s", attempt + 1, last_error)
            attempt_prompt = (
                f"{prompt}\n\nyour previous answer was invalid:\n{last_error}\n"
                "return only json that matches the schema exactly."
            )
    raise ProviderOutputError(
        llm.name, f"output failed schema validation after {max_retries + 1} attempts: {last_error}"
    )
