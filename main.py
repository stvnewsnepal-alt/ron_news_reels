import os, re, io, json, glob, math, bisect, base64, asyncio, subprocess
import xml.etree.ElementTree as ET
from functools import lru_cache
import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageFilter, ImageChops, features
from gemini_helper import gemini_json

# ================= settings =================
CHANNEL = os.environ.get("CHANNEL_NAME", "Ron News Nepal")
PRIVACY = os.environ.get("UPLOAD_PRIVACY", "private") or "private"
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
TTS_VOICE = os.environ.get("TTS_VOICE", "Orus").strip() or "Orus"      # Gemini voice
EDGE_VOICE = os.environ.get("EDGE_VOICE", "ne-NP-HemkalaNeural").strip() or "ne-NP-HemkalaNeural"
FEEDS = ["https://www.onlinekhabar.com/feed", "https://www.setopati.com/feed"]
UA = {"User-Agent": "Mozilla/5.0"}

W, H, SS, FPS = 720, 1280, 2, 30
BG = (6, 10, 22)
WHITE, GRAY, DIM = (240, 243, 250), (130, 142, 165), (74, 82, 112)
PURPLE, PURPLE_DIM = (122, 130, 255), (60, 66, 130)
ORANGE, GREEN, BLUE, DGRAY = (245, 166, 35), (56, 200, 110), (64, 168, 240), (52, 66, 90)
BX, BY, BW, BH = 40, 230, 640, 530


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-1500:])
        raise RuntimeError("ffmpeg/ffprobe failed")
    return r.stdout


def dur(path):
    return float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                     "-of", "csv=p=0", path]).strip())


# ================= news =================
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
            return {"title": title, "desc": desc[:1200], "link": link}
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


# ================= script (Gemini) =================
def make_script(news, has_photo):
    prompt = f"""तिमी नेपाली समाचारको YouTube Shorts स्क्रिप्ट लेखक हौ। तल दिइएको समाचारमा मात्र आधारित भएर
शुद्ध औपचारिक नेपालीमा करिब ६० सेकेन्डको भिडियो स्क्रिप्ट लेख।

केवल JSON फर्काऊ:
{{"title": "YouTube शीर्षक (नेपाली, ६० अक्षर भित्र)",
  "thumb": {{"l1": "थम्बनेलको पहिलो पङ्क्ति (३-४ शब्द)", "l2": "दोस्रो पङ्क्ति, जोड दिने शब्द (२-३ शब्द)"}},
  "scenes": [{{"heading": "", "accent": "", "say": "", "keys": [], "visual": {{}}}}]}}

नियम:
- ७ वटा दृश्य। सबै "say" जोड्दा १३०-१५० शब्द। प्रत्येक "say" १-२ वाक्य (२२ शब्द भित्र), तथ्य मात्र, अनुमान नगर्ने।
- पहिलो दृश्यले मुख्य कुरा भन्ने, अन्तिम दृश्यमा सारांश।
- "heading": २-३ शब्दको छोटो शीर्षक, "accent": heading को एउटा शब्द।
- "keys": "say" मा भएका १-३ मुख्य शब्द (हुबहु उही रूपमा)।
- "visual" यीमध्ये एक:
  {{"type":"photo"}}  (समाचारको फोटो; {"यो उपलब्ध छ" if has_photo else "यो प्रयोग नगर्ने"})
  {{"type":"card","header":"छोटो नाम","rows":[["लेबल","मान"], ...]}}  (बढीमा ३ पङ्क्ति, समाचारमा भएका तथ्य मात्र)
  {{"type":"stat","big":"मुख्य सङ्ख्या वा शब्द","label":"के को सङ्ख्या"}}
  {{"type":"flow","nodes":[{{"label":"","sub":"","icon":"user|phone|server|db|cloud|bell|code|building"}}],"edges":["छोटो लेबल"]}} (२-३ node, edges = node-१ वटा)
- कम्तीमा २ दृश्यमा card वा stat राख। समाचारमा नभएको कुरा कहिल्यै नलेख्ने।

समाचार शीर्षक: {news['title']}
विवरण: {news['desc']}"""
    data = gemini_json(prompt)
    if not data or not data.get("scenes"):
        return None
    scenes = []
    for sc in data["scenes"]:
        say = str(sc.get("say") or "").strip()
        v = sc.get("visual") or {}
        t = v.get("type")
        if not say:
            continue
        if t == "photo" and not has_photo:
            t = None
        if t == "card" and not v.get("rows"):
            t = None
        if t == "stat" and not v.get("big"):
            t = None
        if t == "flow":
            nodes = (v.get("nodes") or [])[:3]
            if len(nodes) < 2:
                t = None
            else:
                edges = list(v.get("edges") or [])[:len(nodes) - 1]
                edges += [""] * (len(nodes) - 1 - len(edges))
                v["nodes"], v["edges"] = nodes, edges
        if t not in ("photo", "card", "stat", "flow"):
            t = "photo" if has_photo else "stat"
            v = {"type": t, "big": sc.get("heading") or "समाचार", "label": ""}
        v["type"] = t
        sc["visual"], sc["say"] = v, say
        scenes.append(sc)
    if len(scenes) < 3:
        return None
    data["scenes"] = scenes
    return data


