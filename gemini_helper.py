import os, time, json, requests

API_KEY=os.getenv("GEMINI_API_KEY","").strip()
BASE="https://generativelanguage.googleapis.com/v1beta/models"
MODELS=list(dict.fromkeys([x for x in [
    os.getenv("GEMINI_MODEL","").strip(),
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash"
] if x]))

def gemini_json(prompt):
    if not API_KEY:
        raise RuntimeError("GEMINI_API_KEY GitHub Secret मा राखिएको छैन।")
    for model in MODELS:
        for attempt in range(3):
            try:
                r=requests.post(
                    f"{BASE}/{model}:generateContent",
                    headers={"x-goog-api-key":API_KEY,"Content-Type":"application/json"},
                    json={"contents":[{"parts":[{"text":prompt}]}],
                          "generationConfig":{"temperature":0.85,"responseMimeType":"application/json"}},
                    timeout=150)
                if r.status_code==404:
                    break
                if r.status_code in (429,500,503):
                    print(model,"temporary error",r.status_code,r.text[:250])
                    time.sleep(8*(attempt+1)); continue
                if r.status_code!=200:
                    raise RuntimeError(f"Gemini API {r.status_code}: {r.text[:600]}")
                parts=r.json().get("candidates",[{}])[0].get("content",{}).get("parts",[])
                raw="".join(p.get("text","") for p in parts).strip()
                if raw:
                    return json.loads(raw.replace("```json","").replace("```","").strip())
            except (requests.RequestException,json.JSONDecodeError) as e:
                print("Gemini retry:",e); time.sleep(5)
    raise RuntimeError("Gemini का कुनै Free-tier model बाट JSON आएन। API quota/model उपलब्धता जाँच्नुहोस्।")
