import os, re, json, glob, asyncio, subprocess, requests
import xml.etree.ElementTree as ET
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageFilter, ImageChops
import edge_tts
from gemini_helper import gemini_json

W, H = 720, 1280
FPS = 30
CHANNEL = os.environ.get("CHANNEL_NAME", "Ron News Nepal")
PRIVACY = os.environ.get("UPLOAD_PRIVACY", "private") or "private"
VOICE = "ne-NP-SagarNeural"
FEEDS = ["https://www.onlinekhabar.com/feed", "https://www.setopati.com/feed"]
UA = {"User-Agent": "Mozilla/5.0"}

WHITE, DIM = (240, 242, 250), (78, 84, 110)
PURPLE, PURPLE_DIM = (122, 130, 255), (62, 66, 130)
BOX_X, BOX_Y, BOX_W, BOX_H = 40, 230, 640, 530
VARIANTS = [(1.0, .5, .5), (1.5, .2, .4), (1.5, .8, .4), (1.9, .5, .3), (1.4, .5, .85)]


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-1500:])
        raise RuntimeError("ffmpeg/ffprobe failed")
    return r.stdout


# ---------- samachar ----------
def load_posted():
    try:
        return json.load(open("posted.json"))
    except Exception:
        return []


def pick_news(posted):
    for url in FEEDS:
        try:
            root = ET.fromstring(requests.get(url, headers=UA, timeout=30).content)
        except Exception as e:
            print("feed error", url, e)
            continue
        for it in root.iter("item"):
            link = (it.findtext("link") or "").strip()
            if not link or link in posted:
                continue
            title = (it.findtext("title") or "").strip()
            desc = re.sub(r"<[^>]+>", " ", it.findtext("description") or "").strip()
            return {"title": title, "desc": desc[:1000], "link": link}
    return None


def get_image(link, out):
    try:
        html = requests.get(link, headers=UA, timeout=30).text
        m = re.search(r'property=["\']og:image["\'][^>]*content=["\']([^"\']+)', html) \
            or re.search(r'content=["\']([^"\']+)["\'][^>]*property=["\']og:image', html)
        if not m:
            return None
        open(out, "wb").write(requests.get(m.group(1), headers=UA, timeout=30).content)
        Image.open(out).verify()
        return out
    except Exception as e:
        print("image error", e)
        return None


# ---------- script (Gemini) ----------
def make_script(news):
    prompt = f"""तिमी नेपाली समाचारको YouTube Shorts स्क्रिप्ट लेखक हौ। तल दिइएको समाचारमा मात्र आधारित भएर
शुद्ध औपचारिक नेपालीमा करिब ६० सेकेन्डको भिडियो स्क्रिप्ट लेख।

नियम:
- ८ वटा दृश्य (scene)। पहिलो दृश्यले ध्यान तान्ने मुख्य कुरा भन्ने, अन्तिम दृश्यमा सारांश।
- प्रत्येक दृश्यको "text" मा १-२ छोटा वाक्य (जम्मा करिब १४०-१६० शब्द)।
- "heading": २-३ शब्दको छोटो शीर्षक, "accent": heading मा भएको एउटा शब्द।
- "keys": text मा भएका १-३ मुख्य शब्द (हुबहु उही रूपमा)।
- "card": समाचारमा भएको तथ्य (नाम, रकम, स्थान, मिति) देखाउन चाहिँ भने
  {{"header": "छोटो नाम", "rows": [["लेबल", "मान"], ...]}} (बढीमा ३ पङ्क्ति), नत्र null।
  समाचारमा नभएको कुरा कहिल्यै नलेख्ने, अनुमान नगर्ने।
- कम्तीमा ३ दृश्यमा card राख, बाँकीमा null (फोटो देखिन्छ)।

केवल JSON फर्काऊ:
{{"title": "YouTube शीर्षक", "scenes": [{{"heading": "", "accent": "", "text": "", "keys": [], "card": null}}]}}

समाचार शीर्षक: {news['title']}
विवरण: {news['desc']}"""
    data = gemini_json(prompt)
    if not data or not data.get("scenes"):
        return None
    return data


# ---------- design ----------
@lru_cache(maxsize=None)
def font_path(bold):
    names = (["NotoSansDevanagari-Bold.ttf", "NotoSansDevanagari-SemiBold.ttf"] if bold else []) \
        + ["NotoSansDevanagari-Regular.ttf"]
    for n in names:
        hit = glob.glob(f"/usr/share/fonts/**/{n}", recursive=True)
        if hit:
            return hit[0]
    hit = glob.glob("/usr/share/fonts/**/*Devanagari*.ttf", recursive=True)
    if hit:
        return hit[0]
    raise RuntimeError("Devanagari font bhetiyena (fonts-noto-core install garnu)")


@lru_cache(maxsize=None)
def F(size, bold=True):
    return ImageFont.truetype(font_path(bold), size)