# ================= voice =================
def _find_tts_models():
    names = []
    env = os.environ.get("GEMINI_TTS_MODEL", "").strip()
    if env:
        names.append(env)
    try:
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200",
                         headers={"x-goog-api-key": GEMINI_KEY}, timeout=30)
        found = [m["name"].split("/")[-1] for m in r.json().get("models", [])]
        found = sorted([n for n in found if "tts" in n], reverse=True)
        found.sort(key=lambda n: ("lite" in n))
        names += [n for n in found if n not in names]
    except Exception as e:
        print("model list error", e)
    return names


def gemini_tts(text, out_wav):
    """Ek call ma pura narration. Safal bhayo bhane True."""
    if not GEMINI_KEY:
        return False
    prompt = ("Read the following in a clear, confident, natural Nepali news-presenter voice, "
              "at a brisk but pleasant pace, with short natural pauses between sentences:\n\n" + text)
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": TTS_VOICE}}}}}
    for model in _find_tts_models():
        for i in range(2):
            try:
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key": GEMINI_KEY, "Content-Type": "application/json"},
                    json=body, timeout=300)
                data = r.json()
            except Exception as e:
                print(f"[tts {model}] exception", e)
                continue
            try:
                part = data["candidates"][0]["content"]["parts"][0]["inlineData"]
                raw = base64.b64decode(part["data"])
                mime = part.get("mimeType", "")
                if raw[:4] == b"RIFF":
                    open("work/tts_raw.wav", "wb").write(raw)
                    sh(["ffmpeg", "-y", "-i", "work/tts_raw.wav", "-ar", "44100", "-ac", "2", out_wav])
                else:
                    m = re.search(r"rate=(\d+)", mime)
                    rate = m.group(1) if m else "24000"
                    open("work/tts_raw.pcm", "wb").write(raw)
                    sh(["ffmpeg", "-y", "-f", "s16le", "-ar", rate, "-ac", "1", "-i", "work/tts_raw.pcm",
                        "-ar", "44100", "-ac", "2", out_wav])
                print(f"Gemini TTS ok: {model} / {TTS_VOICE}")
                return True
            except Exception:
                print(f"[tts {model}] status={r.status_code} body={str(data)[:300]}")
                if r.status_code in (404, 400, 403):
                    break
                if r.status_code == 429 and "day" in str(data).lower():
                    break
                import time; time.sleep(15 * (i + 1))
    return False


