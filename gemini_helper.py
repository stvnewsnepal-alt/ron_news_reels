
import os
import re
import json
import time
import requests

API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
BASE = "https://generativelanguage.googleapis.com/v1beta"

PREFERRED_MODELS = [
    os.getenv("GEMINI_MODEL", "").strip(),
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
]


def extract_json(raw):
    """Extract JSON even if Gemini wraps it in Markdown."""
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s*```$", "", raw)

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw, re.S)
        if match:
            return json.loads(match.group(0))
        raise


def get_available_models():
    """Find models supported by this API key."""
    headers = {"x-goog-api-key": API_KEY}

    try:
        response = requests.get(
            f"{BASE}/models",
            headers=headers,
            timeout=30
        )

        if response.status_code != 200:
            print("MODEL LIST ERROR:", response.status_code)
            print(response.text[:1000])
            return []

        result = response.json()
        available = []

        for item in result.get("models", []):
            methods = item.get("supportedGenerationMethods", [])
            name = item.get("name", "")

            if (
                name.startswith("models/gemini-")
                and "generateContent" in methods
            ):
                available.append(name)

        return available

    except requests.RequestException as error:
        print("MODEL DISCOVERY ERROR:", error)
        return []


def get_model_order():
    discovered = get_available_models()

    # Prefer the user's selected model and stable Flash models.
    ordered = []

    for name in PREFERRED_MODELS:
        if name:
            full_name = name if name.startswith("models/") else f"models/{name}"
            if full_name not in ordered:
                ordered.append(full_name)

    # Add other models actually available to this API key.
    for name in discovered:
        if name not in ordered:
            ordered.append(name)

    # If model discovery failed, still try known model IDs.
    if not ordered:
        ordered = [
            f"models/{name}"
            for name in PREFERRED_MODELS
            if name
        ]

    # Prefer discovered models first when a preferred model
    # is not actually available.
    if discovered:
        available_set = set(discovered)
        preferred_available = [
            name for name in ordered if name in available_set
        ]
        other_available = [
            name for name in discovered if name not in preferred_available
        ]
        ordered = preferred_available + other_available

    return ordered


def gemini_json(prompt):
    if not API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY GitHub Secrets मा राखिएको छैन।"
        )

    models = get_model_order()

    if not models:
        raise RuntimeError(
            "Gemini API बाट कुनै generateContent Model भेटिएन। "
            "API Key र API access जाँच्नुहोस्।"
        )

    headers = {
        "x-goog-api-key": API_KEY,
        "Content-Type": "application/json"
    }

    errors = []

    for model in models:
        print(f"Trying Gemini model: {model}")

        url = f"{BASE}/{model}:generateContent"

        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt}
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0.7,
                "responseMimeType": "application/json"
            }
        }

        for attempt in range(2):
            try:
                response = requests.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=150
                )

                if response.status_code == 200:
                    result = response.json()

                    candidates = result.get("candidates", [])
                    if not candidates:
                        reason = result.get(
                            "promptFeedback", {}
                        ).get("blockReason", "No candidates")

                        errors.append(f"{model}: {reason}")
                        print("NO CANDIDATE:", reason)
                        break

                    parts = (
                        candidates[0]
                        .get("content", {})
                        .get("parts", [])
                    )

                    raw = "".join(
                        part.get("text", "")
                        for part in parts
                    ).strip()

                    if not raw:
                        errors.append(f"{model}: Empty response")
                        print("EMPTY GEMINI RESPONSE")
                        break

                    try:
                        data = extract_json(raw)

                        if not isinstance(data, dict):
                            raise ValueError(
                                "Gemini response is not a JSON object"
                            )

                        print(f"SUCCESS: JSON generated using {model}")
                        return data

                    except (json.JSONDecodeError, ValueError) as error:
                        errors.append(f"{model}: JSON error: {error}")
                        print("INVALID JSON:", raw[:500])
                        break

                message = response.text[:1000]
                print(
                    f"Gemini API error {response.status_code}: "
                    f"{message}"
                )

                errors.append(
                    f"{model}: HTTP {response.status_code}: {message}"
                )

                if response.status_code in (429, 500, 503):
                    time.sleep(5 * (attempt + 1))
                    continue

                # Invalid key or permission errors are not fixed
                # by trying another model.
                if response.status_code in (401, 403):
                    raise RuntimeError(
                        "Gemini API Key वा API permission समस्या: "
                        + message
                    )

                break

            except requests.Timeout:
                errors.append(f"{model}: Request timeout")
                print("Gemini request timed out")
                time.sleep(5)

            except requests.RequestException as error:
                errors.append(f"{model}: Network error: {error}")
                print("Gemini network error:", error)
                time.sleep(5)

    print("\n========== GEMINI ERROR DETAILS ==========")
    for error in errors:
        print(error)
    print("==========================================")

    raise RuntimeError(
        "Gemini बाट JSON बनाउन सकिएन। माथिका GEMINI ERROR DETAILS "
        "हेर्नुहोस्। Quota, API Key र Model उपलब्धता जाँच्नुहोस्।"
    )
