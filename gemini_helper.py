import os, time, json, requests

API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

# Pahilo model GEMINI_MODEL variable bata, tespachi backup models
MODELS = [m for m in [
    os.environ.get("GEMINI_MODEL", "").strip(),
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
] if m]
# duplicate hataune
MODELS = list(dict.fromkeys(MODELS))

BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def _call(model, prompt, json_mode=False, temperature=0.8):
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature},
    }
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    r = requests.post(
        f"{BASE}/{model}:generateContent",
        headers={"x-goog-api-key": API_KEY, "Content-Type": "application/json"},
        json=body,
        timeout=120,
    )
    try:
        data = r.json()
    except Exception:
        data = {"raw": r.text[:500]}
    return r.status_code, data


def gemini_text(prompt, json_mode=False, retries=3):
    """Text return garchha. Fail bhayo bhane None."""
    if not API_KEY:
        print("ERROR: GEMINI_API_KEY khali chha. GitHub Secret ra workflow env check garnu.")
        return None

    for model in MODELS:
        for i in range(retries):
            try:
                code, data = _call(model, prompt, json_mode)
            except Exception as e:
                print(f"[{model}] retry {i} exception: {e}")
                time.sleep(4)
                continue

            cands = data.get("candidates")
            if code == 200 and cands:
                parts = cands[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts).strip()
                if text:
                    return text
                print(f"[{model}] retry {i}: khali text, finishReason="
                      f"{cands[0].get('finishReason')}")
            else:
                # asli karan yahi ho
                print(f"[{model}] retry {i} status={code} body={str(data)[:400]}")

                if code in (400, 403):
                    print("API key galat/block chha. Naya key banayera Secret update garnu.")
                    return None
                if code == 404:
                    print(f"Model '{model}' chhaina, aarko model try garchhu.")
                    break
                if code == 429:
                    msg = str(data).lower()
                    if "perday" in msg or "per day" in msg or "daily" in msg:
                        print(f"[{model}] aajako free quota sakiyo, aarko model try garchhu.")
                        break
                    time.sleep(20 * (i + 1))
                    continue
                if code in (500, 503):
                    time.sleep(8 * (i + 1))
                    continue
            time.sleep(4)
    return None


def gemini_json(prompt, retries=3):
    """JSON (dict/list) return garchha. Fail bhayo bhane None."""
    text = gemini_text(prompt, json_mode=True, retries=retries)
    if not text:
        return None
    text = text.replace("```json", "").replace("```", "").strip()
    try:
        return json.loads(text)
    except Exception as e:
        print("JSON parse failed:", e, text[:300])
        return None