def edge_voice(scenes):
    import edge_tts
    wavs, bounds, clock = [], [0.0], 0.0
    for i, sc in enumerate(scenes):
        mp3, wav = f"work/e{i}.mp3", f"work/e{i}.wav"
        for k in range(3):
            try:
                asyncio.run(edge_tts.Communicate(sc["say"], EDGE_VOICE, rate="+8%").save(mp3))
                if os.path.getsize(mp3) > 1000:
                    break
            except Exception as e:
                print("edge retry", k, e)
        sh(["ffmpeg", "-y", "-i", mp3, "-ar", "44100", "-ac", "2", "-af", "apad=pad_dur=0.3", wav])
        clock += dur(wav)
        bounds.append(clock)
        wavs.append(wav)
    with open("work/e_list.txt", "w") as f:
        for w in wavs:
            f.write(f"file '{os.path.basename(w)}'\n")
    sh(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "work/e_list.txt", "-c", "copy", "work/voice.wav"])
    return "work/voice.wav", bounds


def find_silences(wav):
    r = subprocess.run(["ffmpeg", "-i", wav, "-af", "silencedetect=noise=-32dB:d=0.18", "-f", "null", "-"],
                       capture_output=True, text=True)
    ends = re.findall(r"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)", r.stderr)
    return [(float(e) - float(d), float(e)) for e, d in ends]


def align(wav, texts):
    total = dur(wav)
    sil = find_silences(wav)
    lead = sil[0][1] if sil and sil[0][0] < 0.05 else 0.0
    tail = sil[-1][0] if sil and sil[-1][1] >= total - 0.05 else total
    chars = [max(1, len(re.sub(r"\s", "", t))) for t in texts]
    acc, cum = 0, []
    for c in chars:
        acc += c
        cum.append(acc)
    inner = [s for s in sil if s[0] > lead + 0.1 and s[1] < tail - 0.1]
    bounds = [0.0]
    for i in range(len(texts) - 1):
        est = lead + (tail - lead) * cum[i] / acc
        cands = [s for s in inner
                 if abs((s[0] + s[1]) / 2 - est) <= 1.6 and (s[0] + s[1]) / 2 > bounds[-1] + 1.2]
        b = (lambda s: (s[0] + s[1]) / 2)(max(cands, key=lambda s: s[1] - s[0])) if cands else est
        bounds.append(max(b, bounds[-1] + 1.0))
    bounds.append(max(total, bounds[-1] + 1.0))
    return bounds


def make_voice(scenes):
    os.makedirs("work", exist_ok=True)
    text = " ".join(sc["say"] for sc in scenes)
    if gemini_tts(text, "work/g.wav"):
        sh(["ffmpeg", "-y", "-i", "work/g.wav", "-af", "apad=pad_dur=0.7", "work/voice.wav"])
        return "work/voice.wav", align("work/voice.wav", [sc["say"] for sc in scenes])
    print("Gemini TTS bhayena, edge-tts use garchhu:", EDGE_VOICE)
    return edge_voice(scenes)


# ================= drawing toolkit =================
@lru_cache(maxsize=None)
def font_file(bold):
    pats = (["NotoSansDevanagari-Bold.ttf", "NotoSansDevanagari-SemiBold.ttf"] if bold else []) + \
           ["NotoSansDevanagari-Regular.ttf", "NotoSansDevanagari*.ttf",
            "FreeSansBold.ttf" if bold else "FreeSans.ttf", "FreeSans.ttf", "*Devanagari*.ttf"]
    for p in pats:
        hit = sorted(glob.glob(f"/usr/share/fonts/**/{p}", recursive=True))
        if hit:
            return hit[0]
    raise RuntimeError("Devanagari font bhetiyena (fonts-noto-core install garnu)")


@lru_cache(maxsize=None)
def FNT(size, bold=True):
    f = ImageFont.truetype(font_file(bold), int(size * SS))
    if bold and "[" in font_file(bold):
        try:
            f.set_variation_by_name("Bold")
        except Exception:
            pass
    return f