def clean(w):
    return re.sub(r"[^\w]", "", w, flags=re.UNICODE)


def wrap_text(font, text, maxw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if font.getlength(t) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def bg_layer():
    base = Image.new("RGB", (W, H), (7, 9, 20))
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    ImageDraw.Draw(glow).ellipse([-120, 300, W + 120, 1000], fill=(28, 32, 74))
    return ImageChops.add(base, glow.filter(ImageFilter.GaussianBlur(170)))


def draw_title(img, heading, accent):
    d = ImageDraw.Draw(img)
    words = heading.split() or [""]
    size = 60
    while True:
        f = F(size, True)
        sp = f.getlength(" ")
        total = sum(f.getlength(w) for w in words) + sp * (len(words) - 1)
        if total <= W - 80 or size <= 34:
            break
        size -= 4
    idx = next((i for i, w in enumerate(words) if clean(w) == clean(accent)), len(words) - 1)
    x = (W - total) / 2
    for i, w in enumerate(words):
        d.text((x, 80), w, font=f, fill=PURPLE if i == idx else WHITE)
        x += f.getlength(w) + sp


def draw_photo(img, path, idx):
    z, ax, ay = VARIANTS[idx % len(VARIANTS)]
    im = Image.open(path).convert("RGB")
    w, h = im.size
    cw, ch = w / z, h / z
    l, t = (w - cw) * ax, (h - ch) * ay
    im = ImageOps.fit(im.crop((int(l), int(t), int(l + cw), int(t + ch))),
                      (BOX_W, BOX_H), method=Image.LANCZOS)
    mask = Image.new("L", (BOX_W, BOX_H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, BOX_W - 1, BOX_H - 1], radius=28, fill=255)
    img.paste(im, (BOX_X, BOX_Y), mask)
    ImageDraw.Draw(img).rounded_rectangle([BOX_X, BOX_Y, BOX_X + BOX_W - 1, BOX_Y + BOX_H - 1],
                                          radius=28, outline=(70, 76, 130), width=2)


def draw_card(img, card, heading):
    d = ImageDraw.Draw(img)
    card = card or {}
    rows = [[str(a), str(b)] for a, b in (card.get("rows") or [])[:3]]
    head = str(card.get("header") or "")
    if not rows:
        rows, head = [["", heading]], ""
    cw = 600
    x0 = (W - cw) // 2
    fl, fv = F(26, False), F(40, True)
    items, h = [], 70
    for lab, val in rows:
        vl = wrap_text(fv, val, cw - 80)[:3]
        items.append((lab, vl))
        h += (36 if lab else 0) + len(vl) * 62 + 34
    h += 10
    y0 = BOX_Y + (BOX_H - h) // 2
    d.rounded_rectangle([x0, y0, x0 + cw, y0 + h], radius=22, fill=(242, 243, 247))
    for i in range(3):
        d.ellipse([x0 + 24 + i * 24, y0 + 24, x0 + 36 + i * 24, y0 + 36],
                  fill=[(255, 95, 86), (255, 189, 46), (39, 201, 63)][i])
    if head:
        d.text((x0 + 110, y0 + 17), head, font=F(24, False), fill=(110, 115, 135))
    y = y0 + 70
    for lab, vl in items:
        if lab:
            d.text((x0 + 40, y), lab, font=fl, fill=(120, 125, 145))
            y += 36
        for ln in vl:
            d.text((x0 + 40, y), ln, font=fv, fill=(20, 24, 40))
            y += 62
        y += 12
        d.line([x0 + 40, y, x0 + cw - 40, y], fill=(222, 224, 232), width=2)
        y += 22


def layout_caption(text):
    f = F(42, True)
    sp = f.getlength(" ")
    lines, cur, curw = [], [], 0
    for w in text.split():
        wl = f.getlength(w)
        add = wl if not cur else sp + wl
        if cur and curw + add > W - 110:
            lines.append((cur, curw))
            cur, curw = [w], wl
        else:
            cur.append(w)
            curw += add
    if cur:
        lines.append((cur, curw))
    lh = 72
    top = 975 - len(lines) * lh / 2
    pos = []
    for li, (ws, tw) in enumerate(lines):
        x, y = (W - tw) / 2, top + li * lh
        for w in ws:
            pos.append((w, x, y))
            x += f.getlength(w) + sp
    return pos


def render_state(static, pos, keys, k, out):
    img = static.copy()
    d = ImageDraw.Draw(img)
    f = F(42, True)
    for i, (w, x, y) in enumerate(pos):
        key = clean(w) in keys
        if i <= k:
            col = PURPLE if key else WHITE
        else:
            col = PURPLE_DIM if key else DIM
        d.text((x, y), w, font=f, fill=col)
    img.save(out)


# ---------- audio / video ----------
async def _tts(text, out):
    await edge_tts.Communicate(text, VOICE, rate="+10%").save(out)


def tts(text, out):
    for i in range(3):
        try:
            asyncio.run(_tts(text, out))
            if os.path.getsize(out) > 1000:
                return
        except Exception as e:
            print("tts retry", i, e)
    raise RuntimeError("edge-tts failed")


def dur(path):
    return float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                     "-of", "csv=p=0", path]).strip())


