import os, io, re, json, random, asyncio, subprocess, html
import requests
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS = 720, 1280, 30
FONT = "Mukta-Bold.ttf"
VOICE = os.getenv("TTS_VOICE", "ne-NP-HemkalaNeural")   # ya ne-NP-SagarNeural
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
PRIVACY = os.getenv("YT_PRIVACY", "public")              # test garda "private"
FEEDS = ["https://www.onlinekhabar.com/feed", "https://www.setopati.com/feed"]
USED_FILE = "used.json"

BG_TOP, BG_BOT = (5, 7, 18), (13, 15, 36)
ACCENT, WHITE, DIM = (124, 131, 255), (245, 246, 252), (90, 95, 128)
UA = {"User-Agent": "Mozilla/5.0"}


# ---------- helpers ----------
def run(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def dur(path):
    o = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                 "-of", "default=nw=1:nk=1", path])
    return float(o.strip())

def font(sz):
    return ImageFont.truetype(FONT, sz, layout_engine=ImageFont.Layout.RAQM)

def load_used():
    try:
        return json.load(open(USED_FILE, encoding="utf-8"))
    except Exception:
        return []

def make_bg():
    from PIL import ImageChops
    bg = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(bg)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(BG_TOP[i] + (BG_BOT[i] - BG_TOP[i]) * t) for i in range(3)))
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    ImageDraw.Draw(glow).ellipse((80, 420, 640, 900), fill=(24, 28, 80))
    glow = glow.filter(ImageFilter.GaussianBlur(120))
    return ImageChops.add(bg, glow)


# ---------- news + script ----------
def fetch_news(used):
    import feedparser
    items = []
    for u in FEEDS:
        try:
            feed = feedparser.parse(requests.get(u, headers=UA, timeout=30).content)
            for e in feed.entries[:12]:
                t = html.unescape(e.get("title", "")).strip()
                s = re.sub(r"<[^>]+>", " ", html.unescape(e.get("summary", ""))).strip()
                if t and t not in used:
                    items.append({"title": t, "summary": s[:500]})
        except Exception as ex:
            print("feed error", u, ex)
    return items[:20]

def gemini_script(items):
    listing = "\n".join(f"{i}. {x['title']} -- {x['summary']}" for i, x in enumerate(items))
    prompt = f"""You write 60-second YouTube Shorts explainers in NEPALI (Devanagari script).
From the news list below pick ONE story that is most interesting for a general Nepali audience.
Use ONLY facts present in that story's title/summary. Do not invent numbers, names or quotes.
Return JSON only:
{{"source_index": <int>,
 "yt_title": "<Nepali title, max 80 chars, curiosity-driven>",
 "description": "<2 short Nepali lines>",
 "tags": ["...", "..."],
 "scenes": [{{"title": "<2-4 Nepali words, shown big on top>",
              "hl": "<ONE word copied exactly from title to highlight>",
              "caption": "<8-14 Nepali words, spoken narration, simple spoken style>",
              "img": "<2-3 English words describing a generic stock photo>"}}]}}
Rules: exactly 13 scenes. Scene 1 = strong hook question. Last scene = short outro asking viewers to follow.
Each scene is a new idea; keep sentences short.

NEWS:
{listing}"""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    for attempt in range(3):
        try:
            r = requests.post(url, params={"key": os.environ["GEMINI_API_KEY"]}, timeout=180,
                              json={"contents": [{"parts": [{"text": prompt}]}],
                                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.7}})
            txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            data = json.loads(txt)
            assert 8 <= len(data["scenes"]) <= 16
            data["source_index"] = int(data["source_index"])
            items[data["source_index"]]
            return data
        except Exception as ex:
            print("gemini retry", attempt, ex)
    raise SystemExit("Gemini le script banauna sakena")


# ---------- images ----------
def stock_card(q, w=640, h=400):
    img = None
    try:
        r = requests.get("https://pixabay.com/api/", timeout=30, params={
            "key": os.environ["PIXABAY_API_KEY"], "q": q, "image_type": "photo",
            "orientation": "horizontal", "per_page": 10, "safesearch": "true"}).json()
        hits = r.get("hits", [])
        if hits:
            h0 = random.choice(hits[:5])
            img = Image.open(io.BytesIO(requests.get(h0["largeImageURL"], timeout=60).content)).convert("RGB")
    except Exception as ex:
        print("pixabay error", ex)
    return card_from(img, w, h)

def card_from(img, w=640, h=400):
    if img is None:
        img = Image.new("RGB", (w, h), (20, 24, 60))
    else:
        s = max(w / img.width, h / img.height)
        img = img.resize((int(img.width * s) + 1, int(img.height * s) + 1))
        l, t = (img.width - w) // 2, (img.height - h) // 2
        img = img.crop((l, t, l + w, t + h))
        tint = Image.new("RGB", (w, h), (10, 14, 50))
        img = Image.blend(img, tint, 0.35)
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), 28, fill=255)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(img, (0, 0), m)
    ImageDraw.Draw(out).rounded_rectangle((0, 0, w - 1, h - 1), 28, outline=(70, 76, 150), width=3)
    return out