def lerp(c, a):
    return tuple(int(BG[i] + (c[i] - BG[i]) * a) for i in range(3))


def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def ap(t, start, dur_=0.5):
    return ease((t - start) / dur_)


def clean(w):
    return re.sub(r"[^\w]", "", w, flags=re.UNICODE)


@lru_cache(maxsize=None)
def glow_mask(R):
    g = Image.radial_gradient("L").resize((2 * R, 2 * R), Image.BILINEAR)
    return g.point(lambda v: int(255 * max(0.0, 1 - v / 180.0) ** 2))


def make_bg():
    im = Image.new("RGB", (W * SS, H * SS), BG)
    g = Image.new("RGB", im.size, (0, 0, 0))
    ImageDraw.Draw(g).ellipse([W * SS * 0.1, H * SS * 0.30, W * SS * 0.9, H * SS * 0.62], fill=(18, 30, 62))
    return ImageChops.add(im, g.filter(ImageFilter.GaussianBlur(120 * SS)))


class Cv:
    def __init__(self, bg):
        self.im = bg.copy()
        self.d = ImageDraw.Draw(self.im)

    def P(self, pts):
        return [(x * SS, y * SS) for x, y in pts]

    def line(self, pts, col, a=1.0, w=2):
        if a > 0:
            self.d.line(self.P(pts), fill=lerp(col, a), width=max(1, int(w * SS)), joint="curve")

    def circle(self, cx, cy, r, col=None, fill=None, a=1.0, w=2):
        if a > 0:
            self.d.ellipse([(cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS],
                           outline=lerp(col, a) if col else None,
                           fill=lerp(fill, a) if fill else None, width=int(w * SS))

    def rrect(self, x0, y0, x1, y1, r, col=None, fill=None, a=1.0, w=2):
        if a > 0:
            self.d.rounded_rectangle([x0 * SS, y0 * SS, x1 * SS, y1 * SS], radius=r * SS,
                                     outline=lerp(col, a) if col else None,
                                     fill=lerp(fill, a) if fill else None, width=int(w * SS))

    def arc(self, x0, y0, x1, y1, s, e, col, a=1.0, w=2):
        if a > 0:
            self.d.arc([x0 * SS, y0 * SS, x1 * SS, y1 * SS], s, e, fill=lerp(col, a), width=int(w * SS))

    def text(self, x, y, s, size, col, a=1.0, anchor="lm", bold=True):
        if a > 0 and s:
            self.d.text((x * SS, y * SS), s, font=FNT(size, bold), fill=lerp(col, a), anchor=anchor)

    def glow(self, cx, cy, r, col, a=1.0):
        if a > 0:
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


def wrap_text(text, size, maxw, bold=True):
    f = FNT(size, bold)
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if f.getlength(t) <= maxw * SS or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def draw_icon(cv, kind, cx, cy, col, a):
    if kind == "user":
        cv.circle(cx, cy - 12, 9, col, a=a); cv.arc(cx - 17, cy + 2, cx + 17, cy + 36, 180, 360, col, a)
    elif kind == "phone":
        cv.rrect(cx - 14, cy - 26, cx + 14, cy + 26, 6, col, a=a); cv.line([(cx - 5, cy + 19), (cx + 5, cy + 19)], col, a)
    elif kind == "server":
        for j in range(3):
            y = cy - 26 + j * 18
            cv.rrect(cx - 24, y, cx + 24, y + 14, 3, col, a=a); cv.circle(cx - 16, y + 7, 2, fill=col, a=a)
    elif kind == "db":
        for j in range(3):
            cv.arc(cx - 22, cy - 22 + j * 16, cx + 22, cy - 8 + j * 16, 0, 180, col, a)
        cv.line([(cx - 22, cy - 15), (cx - 22, cy + 17)], col, a); cv.line([(cx + 22, cy - 15), (cx + 22, cy + 17)], col, a)
        cv.arc(cx - 22, cy - 22, cx + 22, cy - 8, 0, 360, col, a)
    elif kind == "cloud":
        cv.circle(cx - 10, cy + 2, 12, col, a=a); cv.circle(cx + 6, cy - 6, 15, col, a=a); cv.circle(cx + 16, cy + 6, 10, col, a=a)
    elif kind == "bell":
        cv.arc(cx - 24, cy - 24, cx + 24, cy + 24, 180, 360, col, a); cv.line([(cx - 28, cy), (cx + 28, cy)], col, a)
    elif kind == "building":
        cv.rrect(cx - 20, cy - 28, cx + 20, cy + 28, 3, col, a=a)
        for r_ in range(3):
            for c_ in range(2):
                cv.rrect(cx - 12 + c_ * 16, cy - 20 + r_ * 16, cx - 6 + c_ * 16, cy - 14 + r_ * 16, 1, col, a=a, w=1)
    else:
        cv.circle(cx, cy, 24, col, a=a)
        cv.text(cx, cy, "</>", 14, col, a, "mm")


# ================= visuals =================
class Photo:
    def __init__(self, path):
        im = Image.open(path).convert("RGB")
        w, h = im.size
        sc = max(BW * SS * 1.3 / w, BH * SS * 1.3 / h)
        self.base = im.resize((int(w * sc), int(h * sc)), Image.LANCZOS)
        self.mask = Image.new("L", (BW * SS, BH * SS), 0)
        ImageDraw.Draw(self.mask).rounded_rectangle([0, 0, BW * SS - 1, BH * SS - 1], radius=28 * SS, fill=255)

    def draw(self, cv, p, idx, a):
        bw, bh = self.base.size
        z = 1.0 + 0.14 * p
        cw, ch = BW * SS * 1.3 / z, BH * SS * 1.3 / z
        ax = [0.5, 0.25, 0.75, 0.5, 0.4][idx % 5]
        ay = [0.5, 0.4, 0.4, 0.3, 0.7][idx % 5]
        l, t = (bw - cw) * ax, (bh - ch) * ay
        view = self.base.crop((int(l), int(t), int(l + cw), int(t + ch))).resize((BW * SS, BH * SS), Image.BILINEAR)
        if a < 1:
            view = Image.blend(Image.new("RGB", view.size, BG), view, a)
        cv.im.paste(view, (BX * SS, BY * SS), self.mask)
        cv.rrect(BX, BY, BX + BW - 1, BY + BH - 1, 28, (70, 76, 130), a=a, w=2)


def v_card(cv, v, t, T):
    rows = [[str(a), str(b)] for a, b in (v.get("rows") or [])[:3]]
    head = str(v.get("header") or "")
    cw = 600
    x0 = (W - cw) // 2
    items, h = [], 70
    for lab, val in rows:
        vl = wrap_text(val, 38, cw - 80)[:3]
        items.append((lab, vl))
        h += 38 + len(vl) * 60 + 34
    y0 = BY + (BH - h) // 2
    a0 = ap(t, 0.1)
    cv.rrect(x0, y0, x0 + cw, y0 + h, 22, fill=(242, 243, 247), a=a0)
    for i in range(3):
        cv.circle(x0 + 30 + i * 24, y0 + 30, 6, fill=[(255, 95, 86), (255, 189, 46), (39, 201, 63)][i], a=a0)
    cv.text(x0 + 110, y0 + 30, head, 22, (110, 115, 135), a0, "lm", bold=False)
    y = y0 + 70
    for i, (lab, vl) in enumerate(items):
        ai = ap(t, 0.4 + 0.5 * i)
        cv.d.text(((x0 + 40) * SS, (y + 16) * SS), lab, font=FNT(24, False),
                  fill=tuple(int(242 + (c - 242) * ai) for c in (120, 125, 145)), anchor="lm")
        y += 38
        for ln in vl:
            cv.d.text(((x0 + 40) * SS, (y + 26) * SS), ln, font=FNT(38, True),
                      fill=tuple(int(242 + (c - 242) * ai) for c in (20, 24, 40)), anchor="lm")
            y += 60
        y += 14
        cv.d.line([((x0 + 40) * SS, y * SS), ((x0 + cw - 40) * SS, y * SS)], fill=(222, 224, 232), width=2 * SS)
        y += 20


def v_stat(cv, v, t, T):
    a0, a1 = ap(t, 0.1), ap(t, 0.6)
    pulse = 1 + 0.04 * math.sin(t * 3)
    cv.glow(360, 430, 100, PURPLE, a0)
    cv.circle(360, 430, 130 * pulse, PURPLE, a=a0 * 0.3, w=2)
    cv.circle(360, 430, 110, PURPLE, a=a0 * 0.8, w=2)
    big = str(v.get("big", ""))
    size = 76
    while FNT(size, True).getlength(big) > 190 * SS and size > 30:
        size -= 4
    cv.text(360, 430, big, size, WHITE, a0, "mm")
    for i, ln in enumerate(wrap_text(str(v.get("label", "")), 30, 560)[:2]):
        cv.text(360, 620 + i * 48, ln, 30, GRAY, a1, "mm", bold=False)


def v_flow(cv, v, t, T):
    nodes, edges = v["nodes"], v["edges"]
    n = len(nodes)
    S = 2 * n - 1
    st = lambda i: 0.3 + (T * 0.7) * i / S
    top, bot = (350, 700) if n == 2 else (310, 760)
    ys = [top + (bot - top) * i / (n - 1) for i in range(n)]
    X = 140
    idx = 0
    for i, nd in enumerate(nodes):
        a = ap(t, st(idx)); idx += 1
        col = ORANGE if i == n - 1 else WHITE
        draw_icon(cv, nd.get("icon", "code"), X, ys[i], col, a)
        cv.text(205, ys[i] - 12, str(nd.get("label", "")), 30, col, a, "lm")
        cv.text(205, ys[i] + 24, str(nd.get("sub", "")), 20, GRAY, a, "lm", bold=False)
        if i < n - 1:
            a2 = ap(t, st(idx)); idx += 1
            y0, y1 = ys[i] + 44, ys[i + 1] - 44
            cv.arrow(X, y0, X, y0 + (y1 - y0) * a2, DGRAY, 1, 2)
            cv.text(X + 22, (y0 + y1) / 2, edges[i], 20, ORANGE if i % 2 == 0 else BLUE, a2, "lm")
    if t > st(S - 1) + 0.6:
        f = ((t - st(S - 1) - 0.6) % 1.6) / 1.4
        y = ys[0] + 44 + (ys[-1] - ys[0] - 88) * min(f, 1.0)
        cv.glow(X, y, 8, ORANGE, 1); cv.circle(X, y, 4, fill=ORANGE)


# ================= frame composition =================
def draw_title(cv, heading, accent, t):
    words = heading.split() or [""]
    size = 60
    while True:
        f = FNT(size, True)
        sp = f.getlength(" ") / SS
        tw = sum(f.getlength(w) / SS for w in words) + sp * (len(words) - 1)
        if tw <= W - 70 or size <= 34:
            break
        size -= 4
    idx = next((i for i, w in enumerate(words) if clean(w) == clean(accent)), len(words) - 1)
    x = (W - tw) / 2
    for i, w in enumerate(words):
        a = ap(t, 0.05 + 0.12 * i, 0.35)
        cv.text(x, 120 + (1 - a) * 16, w, size, PURPLE if i == idx else WHITE, a, "lm")
        x += f.getlength(w) / SS + sp


def layout_caption(text):
    f = FNT(40, True)
    sp = f.getlength(" ")
    lines, cur, cw_ = [], [], 0
    for w in text.split():
        wl = f.getlength(w)
        add = wl if not cur else sp + wl
        if cur and cw_ + add > (W - 100) * SS:
            lines.append((cur, cw_)); cur, cw_ = [w], wl
        else:
            cur.append(w); cw_ += add
    if cur:
        lines.append((cur, cw_))
    lh = 72
    top = 965 - (len(lines) - 1) * lh / 2
    pos = []
    for li, (ws, tw) in enumerate(lines):
        x, y = (W * SS - tw) / 2 / SS, top + li * lh
        for w in ws:
            pos.append((w, x, y))
            x += (f.getlength(w) + sp) / SS
    return pos


def draw_caption(cv, pos, keys, k):
    for i, (w, x, y) in enumerate(pos):
        key = clean(w) in keys
        col = (PURPLE if key else WHITE) if i <= k else (PURPLE_DIM if key else DIM)
        cv.text(x, y, w, 40, col, 1, "lm")


def build_video(scenes, photo_path, voice, bounds):
    bg = make_bg()
    photo = Photo(photo_path) if photo_path else None
    n = len(scenes)
    for i, sc in enumerate(scenes):
        sc["pos"] = layout_caption(sc["say"])
        sc["keysset"] = {clean(w) for k in (sc.get("keys") or []) for w in str(k).split()}
        sc["wts"] = [len(clean(w)) + 1 for w, _, _ in sc["pos"]]
    total = bounds[-1]
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-i", voice, "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "160k", "-shortest", "final.mp4"],
        stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    for fi in range(int(total * FPS)):
        now = fi / FPS
        si = min(bisect.bisect_right(bounds, now) - 1, n - 1)
        sc = scenes[si]
        s0, s1 = bounds[si], bounds[si + 1]
        T, t = s1 - s0, now - s0
        cv = Cv(bg)
        draw_title(cv, sc.get("heading") or "", sc.get("accent") or "", t)
        v = sc["visual"]
        if v["type"] == "photo":
            photo.draw(cv, min(t / T, 1.0), si, ap(t, 0.0, 0.3))
        elif v["type"] == "card":
            v_card(cv, v, t, T)
        elif v["type"] == "stat":
            v_stat(cv, v, t, T)
        else:
            v_flow(cv, v, t, T)
        sp = max(T - (0.35 if si < n - 1 else 0.6), 0.5)
        p = min(max(t / sp, 0.0), 0.999)
        acc, tot, k = 0.0, sum(sc["wts"]), 0
        for j, wt in enumerate(sc["wts"]):
            acc += wt / tot
            if p < acc:
                k = j
                break
            k = j
        draw_caption(cv, sc["pos"], sc["keysset"], k)
        cv.text(W / 2, 1235, CHANNEL, 22, (62, 70, 104), 1, "mm", bold=False)
        ff.stdin.write(cv.out().tobytes())
    ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError("ffmpeg encode failed")
    return "final.mp4"