def build_video(scenes, photo):
    os.makedirs("work", exist_ok=True)
    bg = bg_layer()
    PAD = 0.35
    frames, wavs = [], []
    for si, sc in enumerate(scenes):
        text = sc["text"].strip()
        mp3, wav = f"work/s{si}.mp3", f"work/s{si}.wav"
        tts(text, mp3)
        sh(["ffmpeg", "-y", "-i", mp3, "-ar", "44100", "-ac", "2",
            "-af", f"apad=pad_dur={PAD}", wav])
        total = dur(wav)
        wavs.append(wav)

        static = bg.copy()
        heading = sc.get("heading") or ""
        draw_title(static, heading, sc.get("accent") or "")
        card = sc.get("card")
        if isinstance(card, dict) and card.get("rows"):
            draw_card(static, card, heading)
        elif photo:
            draw_photo(static, photo, si)
        else:
            draw_card(static, None, heading)
        ImageDraw.Draw(static).text((W // 2 - F(24, False).getlength(CHANNEL) / 2, 1215),
                                    CHANNEL, font=F(24, False), fill=(60, 66, 96))

        pos = layout_caption(text)
        keys = {clean(w) for k in (sc.get("keys") or []) for w in str(k).split()}
        weights = [len(clean(w)) + 1 for w, _, _ in pos]
        speech = max(total - PAD, 0.5)
        for k in range(len(pos)):
            png = f"work/s{si}_w{k}.png"
            render_state(static, pos, keys, k, png)
            t = speech * weights[k] / sum(weights)
            if k == len(pos) - 1:
                t += PAD
            frames.append((png, t))

    with open("work/frames.txt", "w") as f:
        for png, t in frames:
            f.write(f"file '{os.path.basename(png)}'\nduration {t:.3f}\n")
        f.write(f"file '{os.path.basename(frames[-1][0])}'\n")
    with open("work/audio.txt", "w") as f:
        for w in wavs:
            f.write(f"file '{os.path.basename(w)}'\n")

    sh(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "work/frames.txt",
        "-vf", f"fps={FPS},format=yuv420p", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "20", "work/video.mp4"])
    sh(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "work/audio.txt",
        "-c", "copy", "work/voice.wav"])

    if os.path.exists("music.mp3"):
        sh(["ffmpeg", "-y", "-i", "work/video.mp4", "-i", "work/voice.wav",
            "-stream_loop", "-1", "-i", "music.mp3",
            "-filter_complex",
            "[2:a]volume=0.05[m];[1:a][m]amix=inputs=2:duration=first:dropout_transition=0[a]",
            "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac",
            "-b:a", "160k", "-shortest", "final.mp4"])
    else:
        sh(["ffmpeg", "-y", "-i", "work/video.mp4", "-i", "work/voice.wav",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "final.mp4"])
    return "final.mp4"


# ---------- YouTube ----------
def yt_token():
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["YT_CLIENT_ID"],
        "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"],
        "grant_type": "refresh_token"}, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"YouTube token error: {r.text}")
    return r.json()["access_token"]


def upload(path, title, desc):
    meta = {"snippet": {"title": (title + " #Shorts")[:95], "description": desc,
                        "categoryId": "25"},
            "status": {"privacyStatus": PRIVACY, "selfDeclaredMadeForKids": False}}
    B = "xxBOUNDARYxx"
    body = (f"--{B}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
            f"{json.dumps(meta, ensure_ascii=False)}\r\n--{B}\r\n"
            f"Content-Type: video/mp4\r\n\r\n").encode("utf-8") \
        + open(path, "rb").read() + f"\r\n--{B}--".encode()
    r = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=multipart&part=snippet,status",
        headers={"Authorization": f"Bearer {yt_token()}",
                 "Content-Type": f"multipart/related; boundary={B}"},
        data=body, timeout=600)
    print("YouTube:", r.status_code, r.text[:300])
    if r.status_code != 200:
        raise RuntimeError("YouTube upload failed")


def main():
    posted = load_posted()
    news = pick_news(posted)
    if not news:
        raise SystemExit("Naya samachar bhetiyena")
    print("News:", news["title"])
    data = make_script(news)
    if not data:
        raise SystemExit("Gemini le script banauna sakena (upar ko status/body herne)")
    photo = get_image(news["link"], "work_bg.jpg")
    video = build_video(data["scenes"], photo)
    upload(video, data.get("title") or news["title"], news["title"] + "\n\n" + news["link"])
    posted.append(news["link"])
    json.dump(posted[-200:], open("posted.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