# ---------- frames ----------
def wrap(words, f, maxw):
    lines, cur, sp = [], [], f.getlength(" ")
    for i, w in enumerate(words):
        test = sum(f.getlength(words[j]) for j in cur + [i]) + sp * len(cur)
        if cur and test > maxw:
            lines.append(cur); cur = [i]
        else:
            cur.append(i)
    if cur: lines.append(cur)
    return lines

def draw_lines(d, words, colors, f, y, maxw, gap=14):
    sp = f.getlength(" ")
    for line in wrap(words, f, maxw):
        total = sum(f.getlength(words[i]) for i in line) + sp * (len(line) - 1)
        x = (W - total) / 2
        for i in line:
            d.text((x, y), words[i], font=f, fill=colors[i])
            x += f.getlength(words[i]) + sp
        y += f.size + gap
    return y

def render_frame(bg, scene, card, k, path):
    im = bg.copy()
    d = ImageDraw.Draw(im)
    tw = scene["title"].split()
    hl = scene.get("hl", "").strip()
    tcol = [ACCENT if w.strip("?!,.") == hl.strip("?!,.") else WHITE for w in tw]
    draw_lines(d, tw, tcol, font(62), 110, W - 90)
    im.paste(card, ((W - card.width) // 2, 370), card)
    cw = scene["caption"].split()
    ccol = [WHITE if i < k else (ACCENT if i == k else DIM) for i in range(len(cw))]
    draw_lines(d, cw, ccol, font(46), 850, W - 90)
    im.save(path)


# ---------- voice ----------
async def _tts(text, path):
    import edge_tts
    await edge_tts.Communicate(text, VOICE).save(path)

def tts(text, mp3, wav):
    for attempt in range(3):
        try:
            asyncio.run(_tts(text, mp3)); break
        except Exception as ex:
            print("tts retry", ex)
    else:
        raise SystemExit("TTS fail bhayo")
    run(["ffmpeg", "-y", "-i", mp3, "-af", "apad=pad_dur=0.25", "-ar", "44100", "-ac", "1", wav])


# ---------- build video ----------
def build_video(scenes, out="out.mp4", tts_fn=tts, card_fn=stock_card):
    os.makedirs("work", exist_ok=True)
    bg = make_bg()
    vlines, alines = [], []
    for n, sc in enumerate(scenes):
        wav = f"work/s{n}.wav"
        tts_fn(sc["caption"], f"work/s{n}.mp3", wav)
        total = dur(wav)
        card = card_fn(sc.get("img", "technology"))
        words = sc["caption"].split()
        wts = [len(w) + 2 for w in words]
        for k, wt in enumerate(wts):
            p = f"work/f{n}_{k}.png"
            render_frame(bg, sc, card, k, p)
            vlines.append(f"file '{os.path.abspath(p)}'\nduration {total * wt / sum(wts):.3f}")
        alines.append(f"file '{os.path.abspath(wav)}'")
    vlines.append(vlines[-1].split("\n")[0])          # concat demuxer: last frame repeat
    open("work/v.txt", "w").write("\n".join(vlines))
    open("work/a.txt", "w").write("\n".join(alines))
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "work/a.txt", "-c", "copy", "work/audio.wav"])
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "work/v.txt", "-i", "work/audio.wav",
         "-vf", f"fps={FPS},format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
         "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out])
    return out


# ---------- youtube ----------
def upload(path, title, desc, tags):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"],
                        token_uri="https://oauth2.googleapis.com/token",
                        client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"],
                        scopes=["https://www.googleapis.com/auth/youtube.upload"])
    yt = build("youtube", "v3", credentials=creds)
    body = {"snippet": {"title": title[:95], "description": desc, "tags": tags[:15], "categoryId": "25"},
            "status": {"privacyStatus": PRIVACY, "selfDeclaredMadeForKids": False}}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(path, mimetype="video/mp4", resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


def main():
    used = load_used()
    items = fetch_news(used)
    if not items:
        raise SystemExit("naya news bhetiyena")
    data = gemini_script(items)
    src = items[data["source_index"]]
    out = build_video(data["scenes"])
    print("video ready, length", dur(out))
    title = data["yt_title"]
    if "#Shorts" not in title:
        title = title[:85] + " #Shorts"
    desc = data.get("description", "") + "\n\n#Shorts #Nepal #News"
    vid = upload(out, title, desc, data.get("tags", []) + ["Shorts", "Nepal"])
    print("uploaded: https://youtu.be/" + vid)
    used.append(src["title"])
    json.dump(used[-300:], open(USED_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