# ================= thumbnail =================
def make_thumb(photo_path, l1, l2, out="thumb.jpg"):
    TW, TH = 1280, 720
    if photo_path:
        img = ImageOps.fit(Image.open(photo_path).convert("RGB"), (TW, TH), method=Image.LANCZOS)
    else:
        img = Image.new("RGB", (TW, TH), (14, 20, 48))
    grad = Image.linear_gradient("L").rotate(90).resize((TW, TH))      # left dark -> right light
    grad = grad.point(lambda v: int(230 - v * 0.62))
    img = Image.composite(Image.new("RGB", (TW, TH), (4, 6, 16)), img, grad)
    d = ImageDraw.Draw(img)

    def F2(sz):
        f = ImageFont.truetype(font_file(True), sz)
        if "[" in font_file(True):
            try: f.set_variation_by_name("Bold")
            except Exception: pass
        return f
    d.rounded_rectangle([50, 50, 270, 120], radius=14, fill=(210, 22, 44))
    d.text((160, 85), "ताजा खबर", font=F2(38), fill="white", anchor="mm")
    size = 104
    def lines_for(text, sz):
        f = F2(sz); out_, cur = [], ""
        for w in text.split():
            t_ = (cur + " " + w).strip()
            if f.getlength(t_) <= 780 or not cur: cur = t_
            else: out_.append(cur); cur = w
        if cur: out_.append(cur)
        return out_
    while size > 52 and (len(lines_for(l1, size)) + len(lines_for(l2, size))) * size * 1.35 > 500:
        size -= 6
    y = 170
    for ln in lines_for(l1, size):
        d.text((54, y), ln, font=F2(size), fill=(255, 255, 255), anchor="lt",
               stroke_width=3, stroke_fill=(0, 0, 0)); y += int(size * 1.35)
    for ln in lines_for(l2, size):
        d.text((54, y), ln, font=F2(size), fill=(255, 214, 10), anchor="lt",
               stroke_width=3, stroke_fill=(0, 0, 0)); y += int(size * 1.35)
    d.text((54, TH - 50), CHANNEL, font=F2(34), fill=(235, 235, 245), anchor="lm")
    q = 90
    img.save(out, "JPEG", quality=q)
    while os.path.getsize(out) > 1_900_000 and q > 50:
        q -= 10
        img.save(out, "JPEG", quality=q)
    return out


