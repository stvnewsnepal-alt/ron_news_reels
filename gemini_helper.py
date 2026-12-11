
import os
import time
import json
import re
import requests

API_KEY = os.getenv("GEMINI_API_KEY", "").strip()

BASE = "https://generativelanguage.googleapis.com/v1beta/models"

# Current model fallback order
MODELS = list(dict.fromkeys([
    os.getenv("GEMINI_MODEL", "").strip(),
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.1-flash-lite",
]))

MODELS = [m for m in MODELS if m]

TIMEOUT = 150
MAX_RETRIES = 2


def extract_json(raw):
    """Extract valid JSON even if Gemini adds markdown."""

    raw = raw.strip()

    raw = re.sub(
        r"^```(?:json)?\s*",
        "",
        raw,
        flags=re.IGNORECASE
    )

    raw = re.sub(r"\s*```$", "", raw)

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass

    # Find JSON object inside additional text
    start = raw.find("{")
    end = raw.rfind("}")

    if start != -1 and end > start:
        return json.loads(raw[start:end + 1])

    # Find JSON array if expected response is an array
    start = raw.find("[")
    end = raw.rfind("]")

    if start != -1 and end > start:
        return json.loads(raw[start:end + 1])

    raise ValueError("Gemini ले valid JSON दिएन।")


def gemini_json(prompt):

    if not API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY GitHub Secrets मा राखिएको छैन।"
        )

    errors = []

    headers = {
        "x-goog-api-key": API_KEY,
        "Content-Type": "application/json"
    }

    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": prompt}
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.4,
            "responseMimeType": "application/json"
        }
    }

    for model in MODELS:

        print(f"\nTrying Gemini model: {model}")

        for attempt in range(MAX_RETRIES):

            try:
                response = requests.post(
                    f"{BASE}/{model}:generateContent",
                    headers=headers,
                    json=payload,
                    timeout=TIMEOUT
                )

                # Model unavailable
                if response.status_code == 404:
                    print(f"{model}: Model unavailable. Skipping.")
                    errors.append(f"{model}: 404")
                    break

                # Authentication or permission problem
                if response.status_code in (401, 403):
                    raise RuntimeError(
                        f"Gemini API access error "
                        f"{response.status_code}: "
                        f"{response.text[:700]}"
                    )

                # Rate limit / server busy
                if response.status_code in (408, 429, 500, 502, 503, 504):

                    print(
                        f"{model}: Temporary error "
                        f"{response.status_code}"
                    )

                    errors.append(
                        f"{model}: HTTP {response.status_code}"
                    )

                    retry_after = response.headers.get(
                        "Retry-After", ""
                    )

                    try:
                        wait = min(float(retry_after), 60)
                    except (ValueError, TypeError):
                        wait = 5 * (attempt + 1)

                    if attempt < MAX_RETRIES - 1:
                        print(f"Waiting {wait} seconds...")
                        time.sleep(wait)

                    continue

                # Other API errors
                if response.status_code != 200:
                    message = response.text[:700]

                    print(
                        f"{model}: HTTP "
                        f"{response.status_code}: {message}"
                    )

                    errors.append(
                        f"{model}: HTTP {response.status_code}"
                    )
                    break

                # Parse API response
                result = response.json()

                candidates = result.get("candidates", [])

                if not candidates:
                    feedback = result.get(
                        "promptFeedback", {}
                    )

                    reason = feedback.get(
                        "blockReason", "No candidates returned"
                    )

                    print(f"{model}: {reason}")

                    errors.append(f"{model}: {reason}")
                    break

                candidate = candidates[0]

                finish_reason = candidate.get(
                    "finishReason", ""
                )

                if finish_reason in (
                    "SAFETY",
                    "RECITATION",
                    "BLOCKLIST",
                    "PROHIBITED_CONTENT"
                ):
                    print(
                        f"{model}: Response blocked: "
                        f"{finish_reason}"
                    )

                    errors.append(
                        f"{model}: {finish_reason}"
                    )
                    break

                parts = candidate.get(
                    "content", {}
                ).get("parts", [])

                raw = "".join(
                    part.get("text", "")
                    for part in parts
                ).strip()

                if not raw:
                    print(f"{model}: Empty response")
                    errors.append(f"{model}: Empty response")
                    break

                try:
                    data = extract_json(raw)

                    print(
                        f"\nSUCCESS: JSON generated using {model}"
                    )

                    return data

                except (json.JSONDecodeError, ValueError) as e:

                    print(
                        f"{model}: Invalid JSON: {e}"
                    )

                    errors.append(
                        f"{model}: Invalid JSON"
                    )

                    break

            except requests.exceptions.Timeout:
                print(f"{model}: Request timeout")
                errors.append(f"{model}: Timeout")

            except requests.exceptions.ConnectionError as e:
                print(f"{model}: Connection error: {e}")
                errors.append(f"{model}: Connection error")

            except requests.exceptions.RequestException as e:
                print(f"{model}: Request error: {e}")
                errors.append(f"{model}: Request error")

    raise RuntimeError(
        "सबै Gemini Free-tier models असफल भए।\n"
        "Details:\n" + "\n".join(errors)
    )
