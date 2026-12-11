import os, re, json, glob, math, asyncio, subprocess
import requests
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops
import edge_tts
from gemini_helper import gemini_json

# ================= settings (GitHub Variables ma rakhna sakinchha) =================
CHANNEL = os.environ.get("CHANNEL_NAME", "My Channel")
CATEGORY = os.environ.get("CATEGORY", "CODING BASICS")
HANDLE = os.environ.get("HANDLE", "@mychannel")
TAGLINE = os.environ.get("TAGLINE", "BEGINNER-FRIENDLY CODING EXPLAINERS")
CTA = os.environ.get("CTA", "Follow for simple tech breakdowns")
LANG = os.environ.get("LANG_MODE", "ne")          # ne = Nepali, hi = Hindi
PRIVACY = os.environ.get("UPLOAD_PRIVACY", "private") or "private"
VOICES = {"ne": "ne-NP-SagarNeural", "hi": "hi-IN-MadhurNeural"}
VOICE = VOICES.get(LANG, VOICES["ne"])

W, H, SS, FPS = 720, 1280, 2, 30
BG = (6, 10, 20)
WHITE, GRAY, DGRAY = (236, 240, 248), (125, 138, 160), (52, 66, 90)
BLUE, ORANGE, GREEN = (64, 168, 240), (245, 166, 35), (56, 200, 110)
COL = {"white": WHITE, "blue": BLUE, "orange": ORANGE, "green": GREEN, "gray": GRAY}

DEFAULT_TOPICS = [
    "API bhaneko k ho?", "Git ra GitHub k ho?", "Database bhaneko k ho?",
    "Frontend ra Backend ko pharak", "HTTP ra HTTPS k ho?", "Cloud computing k ho?",
    "JSON bhaneko k ho?", "Docker k ho?", "DNS le kasari kaam garchha?",
    "Variable ra Function k ho?", "Loop bhaneko k ho?", "Cookies ra Session k ho?",
    "Server bhaneko k ho?", "SQL ra NoSQL ko pharak", "Open source k ho?",
]


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-1500:])
        raise RuntimeError("ffmpeg/ffprobe failed")
    return r.stdout


# ================= topic + script =================
def load_posted():
    try:
        return json.load(open("posted.json"))
    except Exception:
        return []


def pick_topic(posted):
    t = os.environ.get("TOPIC", "").strip()
    if t:
        return t
    topics = DEFAULT_TOPICS
    if os.path.exists("topics.txt"):
        topics = [x.strip() for x in open("topics.txt", encoding="utf-8") if x.strip()]
    for x in topics:
        if x not in posted:
            return x
    return None


def make_script(topic):
    if LANG == "hi":
        cap_lang, say_lang = "Roman Hindi (Hinglish)", "शुद्ध हिन्दी (देवनागरी)"
    else:
        cap_lang, say_lang = "Roman Nepali", "सरल नेपाली (देवनागरी)"
    prompt = f"""You write scripts for 55-second vertical coding-explainer videos for complete beginners.
Topic: "{topic}"

Return ONLY JSON:
{{"title": "short YouTube title (Roman script)", "scenes": [ ... ]}}

Make 5 or 6 scenes, in this order: one "hero", then 3 or 4 of ("flow" or "list"), then one "outro".
Scene fields:
- every scene: "type", "section" (2-4 word UPPERCASE English label), "beats"
- "beats": 2 or 3 items per scene, each {{"caption": ..., "say": ...}}
    caption = one short sentence (max 12 words) in {cap_lang}, technical words stay in English.
    say = the same sentence in {say_lang}; write English tech words in Devanagari so the voice reads them well.
    Total of all beats across the video: 15 to 18 beats.
- "hero": "big" (1-4 chars, e.g. "API"), "tags": [["WORD","blue"],["WORD","orange"]], "title" (UPPERCASE English, max 4 words), "sub" (short English line)
- "flow": optional "top" (UPPERCASE English), "nodes": 2 to 4 items {{"label": UPPERCASE, "sub": short English, "color": "white|blue|orange", "icon": "user|phone|server|db|cloud|bell|code|api"}},
         "edges": list of (nodes-1) short English labels like "1. Order", optional "back": short English label for a return arrow
- "list": "head" (UPPERCASE English), "title" (UPPERCASE English), "items": 2 to 4 items {{"name": ..., "sub": short English}}
- "outro": nothing extra, its beats should say thanks and ask to follow.
Use an everyday analogy (e.g. restaurant) for the first flow. Be factually correct and simple."""
    data = gemini_json(prompt)
    if not data or not data.get("scenes"):
        return None
    return normalize(data)