# ================= YouTube =================
def yt_token():
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"}, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"YouTube token error: {r.text}")
    return r.json()["access_token"]


def upload(path, title, desc):
    meta = {"snippet": {"title": (title + " #Shorts")[:95], "description": desc,
                        "tags": ["Nepal", "Nepali News", "Shorts"], "categoryId": "25"},
            "status": {"privacyStatus": PRIVACY, "selfDeclaredMadeForKids": False}}
    B = "xxBOUNDARYxx"
    body = (f"--{B}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
            f"{json.dumps(meta, ensure_ascii=False)}\r\n--{B}\r\nContent-Type: video/mp4\r\n\r\n").encode("utf-8") \
        + open(path, "rb").read() + f"\r\n--{B}--".encode()
    tok = yt_token()
    r = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=multipart&part=snippet,status",
        headers={"Authorization": f"Bearer {tok}", "Content-Type": f"multipart/related; boundary={B}"},
        data=body, timeout=900)
    print("YouTube:", r.status_code, r.text[:300])
    if r.status_code != 200:
        raise RuntimeError("YouTube upload failed")
    return r.json()["id"], tok


def set_thumbnail(video_id, tok, path):
    try:
        r = requests.post(
            f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={video_id}&uploadType=media",
            headers={"Authorization": f"Bearer {tok}", "Content-Type": "image/jpeg"},
            data=open(path, "rb").read(), timeout=120)
        print("Thumbnail:", r.status_code, r.text[:300])
    except Exception as e:
        print("Thumbnail error:", e)


def main():
    print("raqm:", features.check("raqm"))
    os.makedirs("work", exist_ok=True)
    posted = load_posted()
    news = pick_news(posted)
    if not news:
        raise SystemExit("Naya samachar bhetiyena")
    print("News:", news["title"])
    photo = get_image(news["link"], "work/photo.jpg")
    data = make_script(news, bool(photo))
    if not data:
        raise SystemExit("Gemini le script banauna sakena (upar ko status/body herne)")
    voice, bounds = make_voice(data["scenes"])
    video = build_video(data["scenes"], photo, voice, bounds)
    th = data.get("thumb") or {}
    thumb = make_thumb(photo, str(th.get("l1") or news["title"]), str(th.get("l2") or ""))
    vid, tok = upload(video, data.get("title") or news["title"], news["title"] + "\n\n" + news["link"])
    set_thumbnail(vid, tok, thumb)
    posted.append(news["link"])
    json.dump(posted[-300:], open("posted.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
