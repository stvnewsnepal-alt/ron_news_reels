import os, json, random, asyncio, time, subprocess, urllib.parse
import requests, edge_tts
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageEnhance
import numpy as np
from moviepy.editor import ImageClip, AudioFileClip, CompositeVideoClip, CompositeAudioClip
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

W, H, FPS = 720, 1280, 30
T = 0.4          # transition (push slide) seconds
GAP = 0.35       # pause after each scene voice
VOICE = "ne-NP-HemkalaNeural"   # male: ne-NP-SagarNeural
GEMINI_MODELS = [os.environ.get("GEMINI_MODEL", "gemini-3.6-flash"),
                 "gemini-3.7-flash", "gemini-3.5-flash"]
GREEN = (60, 213, 85)
FONT_PATH = "Mukta-Bold.ttf"
BAND = 220       # caption band height
STYLE = ("cinematic 3D animated movie style, warm color grading, soft lighting, "
         "highly detailed, vertical 9:16")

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
        "Total narration 140-150 words, split into exactly 8 scenes. "
        "First scene must be a strong hook. Simple spoken Nepali. "
        'Return ONLY JSON: {"title":"Nepali title",'
        '"character":"English one-line description of the main character (age, hair, clothes)",'
        '"scenes":[{"text":"Nepali narration","image":"English scene description, emotional, cinematic"}]}'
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
           + urllib.parse.quote(prompt)
           + f"?width={W}&height={H}&nologo=true&seed={random.randint(1, 99999)}")
    for _ in range(5):
        try:
            r = requests.get(url, timeout=180)
            if r.ok and r.headers.get("content-type", "").startswith("image"):
                open(path, "wb").write(r.content)
                img = Image.open(path).convert("RGB")
                img = ImageOps.fit(img, (W, H))
                img = ImageEnhance.Contrast(img).enhance(1.08)   # halka color grade
                img = ImageEnhance.Color(img).enhance(1.10)
                img.save(path, quality=95)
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


def make_chunks(words):
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= 3 or w[-1] in "।.,?!":
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def caption_img(chunk, active):
    size = 64
    while True:
        font = ImageFont.truetype(FONT_PATH, size, layout_engine=ImageFont.Layout.RAQM)
        space = font.getlength(" ")
        widths = [font.getlength(w) for w in chunk]
        total = sum(widths) + space * (len(chunk) - 1) + 24 * len(chunk)
        if total <= W - 40 or size <= 34:
            break
        size -= 4
    img = Image.new("RGBA", (W, BAND), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x = (W - total) / 2
    cy = BAND // 2
    for i, w in enumerate(chunk):
        bw = widths[i] + 24
        if i == active:
            d.rounded_rectangle([x, cy - size * 0.72, x + bw, cy + size * 0.72],
                                radius=14, fill=GREEN)
        d.text((x + 12 + 2, cy + 3), w, font=font, fill=(0, 0, 0, 120), anchor="lm")  # shadow
        d.text((x + 12, cy), w, font=font, fill="white", anchor="lm",
               stroke_width=5, stroke_fill="black")
        x += bw + space
    return np.array(img)


def ease(u):
    u = min(max(u, 0.0), 1.0)
    return u * u * (3 - 2 * u)


def make_pos(L, enter, leave):
    def pos(t):
        x = 0.0
        if enter and t < T:
            x = -W + W * ease(t / T)           # naya scene baayaa bata aauchha
        if leave and t > L - T:
            x = W * ease((t - (L - T)) / T)    # purano scene daayaa tira jaanchha
        return (int(x), 0)
    return pos


def build_scene(i, n, text, img_path, audio):
    enter, leave = i > 0, i < n - 1
    off = T if enter else 0.0
    dur_a = audio.duration
    d = dur_a + GAP
    L = d + off
    bg = (ImageClip(img_path).set_duration(L)
          .resize(lambda t: 1 + 0.06 * t / L).set_position("center"))
    layers = [bg]
    words = text.split()
    weights = [len(w) + 1 + (3 if w[-1] in "।.,?!" else 0) for w in words]
    scale = dur_a / sum(weights)
    t, widx = off, 0
    for chunk in make_chunks(words):
        for k in range(len(chunk)):
            wd = weights[widx] * scale
            arr = caption_img(chunk, k)
            layers.append(ImageClip(arr).set_start(t).set_duration(wd)
                          .set_position((0, H // 2 - BAND // 2)))
            t += wd
            widx += 1
    scene = CompositeVideoClip(layers, size=(W, H)).set_duration(L)
    scene = scene.set_position(make_pos(L, enter, leave))
    return scene, d, off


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
    char = story.get("character", "")
    scenes = story["scenes"]
    n = len(scenes)
    vclips, aclips, start = [], [], 0.0
    for i, sc in enumerate(scenes):
        img = get_image(f"{char}. {sc['image']}, {STYLE}", f"scene{i}.jpg")
        mp3, wav = f"scene{i}.mp3", f"scene{i}.wav"
        asyncio.run(make_voice(sc["text"], mp3))
        to_wav(mp3, wav)
        a = AudioFileClip(wav)
        a = a.subclip(0, a.duration - 0.05)
        clip, d, off = build_scene(i, n, sc["text"], img, a)
        vclips.append(clip.set_start(start - off))
        aclips.append(a.set_start(start))
        start += d
    final = CompositeVideoClip(vclips, size=(W, H)).set_duration(start)
    final = final.set_audio(CompositeAudioClip(aclips).set_duration(start))
    final.write_videofile("out.mp4", fps=FPS, codec="libx264", audio_codec="aac",
                          bitrate="2000k", audio_bitrate="128k",
                          preset="veryfast", threads=2)
    full_text = " ".join(s["text"] for s in scenes)
    upload("out.mp4", story["title"], full_text)


if __name__ == "__main__":
    main()
