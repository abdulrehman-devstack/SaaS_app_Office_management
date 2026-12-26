import json
import httpx
from pydantic import BaseModel, ValidationError
from app.core.config import settings

# for validation ai 
class AIServiceError(Exception):
    pass

# giving json data view
def _extract_json_block(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```json"):
        text = text[len("```json") :].strip()
    elif text.startswith("```"):
        text = text[len("```") :].strip()
    if text.endswith("```"):
        text = text[:-3].strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]
    return text

# calling groq 

def _call_groq(system_prompt: str, user_prompt: str) -> str:
    api_key = getattr(settings, "GROQ_API_KEY", None)
    if not api_key:
        raise AIServiceError("GROQ_API_KEY is missing in .env / backend config.")

    model = getattr(settings, "GROQ_MODEL", "llama-3.3-70b-versatile")
    url = getattr(
    settings,
    "GROQ_BASE_URL",
    "https://api.groq.com/openai/v1/chat/completions",
    )
    timeout = float(getattr(settings, "GROQ_TIMEOUT_SECONDS", 30.0))

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, headers=headers, json=payload)
    except httpx.RequestError as exc:
        raise AIServiceError(f"Groq API connection error: {exc}") from exc

    if resp.status_code != 200:
        raise AIServiceError(f"Groq API error ({resp.status_code}): {resp.text[:300]}")

    data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        raise AIServiceError("Groq returned no choices.")

    content = (choices[0].get("message") or {}).get("content") or ""
    if not content.strip():
        raise AIServiceError("Groq returned an empty response.")
    return content.strip()

# ai response giving 

def generate_structured_ai_response(
    system_prompt: str,
    user_prompt: str,
    scoped_context: dict,
    output_schema: type[BaseModel],
) -> BaseModel:
    schema_json = json.dumps(output_schema.model_json_schema(), indent=2)
    full_system = (
        f"{system_prompt}\n\n"
        "Return ONLY a single valid JSON object matching this JSON Schema:\n"
        f"{schema_json}"
    )
    full_user = (
        f"Authorized Workspace Context:\n{json.dumps(scoped_context, default=str)}\n\n"
        f"User Request:\n{user_prompt}"
    )

    raw_text = _call_groq(full_system, full_user)
    cleaned = _extract_json_block(raw_text)

    try:
        parsed = json.loads(cleaned)
        return output_schema.model_validate(parsed)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise AIServiceError(f"Groq response failed schema validation: {exc}") from exc
    
# active model taker 

def _fetch_first_groq_model(api_key: str, base_url: str, timeout: float) -> str | None:
    models_url = base_url.rsplit("/chat/completions", 1)[0] + "/models"
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(models_url, headers={"Authorization": f"Bearer {api_key}"})
        if resp.status_code != 200:
            return None
        data = (resp.json() or {}).get("data") or []
        for m in data:
            mid = m.get("id") or ""
            if mid and "whisper" not in mid and "guard" not in mid:
                return mid
    except httpx.RequestError:
        return None
    return None