def normalize(data):
    scenes = []
    for sc in data["scenes"]:
        t = sc.get("type")
        beats = [b for b in (sc.get("beats") or []) if b.get("say") and b.get("caption")]
        if t not in ("hero", "flow", "list", "outro") or not beats:
            continue
        sc["beats"] = beats[:3]
        sc["section"] = str(sc.get("section") or "").upper()[:32]
        if t == "flow":
            nodes = (sc.get("nodes") or [])[:4]
            if len(nodes) < 2:
                continue
            edges = list(sc.get("edges") or [])[:len(nodes) - 1]
            edges += [""] * (len(nodes) - 1 - len(edges))
            sc["nodes"], sc["edges"] = nodes, edges
        if t == "list":
            sc["items"] = (sc.get("items") or [])[:4]
            if not sc["items"]:
                continue
        scenes.append(sc)
    if not scenes:
        return None
    if scenes[-1]["type"] != "outro":
        scenes.append({"type": "outro", "section": "SUMMARY",
                       "beats": [{"caption": "Follow garnus, aaja ko lagi yati nai!",
                                  "say": "फलो गर्नुहोस्, आजको लागि यति नै!"}]})
    data["scenes"] = scenes
    return data


# ================= drawing toolkit (supersampled) =================
@lru_cache(maxsize=None)
def font_file(kind):
    pats = {"bold": ["DejaVuSans-Bold.ttf"], "reg": ["DejaVuSans.ttf"],
            "mono": ["DejaVuSansMono-Bold.ttf", "DejaVuSansMono.ttf"]}[kind]
    for p in pats + ["*.ttf"]:
        hit = sorted(glob.glob(f"/usr/share/fonts/**/{p}", recursive=True))
        if hit:
            return hit[0]
    raise RuntimeError("font bhetiyena (fonts-dejavu-core install garnu)")


@lru_cache(maxsize=None)
def FNT(kind, size):
    return ImageFont.truetype(font_file(kind), int(size * SS))


def lerp(c, a):
    return tuple(int(BG[i] + (c[i] - BG[i]) * a) for i in range(3))


def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def ap(t, start, dur=0.5):
    return ease((t - start) / dur)


def make_bg():
    im = Image.new("RGB", (W * SS, H * SS), BG)
    g = Image.new("RGB", im.size, (0, 0, 0))
    ImageDraw.Draw(g).ellipse([W * SS * 0.1, H * SS * 0.30, W * SS * 0.9, H * SS * 0.62], fill=(16, 30, 52))
    g = g.filter(ImageFilter.GaussianBlur(120 * SS))
    return ImageChops.add(im, g)


@lru_cache(maxsize=None)
def glow_mask(R):
    g = Image.radial_gradient("L").resize((2 * R, 2 * R), Image.BILINEAR)
    return g.point(lambda v: int(255 * max(0.0, 1 - v / 180.0) ** 2))


