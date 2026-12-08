import os, json, random, asyncio, time, subprocess, urllib.parse
import requests, edge_tts
from PIL import Image, ImageDraw, ImageFont, ImageOps
import numpy as np
from moviepy.editor import ImageClip, AudioFileClip, CompositeVideoClip, concatenate_videoclips
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

W, H = 720, 1280
VOICE = "ne-NP-HemkalaNeural"   # male: ne-NP-SagarNeural
GEMINI_MODELS = [os.environ.get("GEMINI_MODEL", "gemini-3.6-flash"),
                 "gemini-3.7-flash", "gemini-3.5-flash"]
GREEN = (34, 197, 94)
FONT_PATH = "Mukta-Bold.ttf"

TOPICS = [
    "a poor student who failed but never gave up",
    "a mother who sacrificed everything for her child",
    "a farmer whose hard work finally paid off",
    "a young man who lost everything and started again",
    "a teacher who changed one student's life",
    "a friend who helped in the darkest time",
    "a village boy who became successful in the city",
    "a lesson about time, patience and discipline",
]


def make_story():
    topic = random.choice(TOPICS)
    prompt = (
        f"Write a short emotional story in NEPALI (Devanagari script) about: {topic}. "
        "Total narration 120-140 words, split into exactly 8 scenes. "
        "First scene must be a strong hook. Simple spoken Nepali. "
        'Return ONLY JSON: {"title":"Nepali title","scenes":[{"text":"Nepali narration",'
        '"image":"English image prompt, cinematic, emotional, vertical, detailed"}]}'
    )
    last_err = None
    for model in GEMINI_MODELS:
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/{model}"
               f":generateContent?key={os.environ['GEMINI_API_KEY']}")
        try:
            r = requests.post(url, json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"}}, timeout=120)
            if r.status_code == 404:
                print("model not found:", model)
                continue
            r.raise_for_status()
            txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            print("story model:", model)
            return json.loads(txt)
        except Exception as e:
            last_err = e
            print("gemini error:", model, e)
    raise RuntimeError(f"Gemini failed: {last_err}")


def get_image(prompt, path):
    url = ("https://image.pollinations.ai/prompt/"
           + urllib.parse.quote(prompt + ", cinematic lighting, highly detailed")
           + f"?width={W}&height={H}&nologo=true&seed={random.randint(1, 99999)}")
    for _ in range(5):
        try:
            r = requests.get(url, timeout=180)
            if r.ok and r.headers.get("content-type", "").startswith("image"):
                open(path, "wb").write(r.content)
                img = Image.open(path).convert("RGB")
                ImageOps.fit(img, (W, H)).save(path)
                return path
        except Exception as e:
            print("image retry:", e)
        time.sleep(8)
    Image.new("RGB", (W, H), (30, 30, 40)).save(path)
    return path


async def make_voice(text, path):
    await edge_tts.Communicate(text, VOICE, rate="-5%").save(path)


def to_wav(mp3, wav):
    subprocess.run(["ffmpeg", "-y", "-i", mp3, "-ar", "44100", "-ac", "2", wav],
                   check=True, capture_output=True)


def caption_img(chunk, active):
    size = 64
    while True:
        font = ImageFont.truetype(FONT_PATH, size, layout_engine=ImageFont.Layout.RAQM)
        space = font.getlength(" ")
        widths = [font.getlength(w) for w in chunk]
        total = sum(widths) + space * (len(chunk) - 1) + 24 * len(chunk)
        if total <= W - 40 or size <= 36:
            break
        size -= 4
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x = (W - total) / 2
    cy = H // 2
    for i, w in enumerate(chunk):
        bw = widths[i] + 24
        if i == active:
            d.rounded_rectangle([x, cy - size * 0.75, x + bw, cy + size * 0.75],
                                radius=14, fill=GREEN)
        d.text((x + 12, cy), w, font=font, fill="white", anchor="lm",
               stroke_width=5, stroke_fill="black")
        x += bw + space
    return np.array(img)


def scene_clip(text, img_path, wav_path):
    audio = AudioFileClip(wav_path)
    adur = audio.duration
    dur = adur - 0.05          # thoda chhoto, audio ko ant nabhetne
    audio = audio.subclip(0, dur)
    bg = (ImageClip(img_path).set_duration(dur)
          .resize(lambda t: 1 + 0.07 * t / dur).set_position("center"))
    words = text.split()
    weights = [len(w) + 1 for w in words]
    scale = dur / sum(weights)
    layers, t = [bg], 0.0
    for idx, w in enumerate(words):
        wd = weights[idx] * scale
        start = (idx // 3) * 3
        chunk = words[start:start + 3]
        arr = caption_img(chunk, idx - start)
        layers.append(ImageClip(arr).set_start(t).set_duration(wd))
        t += wd
    return CompositeVideoClip(layers, size=(W, H)).set_audio(audio).set_duration(dur)


def upload(path, title, desc):
    creds = Credentials(
        None, refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=["https://www.googleapis.com/auth/youtube.upload"])
    yt = build("youtube", "v3", credentials=creds)
    body = {
        "snippet": {"title": (title[:90] + " #Shorts"),
                    "description": desc + "\n\n#Shorts #Nepali",
                    "tags": ["Shorts", "Nepali", "Story", "Motivation"],
                    "categoryId": "22"},
        "status": {"privacyStatus": os.environ.get("PRIVACY", "private"),
                   "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": True},
    }
    res = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(path, chunksize=-1, resumable=True)).execute()
    print("Uploaded:", res["id"])


def main():
    story = make_story()
    print(story["title"])
    clips = []
    for i, sc in enumerate(story["scenes"]):
        img = get_image(sc["image"], f"scene{i}.jpg")
        mp3, wav = f"scene{i}.mp3", f"scene{i}.wav"
        asyncio.run(make_voice(sc["text"], mp3))
        to_wav(mp3, wav)
        clips.append(scene_clip(sc["text"], img, wav))
    final = concatenate_videoclips(clips, method="compose")
    final.write_videofile("out.mp4", fps=24, codec="libx264", audio_codec="aac",
                          preset="veryfast", threads=2)
    full_text = " ".join(s["text"] for s in story["scenes"])
    upload("out.mp4", story["title"], full_text)


if __name__ == "__main__":
    main()