class Cv:
    def __init__(self, bg):
        self.im = bg.copy()
        self.d = ImageDraw.Draw(self.im)

    def P(self, pts):
        return [(x * SS, y * SS) for x, y in pts]

    def line(self, pts, col, a=1.0, w=2):
        if a <= 0: return
        self.d.line(self.P(pts), fill=lerp(col, a), width=max(1, int(w * SS)), joint="curve")

    def circle(self, cx, cy, r, col=None, fill=None, a=1.0, w=2):
        if a <= 0: return
        self.d.ellipse([(cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS],
                       outline=lerp(col, a) if col else None,
                       fill=lerp(fill, a) if fill else None, width=int(w * SS))

    def rrect(self, x0, y0, x1, y1, r, col=None, fill=None, a=1.0, w=2):
        if a <= 0: return
        self.d.rounded_rectangle([x0 * SS, y0 * SS, x1 * SS, y1 * SS], radius=r * SS,
                                 outline=lerp(col, a) if col else None,
                                 fill=lerp(fill, a) if fill else None, width=int(w * SS))

    def arc(self, x0, y0, x1, y1, s, e, col, a=1.0, w=2):
        if a <= 0: return
        self.d.arc([x0 * SS, y0 * SS, x1 * SS, y1 * SS], s, e, fill=lerp(col, a), width=int(w * SS))

    def text(self, x, y, s, size, kind, col, a=1.0, anchor="la"):
        if a <= 0 or not s: return
        self.d.text((x * SS, y * SS), s, font=FNT(kind, size), fill=lerp(col, a), anchor=anchor)

    def glow(self, cx, cy, r, col, a=1.0):
        if a <= 0: return
        R = int(r * 2.2 * SS)
        mask = glow_mask(R).point(lambda v: int(v * min(a, 1.0) * 0.55))
        self.im.paste(col, (int(cx * SS) - R, int(cy * SS) - R), mask)

    def arrow(self, x0, y0, x1, y1, col, a=1.0, w=2):
        self.line([(x0, y0), (x1, y1)], col, a, w)
        ang = math.atan2(y1 - y0, x1 - x0)
        for da in (2.6, -2.6):
            self.line([(x1, y1), (x1 + 9 * math.cos(ang + da), y1 + 9 * math.sin(ang + da))], col, a, w)

    def out(self):
        return self.im.resize((W, H), Image.BOX)


def draw_icon(cv, kind, cx, cy, col, a):
    if kind == "user":
        cv.circle(cx, cy - 12, 9, col, a=a, w=2)
        cv.arc(cx - 17, cy + 2, cx + 17, cy + 36, 180, 360, col, a, 2)
    elif kind == "phone":
        cv.rrect(cx - 14, cy - 26, cx + 14, cy + 26, 6, col, a=a, w=2)
        cv.line([(cx - 5, cy + 19), (cx + 5, cy + 19)], col, a, 2)
    elif kind == "server":
        for j in range(3):
            y = cy - 26 + j * 18
            cv.rrect(cx - 24, y, cx + 24, y + 14, 3, col, a=a, w=2)
            cv.circle(cx - 16, y + 7, 2, fill=col, a=a)
    elif kind == "db":
        for j in range(3):
            y = cy - 22 + j * 16
            cv.arc(cx - 22, y, cx + 22, y + 14, 0, 180, col, a, 2)
        cv.line([(cx - 22, cy - 15), (cx - 22, cy + 17)], col, a, 2)
        cv.line([(cx + 22, cy - 15), (cx + 22, cy + 17)], col, a, 2)
        cv.arc(cx - 22, cy - 22, cx + 22, cy - 8, 0, 360, col, a, 2)
    elif kind == "cloud":
        cv.circle(cx - 10, cy + 2, 12, col, a=a)
        cv.circle(cx + 6, cy - 6, 15, col, a=a)
        cv.circle(cx + 16, cy + 6, 10, col, a=a)
    elif kind == "bell":
        cv.arc(cx - 24, cy - 24, cx + 24, cy + 24, 180, 360, col, a, 2)
        cv.line([(cx - 28, cy), (cx + 28, cy)], col, a, 2)
        cv.circle(cx, cy - 27, 3, fill=col, a=a)
    else:
        cv.circle(cx, cy, 24, col, a=a, w=2)
        cv.text(cx, cy, "API" if kind == "api" else "</>", 15, "mono", col, a, "mm")


# ================= scene drawers =================
def d_hero(cv, sc, t, T):
    a0, a1, a2 = ap(t, 0.1), ap(t, 0.8), ap(t, 1.5)
    pulse = 1 + 0.04 * math.sin(t * 3)
    cv.glow(360, 430, 60, BLUE, a0)
    cv.circle(360, 430, 78 * pulse, BLUE, a=a0 * 0.35, w=2)
    cv.circle(360, 430, 62, BLUE, a=a0 * 0.8, w=2)
    cv.text(360, 430, str(sc.get("big", "")), 44, "bold", WHITE, a0, "mm")
    tags = (sc.get("tags") or [])[:2]
    if len(tags) == 2:
        for i, (word, c) in enumerate(tags):
            cv.text(310 if i == 0 else 410, 560, str(word).upper(), 15, "mono",
                    COL.get(c, BLUE), a1, "rm" if i == 0 else "lm")
        cv.text(360, 560, "·", 18, "mono", GRAY, a1, "mm")
    cv.text(360, 690, str(sc.get("title", "")).upper(), 34, "bold", WHITE, a2, "mm")
    cv.text(360, 735, str(sc.get("sub", "")), 18, "reg", GRAY, a2, "mm")


def d_flow(cv, sc, t, T):
    nodes, edges, back = sc["nodes"], sc["edges"], sc.get("back")
    n = len(nodes)
    S = n + (n - 1) + (1 if back else 0)
    st = lambda i: 0.3 + (T * 0.72) * i / S
    if sc.get("top"):
        a = ap(t, 0.1)
        cv.text(360, 190, str(sc["top"]).upper(), 17, "mono", BLUE, a, "mm")
        cv.line([(60, 225), (660, 225)], DGRAY, a, 1)
    top, bot = (380, 820) if n == 2 else (330, 900)
    ys = [top + (bot - top) * i / (n - 1) for i in range(n)]
    X = 150
    idx = 0
    for i, nd in enumerate(nodes):
        a = ap(t, st(idx)); idx += 1
        col = COL.get(nd.get("color", "white"), WHITE)
        if col == ORANGE:
            cv.glow(X, ys[i], 40, ORANGE, a)
        draw_icon(cv, nd.get("icon", "code"), X, ys[i], col, a)
        cv.text(215, ys[i] - 8, str(nd.get("label", "")).upper(), 26, "bold", col if col != BLUE else WHITE, a, "ls")
        cv.text(215, ys[i] + 26, str(nd.get("sub", "")), 17, "reg", GRAY, a, "ls")
        if i < n - 1:
            a2 = ap(t, st(idx)); idx += 1
            y0, y1 = ys[i] + 44, ys[i + 1] - 44
            cv.arrow(X, y0, X, y0 + (y1 - y0) * a2, DGRAY, 1, 2)
            cv.text(X + 22, (y0 + y1) / 2, edges[i], 16, "mono", ORANGE if i % 2 == 0 else BLUE, a2, "lm")
    if back:
        a = ap(t, st(idx))
        xr, xs = 625, 565
        yl, yf = ys[-1], ys[0] + 6
        cv.line([(xs, yl), (xr, yl), (xr, yf + (yl - yf) * (1 - a))], GREEN, 1, 2)
        if a > 0.98:
            cv.arrow(xr, yf + 14, xs, yf, GREEN, 1, 2)
        cv.text(xr - 18, (yl + yf) / 2, str(back), 16, "mono", GREEN, a, "rm")
    # travelling dot
    if t > st(S - 1) + 0.6:
        c = (t - st(S - 1) - 0.6) % (3.0 if back else 1.6)
        if c < 1.5 or not back:
            f = min(1.0, c / 1.4)
            y = ys[0] + 44 + (ys[-1] - ys[0] - 88) * f
            cv.glow(X, y, 8, ORANGE, 1); cv.circle(X, y, 4, fill=ORANGE)
        else:
            f = (c - 1.5) / 1.4
            yl, yf = ys[-1], ys[0] + 6
            if f < 0.2:
                x, y = 565 + 60 * f / 0.2, yl
            elif f < 0.85:
                x, y = 625, yl + (yf - yl) * (f - 0.2) / 0.65
            else:
                x, y = 625 - 60 * (f - 0.85) / 0.15, yf
            cv.glow(x, y, 8, GREEN, 1); cv.circle(x, y, 4, fill=GREEN)


def d_list(cv, sc, t, T):
    items = sc["items"]
    a = ap(t, 0.1)
    cv.text(360, 350, str(sc.get("head", "")).upper(), 15, "mono", GRAY, a, "mm")
    cv.text(360, 395, str(sc.get("title", "")).upper(), 28, "bold", WHITE, a, "mm")
    for i, it in enumerate(items):
        ai = ap(t, 0.5 + (T * 0.7) * i / len(items))
        y = 500 + i * 120
        cv.circle(95, y, 15, GREEN, a=ai, w=2)
        cv.line([(88, y), (93, y + 6), (103, y - 6)], GREEN, ai, 2)
        cv.text(135, y - 8, str(it.get("name", "")), 26, "bold", WHITE, ai, "ls")
        cv.text(135, y + 26, str(it.get("sub", "")), 16, "reg", GRAY, ai, "ls")
        if i < len(items) - 1:
            cv.line([(60, y + 58), (660, y + 58)], DGRAY, ai * 0.8, 1)


def d_outro(cv, sc, t, T):
    a0, a1 = ap(t, 0.1), ap(t, 0.7)
    pulse = 1 + 0.05 * math.sin(t * 3)
    cv.glow(360, 470, 70, ORANGE, a0 * 0.8)
    cv.circle(360, 470, 92 * pulse, ORANGE, a=a0 * 0.25, w=2)
    cv.circle(360, 470, 70, ORANGE, a=a0 * 0.8, w=2)
    cv.text(360, 470, "</>", 40, "mono", ORANGE, a0, "mm")
    cv.text(360, 690, HANDLE, 42, "bold", WHITE, a1, "mm")
    cv.text(360, 750, TAGLINE, 15, "mono", BLUE, a1, "mm")
    cv.text(360, 810, CTA, 18, "reg", GRAY, ap(t, 1.2), "mm")


DRAW = {"hero": d_hero, "flow": d_flow, "list": d_list, "outro": d_outro}


def draw_chrome(cv, si, n, prog, section):
    cv.circle(30, 34, 4, fill=BLUE)
    cv.text(44, 34, CHANNEL, 15, "reg", WHITE, 0.85, "lm")
    cv.text(W - 30, 34, CATEGORY, 13, "mono", GRAY, 1, "rm")
    cv.line([(30, 62), (W - 30, 62)], DGRAY, 1, 1)
    cv.line([(30, 62), (30 + (W - 60) * prog, 62)], BLUE, 1, 3)
    cv.text(30, 84, f"{si + 1:02d} / {n:02d}  ·  {section}", 14, "mono", GRAY, 1, "lm")


def wrap(kind, size, text, maxw):
    f = FNT(kind, size)
    lines, cur = [], ""
    for w in text.split():
        tt = (cur + " " + w).strip()
        if f.getlength(tt) <= maxw * SS or not cur:
            cur = tt
        else:
            lines.append(cur); cur = w
    if cur: lines.append(cur)
    return lines


def draw_caption(cv, text):
    lines = wrap("reg", 28, text, W - 90)
    y = 1170 - (len(lines) - 1) * 20
    for ln in lines:
        cv.text(360, y, ln, 28, "reg", WHITE, 1, "mm")
        y += 40


# ================= audio / video =================
async def _tts(text, out):
    await edge_tts.Communicate(text, VOICE, rate="+8%").save(out)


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


def build_video(scenes):
    os.makedirs("work", exist_ok=True)
    PAD, wavs, timeline = 0.3, [], []   # timeline: (scene_idx, beat_idx, start, end)
    clock = 0.0
    for si, sc in enumerate(scenes):
        sc["start"] = clock
        for bi, b in enumerate(sc["beats"]):
            mp3, wav = f"work/s{si}_{bi}.mp3", f"work/s{si}_{bi}.wav"
            tts(b["say"], mp3)
            sh(["ffmpeg", "-y", "-i", mp3, "-ar", "44100", "-ac", "2", "-af", f"apad=pad_dur={PAD}", wav])
            d = dur(wav)
            wavs.append(wav)
            timeline.append((si, bi, clock, clock + d))
            clock += d
        sc["end"] = clock
    total = clock
    with open("work/audio.txt", "w") as f:
        for w in wavs:
            f.write(f"file '{os.path.basename(w)}'\n")
    sh(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "work/audio.txt", "-c", "copy", "work/voice.wav"])

    bg = make_bg()
    n = len(scenes)
    out_name = "final.mp4"
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
         "-i", "-", "-i", "work/voice.wav", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", out_name],
        stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    frames = int(total * FPS) + 1
    for fi in range(frames):
        now = fi / FPS
        si = next((s for s in range(n) if scenes[s]["start"] <= now < scenes[s]["end"]), n - 1)
        sc = scenes[si]
        T = sc["end"] - sc["start"]
        t = min(now - sc["start"], T)
        beat = next((b for (s, b, a, e) in timeline if s == si and a <= now < e), len(sc["beats"]) - 1)
        cv = Cv(bg)
        draw_chrome(cv, si, n, (si + t / T) / n, sc["section"])
        DRAW[sc["type"]](cv, sc, t, T)
        draw_caption(cv, sc["beats"][beat]["caption"])
        ff.stdin.write(cv.out().tobytes())
    ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError("ffmpeg encode failed")
    return out_name


# ================= YouTube =================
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
                        "tags": ["coding", "programming", "beginners", "shorts"], "categoryId": "27"},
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
        data=body, timeout=900)
    print("YouTube:", r.status_code, r.text[:300])
    if r.status_code != 200:
        raise RuntimeError("YouTube upload failed")


def main():
    posted = load_posted()
    topic = pick_topic(posted)
    if not topic:
        raise SystemExit("Sabai topic sakiyo. topics.txt ma naya topic thapnu.")
    print("Topic:", topic)
    data = make_script(topic)
    if not data:
        raise SystemExit("Gemini le script banauna sakena (upar ko status/body herne)")
    video = build_video(data["scenes"])
    upload(video, data.get("title") or topic, f"{topic}\n\n#coding #programming #beginners #shorts")
    if not os.environ.get("TOPIC", "").strip():
        posted.append(topic)
        json.dump(posted[-300:], open("posted.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
