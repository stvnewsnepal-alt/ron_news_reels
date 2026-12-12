import os, re, io, json, glob, math, bisect, base64, asyncio, subprocess, wave, random
from array import array
from functools import lru_cache
import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageFilter, ImageChops, features
from gemini_helper import gemini_json

# ================= settings =================
CHANNEL = os.environ.get("CHANNEL_NAME", "HealthCare+")
HANDLE = os.environ.get("HANDLE", "")
TAGLINE = os.environ.get("TAGLINE", "SIMPLE HEALTH EXPLAINERS")
CTA = os.environ.get("CTA", "")
PRIVACY = os.environ.get("UPLOAD_PRIVACY", "private") or "private"
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
TTS_VOICE = os.environ.get("TTS_VOICE", "Kore").strip() or "Kore"      # Gemini voice
EDGE_VOICE = os.environ.get("EDGE_VOICE", "ne-NP-HemkalaNeural").strip() or "ne-NP-HemkalaNeural"

W, H, SS, FPS = 720, 900, 3, 30        # logical 720x900, render x3, output 1080x1350
OUT_W, OUT_H = 1080, 1350
BG = (6, 10, 22)
WHITE, GRAY, DIM = (240, 243, 250), (130, 142, 165), (74, 82, 112)
PURPLE, PURPLE_DIM = (122, 130, 255), (60, 66, 130)
ORANGE, GREEN, BLUE, DGRAY = (245, 166, 35), (56, 200, 110), (64, 168, 240), (52, 66, 90)
RED, PINK, LBLUE, GOLD = (236, 72, 96), (244, 143, 177), (110, 190, 255), (255, 200, 60)
GREEN2, ORANGE2, WHITE2 = (70, 200, 120), (245, 150, 60), (245, 247, 252)
TRANS = 0.5          # transition seconds
BX, BY, BW, BH = 40, 150, 640, 460   # visual box (final layout)
CLIP_FPS, CLIP_W, CLIP_H = 12, 960, 690
CAP_Y = 715                           # caption (ek line)


def VMAP(y):
    """visual haru purano 230..770 coordinate ma lekhiyeka chhan; 150..610 ma map huncha"""
    return 150 + (y - 230) * (460 / 540)


FOLLOW_SUB = os.environ.get("FOLLOW_SUB", "for more health tips")

DEFAULT_TOPICS = [
    "Pani kati piune?", "Nidra ko mahatwa", "Mutu (Heart) lai kasari surakshit rakhne",
    "Blood pressure bhaneko k ho?", "Cholesterol k ho?", "Diabetes (Madhumeha) k ho?",
    "Vitamin D ko kamjori", "Kidney (Mrigaula) lai kasari surakshit rakhne", "Pet ma gas kina huncha?",
    "Stress le sharir ma k garchha?", "Aankha ko swasthya", "Daant ko hepchaha",
    "Byayam ko fayda", "Hawa pradushan le fokso ma k garchha?", "Protein k ho?",
    "Chini dherai khada k huncha?", "Haat dhune ko mahatwa", "Dimag (Brain) lai tej banaune tarika",
]


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-1500:])
        raise RuntimeError("ffmpeg/ffprobe failed")
    return r.stdout


def dur(path):
    return float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                     "-of", "csv=p=0", path]).strip())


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


ICONS = "heart|lungs|brain|stomach|drop|apple|pill|eye|tooth|moon|sun|bone|shield|user|hospital|doctor|ambulance|syringe|thermometer"


def short(x, n):
    return " ".join(str(x or "").split()[:n])


def make_script(topic):
    pics = "hospital|doctor|ambulance|syringe|thermometer"
    prompt = f"""तिमी नेपाली भाषामा मानव स्वास्थ्य सम्बन्धी YouTube भिडियो (करिब ६० सेकेन्ड) को स्क्रिप्ट लेखक हौ।
विषय: "{topic}"

सुरक्षा नियम: WHO जस्ता संस्थाले मान्ने सामान्य, प्रमाणित जानकारी मात्र लेख। रोग पहिचान, औषधिको नाम/मात्रा,
उपचारको दाबी नगर्ने। अन्तिम दृश्यमा "समस्या भए डाक्टरसँग सल्लाह लिनुहोस्" भन्ने।

केवल JSON फर्काऊ:
{{"title": "YouTube शीर्षक (नेपाली, ६० अक्षर भित्र)",
  "thumb": {{"l1": "थम्बनेलको पहिलो पङ्क्ति (२-३ शब्द)", "l2": "दोस्रो पङ्क्ति (२-३ शब्द)", "icon": "{ICONS}"}},
  "scenes": [{{"heading": "", "accent": "", "say": "", "keys": [], "visual": {{}}}}]}}

नियम:
- ८ वटा दृश्य। सबै "say" जोड्दा १२० वा सोभन्दा कम शब्द। प्रत्येक "say" १-२ सरल वाक्य (१८ शब्द भित्र), शुद्ध नेपाली।
- पहिलो दृश्य विषय परिचय गर्ने, अन्तिम दृश्य "outro" हुने (say ले धन्यवाद, डाक्टरको सल्लाह र फलोको आग्रह गर्ने)।
- पर्दामा देखिने सबै लेखाइ अति छोटो हुनुपर्छ: "heading" बढीमा ३ शब्द, "accent" heading को एउटा शब्द।
- "keys": "say" मा भएका १-३ मुख्य शब्द (हुबहु उही रूपमा)।
- "say" मा अस्पताल/हस्पिटल, डाक्टर, एम्बुलेन्स, खोप, ज्वरो भन्ने शब्द आए त्यही चित्र देखाउन "image" प्रयोग गर।
- "visual" यीमध्ये एक:
  {{"type":"icon","icon":"{ICONS}","sub":"३-५ शब्द"}}
  {{"type":"image","images":["{pics} बाट १ वा २ वटा"],"label":"३-५ शब्द"}}
  {{"type":"clip","query":"English search words for a stock video (e.g. doctor patient, hospital corridor, drinking water)","label":"३-५ शब्द"}}  (सारा भिडियोमा बढीमा २ वटा, साँच्चै काम लाग्ने ठाउँमा मात्र)
  {{"type":"flow","nodes":[{{"label":"१-२ शब्द","sub":"बढीमा ३ शब्द","icon":"{ICONS}"}}],"edges":["१-२ शब्द"]}}  (२-३ node, edges = node-१ वटा)
  {{"type":"list","head":"२-३ शब्द","items":[{{"name":"बढीमा ३ शब्द","sub":"बढीमा ४ शब्द"}}]}}  (२-३ वटा)
  {{"type":"stat","big":"मुख्य सङ्ख्या/शब्द","label":"बढीमा ५ शब्द","icon":"{ICONS}"}}
  {{"type":"card","header":"२ शब्द","rows":[["१-२ शब्द","बढीमा ३ शब्द"]]}}  (बढीमा २ पङ्क्ति)
  {{"type":"chart","title":"३-४ शब्द","items":[["१-२ शब्द", सङ्ख्या]]}}  (२-४ वटा, सङ्ख्या मात्र)
  {{"type":"ecg","value":"७२","label":"३-४ शब्द"}}  (मुटु/नाडी सम्बन्धी भए मात्र)
  {{"type":"outro"}}
- कम्तीमा ४ फरक प्रकारका visual प्रयोग गर। सङ्ख्या/तथ्य सामान्य मान्य जानकारी मात्र हुनुपर्छ।"""
    data = gemini_json(prompt)
    if not data or not data.get("scenes"):
        return None
    scenes, clips = [], 0
    for sc in data["scenes"]:
        say = str(sc.get("say") or "").strip()
        v = sc.get("visual") or {}
        t = v.get("type")
        if not say:
            continue
        sc["heading"] = short(sc.get("heading"), 3)
        if t == "flow":
            nodes = (v.get("nodes") or [])[:3]
            if len(nodes) < 2:
                t = None
            else:
                for nd in nodes:
                    nd["label"], nd["sub"] = short(nd.get("label"), 2), short(nd.get("sub"), 3)
                    hit = detect_pics(str(nd.get("label", "")) + " " + str(nd.get("sub", "")))
                    if hit:
                        nd["icon"] = hit[0]
                edges = [short(e, 2) for e in (v.get("edges") or [])[:len(nodes) - 1]]
                edges += [""] * (len(nodes) - 1 - len(edges))
                v["nodes"], v["edges"] = nodes, edges
        if t == "list":
            v["head"] = short(v.get("head"), 3)
            v["items"] = [{"name": short(i.get("name"), 3), "sub": short(i.get("sub"), 4)}
                          for i in (v.get("items") or [])[:3]]
            if not v["items"]:
                t = None
        if t == "stat":
            v["label"] = short(v.get("label"), 5)
            if not v.get("big"):
                t = None
        if t == "card":
            v["rows"] = [[short(a, 2), short(b, 3)] for a, b in (v.get("rows") or [])[:2]]
            v["header"] = short(v.get("header"), 2)
            if not v["rows"]:
                t = None
        if t == "chart":
            try:
                v["items"] = [[short(a, 2), float(b)] for a, b in (v.get("items") or [])[:4]]
            except Exception:
                v["items"] = []
            v["title"] = short(v.get("title"), 4)
            if len(v["items"]) < 2:
                t = None
        if t == "ecg" and not v.get("value"):
            t = None
        if t == "icon":
            v["sub"] = short(v.get("sub"), 5)
        if t == "image":
            v["images"] = [n for n in (v.get("images") or []) if isinstance(n, str)][:2]
            v["label"] = short(v.get("label"), 5)
            if not v["images"]:
                t = None
        if t == "clip":
            clips += 1
            if clips > 2 or not v.get("query"):
                t = None
            v["label"] = short(v.get("label"), 5)
        if t not in ("icon", "image", "clip", "flow", "list", "stat", "card", "chart", "ecg", "outro"):
            t = "icon"
            v = {"icon": "heart", "sub": ""}
        v["type"] = t
        sc["visual"], sc["say"] = v, say
        scenes.append(sc)
    if len(scenes) < 3:
        return None
    scenes[-1]["visual"] = {"type": "outro"}
    # hospital / doctor jasta shabda aaye tyahi chitra rakhne
    for sc in scenes[:-1]:
        v = sc["visual"]
        if v["type"] in ("icon", "stat"):
            names = detect_pics(sc["say"])
            if names:
                sc["visual"] = {"type": "image", "images": names,
                                "label": short(v.get("sub") or v.get("label") or "", 5)}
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
    prompt = ("Read the following in a warm, calm, trustworthy Nepali presenter voice, "
              "at a clear and pleasant pace, with short natural pauses between sentences:\n\n" + text)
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


# ================= sound effects (pure python) =================
SR = 44100


def synth_whoosh(d=0.62):
    n, lp, rnd, out = int(SR * d), 0.0, random.Random(7), []
    for i in range(n):
        t = i / n
        alpha = 0.015 + 0.42 * math.sin(math.pi * t) ** 1.6
        env = math.sin(math.pi * t) ** 2
        lp += alpha * (rnd.uniform(-1, 1) - lp)
        out.append(lp * env)
    m = max(abs(x) for x in out) or 1.0
    return [x / m * 0.8 for x in out]


def synth_pop(d=0.16):
    n, out, ph = int(SR * d), [], 0.0
    for i in range(n):
        t = i / SR
        f = 900 * math.exp(-t * 14) + 260
        ph += 2 * math.pi * f / SR
        out.append(math.sin(ph) * math.exp(-t * 26) * 0.7)
    return out


def build_sfx(events, total, path):
    """events: [(time_sec, 'whoosh'|'pop', gain)]"""
    n = int((total + 1) * SR)
    mix = [0.0] * n
    banks = {"whoosh": synth_whoosh(), "pop": synth_pop()}
    for t, kind, g in events:
        s = int(max(t, 0) * SR)
        for i, x in enumerate(banks[kind]):
            if s + i >= n:
                break
            mix[s + i] += x * g
    pcm = array("h")
    for x in mix:
        v = int(max(-1.0, min(1.0, x)) * 32000)
        pcm.append(v); pcm.append(v)
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())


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
def latin_file(bold):
    pats = (["LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf", "FreeSansBold.ttf"] if bold
            else ["LiberationSans-Regular.ttf", "DejaVuSans.ttf", "FreeSans.ttf"]) + ["*.ttf"]
    for p in pats:
        hit = sorted(glob.glob(f"/usr/share/fonts/**/{p}", recursive=True))
        if hit:
            return hit[0]
    raise RuntimeError("Latin font bhetiyena (fonts-liberation install garnu)")


@lru_cache(maxsize=None)
def PXF(px, bold, latin):
    """px = pixel size. latin=True bhane English font, nabhaye Devanagari font."""
    path = latin_file(bold) if latin else font_file(bold)
    f = ImageFont.truetype(path, int(px))
    if bold and "[" in path:
        try:
            f.set_variation_by_name("Bold")
        except Exception:
            pass
    return f


def segs(text):
    """text lai (is_devanagari, run) ma bhaagne, taaki har run ko sahi font huncha."""
    out = []
    for ch in text:
        dev = ("\u0900" <= ch <= "\u097f") or ch in "\u200c\u200d"
        if ch.isspace() and out:
            dev = out[-1][0]
        if out and out[-1][0] == dev:
            out[-1][1] += ch
        else:
            out.append([dev, ch])
    return out


def run_len(text, px, bold):
    return sum(PXF(px, bold, not dev).getlength(r) for dev, r in segs(text))


def tlen(text, size, bold=True):
    """logical px (SS le guna gareko) ma lambai"""
    return run_len(text, int(size * SS), bold)


def draw_runs(d, x, ybase, text, px, bold, fill, ah="l", stroke=0, stroke_fill=None):
    total = run_len(text, px, bold)
    x = x - total / 2 if ah == "m" else (x - total if ah == "r" else x)
    for dev, r in segs(text):
        f = PXF(px, bold, not dev)
        kw = {"stroke_width": stroke, "stroke_fill": stroke_fill} if stroke else {}
        d.text((x, ybase), r, font=f, fill=fill, anchor="ls", **kw)
        x += f.getlength(r)


def lerp(c, a, base=None):
    base = base or BG
    return tuple(int(base[i] + (c[i] - base[i]) * a) for i in range(3))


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
        self.fy = lambda y: y

    @classmethod
    def wrap(cls, im):
        o = cls.__new__(cls)
        o.im, o.d = im, ImageDraw.Draw(im)
        o.fy = lambda y: y
        return o

    def P(self, pts):
        return [(x * SS, self.fy(y) * SS) for x, y in pts]

    def line(self, pts, col, a=1.0, w=2):
        if a > 0:
            self.d.line(self.P(pts), fill=lerp(col, a), width=max(1, int(w * SS)), joint="curve")

    def circle(self, cx, cy, r, col=None, fill=None, a=1.0, w=2):
        cy = self.fy(cy)
        if a > 0:
            self.d.ellipse([(cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS],
                           outline=lerp(col, a) if col else None,
                           fill=lerp(fill, a) if fill else None, width=int(w * SS))

    def ellipse(self, cx, cy, rx, ry, fill, a=1.0):
        cy = self.fy(cy)
        if a > 0:
            self.d.ellipse([(cx - rx) * SS, (cy - ry) * SS, (cx + rx) * SS, (cy + ry) * SS], fill=lerp(fill, a))

    def poly(self, pts, fill, a=1.0):
        if a > 0:
            self.d.polygon(self.P(pts), fill=lerp(fill, a))

    def rrect(self, x0, y0, x1, y1, r, col=None, fill=None, a=1.0, w=2):
        y0, y1 = self.fy(y0), self.fy(y1)
        r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
        if a > 0:
            self.d.rounded_rectangle([x0 * SS, y0 * SS, x1 * SS, y1 * SS], radius=r * SS,
                                     outline=lerp(col, a) if col else None,
                                     fill=lerp(fill, a) if fill else None, width=int(w * SS))

    def text(self, x, y, s, size, col, a=1.0, anchor="lm", bold=True, base=None):
        y = self.fy(y)
        if a > 0 and s:
            draw_runs(self.d, x * SS, (y + 0.3 * size) * SS, s, int(size * SS), bold, lerp(col, a, base), anchor[0])

    def paste_logo(self, cx, cy, width, a=1.0, scale=1.0):
        lg = get_logo()
        cy = self.fy(cy)
        if lg is None or a <= 0:
            return False
        w = int(width * scale * SS)
        h = int(w * lg.size[1] / lg.size[0])
        im = lg.resize((w, h), Image.LANCZOS)
        al = im.getchannel("A").point(lambda v: int(v * min(a, 1.0)))
        self.im.paste(im.convert("RGB"), (int(cx * SS - w / 2), int(cy * SS - h / 2)), al)
        return True

    def glow(self, cx, cy, r, col, a=1.0):
        cy = self.fy(cy)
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
        return self.im.resize((OUT_W, OUT_H), Image.BOX if SS * W == 2 * OUT_W else Image.LANCZOS)


def wrap_text(text, size, maxw, bold=True):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if tlen(t, size, bold) <= maxw * SS or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


# ---------- organ / health icons (flat, filled) ----------
def _draw_icon_raw(cv, kind, cx, cy, a=1.0, s=1.0):
    def circ(dx, dy, r, col): cv.circle(cx + dx * s, cy + dy * s, r * s, fill=col, a=a)
    def ell(dx, dy, rx, ry, col): cv.ellipse(cx + dx * s, cy + dy * s, rx * s, ry * s, col, a)
    def poly(pts, col): cv.poly([(cx + x * s, cy + y * s) for x, y in pts], col, a)
    def ln(pts, col, w=2): cv.line([(cx + x * s, cy + y * s) for x, y in pts], col, a, w * s)
    def rot(pts, deg):
        c, sn = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        return [(x * c - y * sn, x * sn + y * c) for x, y in pts]

    if kind == "heart":
        pts = [(24 * math.sin(t) ** 3, -(19.5 * math.cos(t) - 7.5 * math.cos(2 * t) - 3 * math.cos(3 * t) - 1.5 * math.cos(4 * t)) + 2)
               for t in [i * 2 * math.pi / 64 for i in range(64)]]
        poly(pts, RED); circ(-12, -12, 4, (255, 150, 165))
    elif kind == "lungs":
        ln([(0, -32), (0, -8)], WHITE2, 4); ln([(0, -8), (-14, 4)], WHITE2, 3); ln([(0, -8), (14, 4)], WHITE2, 3)
        ell(-17, 8, 13, 23, PINK); ell(17, 8, 13, 23, PINK)
        ell(-17, 8, 7, 15, (236, 120, 150)); ell(17, 8, 7, 15, (236, 120, 150))
    elif kind == "brain":
        for dx, dy, r in [(-12, -8, 13), (12, -8, 13), (-16, 8, 12), (16, 8, 12), (0, 0, 15)]:
            circ(dx, dy, r, PINK)
        for pts in ([(0, -22), (0, 22)], [(-18, -6), (-8, -2), (-14, 6)], [(18, -6), (8, -2), (14, 6)], [(-8, 12), (0, 8), (8, 12)]):
            ln(pts, (200, 100, 135), 2)
    elif kind == "stomach":
        ell(4, 8, 21, 18, ORANGE2); circ(-10, -4, 11, ORANGE2)
        poly([(-8, -34), (0, -34), (2, -10), (-12, -8)], ORANGE2)
        ell(8, 12, 11, 9, (225, 120, 40))
    elif kind == "drop":
        poly([(0, -34), (-17, 6), (17, 6)], LBLUE); circ(0, 10, 18, LBLUE)
        ell(-7, 6, 3, 7, (200, 230, 255))
    elif kind == "apple":
        circ(-8, 6, 18, RED); circ(8, 6, 18, RED); circ(0, 12, 16, RED)
        ln([(0, -12), (3, -26)], (150, 100, 60), 3); ell(11, -20, 10, 5, GREEN2)
    elif kind == "pill":
        left = [(-11, -11), (0, -11), (0, 11), (-11, 11)]; right = [(0, -11), (11, -11), (11, 11), (0, 11)]
        a_ = -40
        for pts, col, ox in ((left, LBLUE, -11), (right, WHITE2, 11)):
            poly(rot(pts, a_), col)
            ex, ey = rot([(ox, 0)], a_)[0]
            circ(ex, ey, 11, col)
    elif kind == "eye":
        top = [(x, -17 * math.sin(math.pi * (x + 30) / 60)) for x in range(-30, 31, 3)]
        bot = [(x, 17 * math.sin(math.pi * (x + 30) / 60)) for x in range(30, -31, -3)]
        poly(top + bot, WHITE2); circ(0, 0, 12, (60, 140, 220)); circ(0, 0, 6, (10, 16, 30)); circ(-3, -3, 2.2, WHITE2)
    elif kind == "tooth":
        poly([(-19, -20), (-9, -27), (9, -27), (19, -20), (19, 2), (13, 30), (6, 30), (0, 8), (-6, 30), (-13, 30), (-19, 2)], WHITE2)
        ln([(-12, -18), (-6, -21)], (200, 210, 230), 2)
    elif kind == "moon":
        pts = [(24 * math.cos(math.radians(t)), 24 * math.sin(math.radians(t))) for t in range(55, 306, 5)]
        pts += [(10 + 20 * math.cos(math.radians(t)), 20 * math.sin(math.radians(t))) for t in range(281, 78, -5)]
        poly(pts, GOLD); circ(18, -18, 2, WHITE2); circ(26, 4, 1.6, WHITE2)
    elif kind == "sun":
        for k in range(8):
            an = math.radians(k * 45)
            ln([(20 * math.cos(an), 20 * math.sin(an)), (30 * math.cos(an), 30 * math.sin(an))], GOLD, 3)
        circ(0, 0, 14, GOLD)
    elif kind == "bone":
        shaft = rot([(-17, -5), (17, -5), (17, 5), (-17, 5)], -35)
        poly(shaft, WHITE2)
        for sx in (-17, 17):
            for sy in (-6, 6):
                x, y = rot([(sx, sy)], -35)[0]
                circ(x, y, 7, WHITE2)
    elif kind == "shield":
        poly([(-21, -22), (0, -31), (21, -22), (21, 3), (0, 31), (-21, 3)], GREEN2)
        ln([(-9, 0), (-2, 8), (11, -8)], WHITE2, 4)
    elif kind == "user":
        circ(0, -14, 10, LBLUE); ell(0, 20, 19, 15, LBLUE)
    elif kind in PIC_NAMES:
        paste_picture(cv, kind, cx, cy, 78 * s, 78 * s, a)
    else:
        cv.circle(cx, cy, 22 * s, PURPLE, a=a, w=2)
        circ(0, 0, 5, PURPLE)


def draw_icon(cv, kind, cx, cy, a=1.0, s=1.0):
    cy = cv.fy(cy)
    keep, cv.fy = cv.fy, (lambda y: y)
    try:
        _draw_icon_raw(cv, kind, cx, cy, a, s)
    finally:
        cv.fy = keep


def icon_glow(kind):
    return {"heart": RED, "lungs": PINK, "brain": PINK, "stomach": ORANGE2, "drop": LBLUE, "apple": RED,
            "pill": LBLUE, "eye": LBLUE, "tooth": WHITE2, "moon": GOLD, "sun": GOLD, "bone": WHITE2,
            "shield": GREEN2, "user": LBLUE, "hospital": BLUE, "doctor": LBLUE,
            "ambulance": RED, "syringe": LBLUE, "thermometer": RED}.get(kind, PURPLE)


# ================= logo =================
_LOGO = {}


def get_logo():
    """logo.png (safed background) -> dark background ko lagi RGBA: navy -> safed, rato jastai"""
    if "v" in _LOGO:
        return _LOGO["v"]
    _LOGO["v"] = None
    for p in ("logo.png", "Logo.png", "logo.jpg"):
        if os.path.exists(p):
            try:
                raw = Image.open(p).convert("RGBA")
                im = Image.new("RGB", raw.size, (255, 255, 255))
                im.paste(raw, (0, 0), raw)
                inv = ImageChops.invert(im.convert("L"))
                box = inv.point(lambda v: 255 if v > 40 else 0).getbbox()
                if box:
                    pad = 6
                    im = im.crop((max(box[0] - pad, 0), max(box[1] - pad, 0),
                                  min(box[2] + pad, im.size[0]), min(box[3] + pad, im.size[1])))
                r, g, b = im.split()
                mn = ImageChops.darker(ImageChops.darker(r, g), b)
                alpha = ImageChops.invert(mn)
                alpha = alpha.point(lambda v: 0 if v < 12 else min(255, int(v * 1.15)))
                redm = ImageChops.subtract(r, b).point(lambda v: 255 if v > 40 else 0)
                out = Image.new("RGB", im.size, (238, 243, 255))
                out.paste(Image.new("RGB", im.size, (240, 36, 36)), (0, 0), redm)
                out.putalpha(alpha)
                _LOGO["v"] = out
            except Exception as e:
                print("logo error", e)
            break
    return _LOGO["v"]


# ================= pictures (hospital / doctor ...) =================
# Tapai ko aafnai PNG "assets/hospital.png", "assets/doctor.png" ... rakhna sakinchha; nabhaye tala ko vector chitra use hunchha.
PIC_NAMES = ("hospital", "doctor", "ambulance", "syringe", "thermometer")
_PIC = {}


def _trim(im):
    box = im.getchannel("A").point(lambda v: 255 if v > 10 else 0).getbbox()
    return im.crop(box) if box else im


def render_picture(name, px=900):
    S = px * 2
    k = S / 100.0
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    R = lambda x0, y0, x1, y1, f, r=0: d.rounded_rectangle([x0 * k, y0 * k, x1 * k, y1 * k], radius=r * k, fill=f)
    E = lambda x0, y0, x1, y1, f: d.ellipse([x0 * k, y0 * k, x1 * k, y1 * k], fill=f)
    P = lambda pts, f: d.polygon([(x * k, y * k) for x, y in pts], fill=f)
    L = lambda pts, f, w=1.5: d.line([(x * k, y * k) for x, y in pts], fill=f, width=max(1, int(w * k)), joint="curve")
    WH, RD, BL, LB = (240, 245, 252, 255), (232, 52, 62, 255), (86, 146, 218, 255), (116, 176, 238, 255)
    if name == "hospital":
        E(8, 88, 92, 97, (0, 0, 0, 70))
        R(6, 50, 34, 90, (196, 212, 236, 255), 2); R(66, 50, 94, 90, (196, 212, 236, 255), 2)
        R(26, 26, 74, 90, WH, 2); R(24, 22, 76, 29, (150, 172, 206, 255), 1.5)
        E(40, 4, 60, 24, RD); R(48, 8, 52, 20, WH); R(44, 12, 56, 16, WH)
        for j in range(3):
            for i in range(3):
                if j == 2 and i == 1:
                    continue
                R(32 + i * 14, 34 + j * 14, 40 + i * 14, 42 + j * 14, LB, 1)
        R(43, 72, 57, 90, BL, 2)
        for x in (10, 22, 70, 82):
            for y in (56, 70):
                R(x, y, x + 8, y + 8, LB, 1)
    elif name == "doctor":
        E(18, 94, 82, 100, (0, 0, 0, 60))
        P([(14, 98), (14, 78), (30, 66), (70, 66), (86, 78), (86, 98)], WH)
        P([(42, 66), (58, 66), (50, 84)], (70, 160, 230, 255))
        R(44, 54, 56, 68, (232, 184, 152, 255), 3)
        E(33, 17, 67, 49, (62, 44, 38, 255))
        E(35.5, 25, 64.5, 58, (242, 196, 164, 255))
        E(42, 38, 46, 42, (40, 30, 30, 255)); E(54, 38, 58, 42, (40, 30, 30, 255))
        d.arc([43 * k, 40 * k, 57 * k, 52 * k], 25, 155, fill=(150, 80, 70, 255), width=int(1.2 * k))
        L([(36, 66), (37, 80), (45, 91), (55, 91), (63, 80), (64, 66)], (58, 68, 92, 255), 2.2)
        E(51, 87, 59, 95, (150, 165, 190, 255))
        R(68, 78, 72, 88, RD); R(64, 81, 76, 85, RD)
    elif name == "ambulance":
        E(6, 80, 96, 90, (0, 0, 0, 60))
        R(6, 34, 68, 78, WH, 4)
        P([(68, 46), (68, 78), (95, 78), (95, 60), (84, 46)], WH)
        P([(72, 49), (72, 59), (91, 59), (82, 49)], LB)
        R(6, 62, 95, 68, RD)
        R(30, 40, 38, 58, RD); R(25, 45, 43, 53, RD)
        R(32, 27, 46, 34, RD, 2)
        for cx_ in (26, 78):
            E(cx_ - 9, 70, cx_ + 9, 88, (40, 45, 60, 255)); E(cx_ - 4, 75, cx_ + 4, 83, (176, 186, 205, 255))
    elif name == "syringe":
        R(26, 40, 70, 60, (232, 240, 252, 255), 3); R(30, 46, 56, 54, (110, 190, 255, 255), 2)
        for i in range(5):
            L([(33 + i * 8, 40), (33 + i * 8, 45)], (120, 130, 160, 255), 0.8)
        R(70, 46, 78, 54, (200, 210, 230, 255)); R(78, 48.5, 92, 51.5, (180, 190, 210, 255)); R(92, 38, 96, 62, (200, 210, 230, 255), 1)
        R(22, 44, 26, 56, (200, 210, 230, 255)); L([(23, 50), (6, 50)], (150, 160, 180, 255), 1.4)
        im = im.rotate(38, resample=Image.BICUBIC, expand=True)
        d = None
    elif name == "thermometer":
        R(43, 8, 57, 72, (235, 240, 250, 255), 7); E(36, 62, 64, 92, (235, 240, 250, 255))
        R(47, 30, 53, 74, RD, 3); E(41, 67, 59, 87, RD)
        for i in range(6):
            L([(60, 16 + i * 8), (66 if i % 2 == 0 else 63, 16 + i * 8)], (170, 180, 205, 255), 1)
    else:
        return None
    im = im.resize((im.size[0] // 2, im.size[1] // 2), Image.LANCZOS)
    return _trim(im)


def get_picture(name):
    if name in _PIC:
        return _PIC[name]
    im = None
    for ext in ("png", "webp"):
        p = os.path.join("assets", f"{name}.{ext}")
        if os.path.exists(p):
            try:
                im = _trim(Image.open(p).convert("RGBA"))
            except Exception as e:
                print("asset error", p, e)
            break
    if im is None and name in PIC_NAMES:
        im = render_picture(name)
    _PIC[name] = im
    return im


def paste_picture(cv, name, cx, cy, maxw, maxh, a=1.0, scale=1.0):
    im = get_picture(name)
    cy = cv.fy(cy)
    if im is None or a <= 0:
        return False
    w0, h0 = im.size
    f = min(maxw * SS / w0, maxh * SS / h0) * scale
    w, h = max(1, int(w0 * f)), max(1, int(h0 * f))
    r = im.resize((w, h), Image.LANCZOS)
    al = r.getchannel("A").point(lambda v: int(v * min(a, 1.0)))
    cv.im.paste(r.convert("RGB"), (int(cx * SS - w / 2), int(cy * SS - h / 2)), al)
    return True


KEYS = [("hospital", ("अस्पताल", "हस्पिटल", "hospital")),
        ("doctor", ("डाक्टर", "चिकित्सक", "doctor")),
        ("ambulance", ("एम्बुलेन्स", "ambulance")),
        ("syringe", ("खोप", "इन्जेक्सन")),
        ("thermometer", ("ज्वरो", "थर्मोमिटर"))]


def detect_pics(text):
    found = []
    for name, ks in KEYS:
        pos = [text.find(k) for k in ks if k in text]
        if pos:
            found.append((min(pos), name))
    return [n for _, n in sorted(found)][:2]


# ---------- stock video clips (Pixabay) ----------
def fetch_clip(query, out):
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key or not query:
        return None
    try:
        r = requests.get("https://pixabay.com/api/videos/",
                         params={"key": key, "q": query[:90], "per_page": 12, "safesearch": "true"}, timeout=30)
        hits = [h for h in r.json().get("hits", []) if h.get("duration", 0) >= 4]
        if not hits:
            return None
        hits.sort(key=lambda h: -h.get("views", 0))
        h = hits[0]["videos"]
        url = (h.get("medium") or h.get("small") or h.get("large") or {}).get("url")
        if not url:
            return None
        open(out, "wb").write(requests.get(url, timeout=120).content)
        return out
    except Exception as e:
        print("clip error", query, e)
        return None


def clip_frames(path, seconds):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-t", f"{seconds:.1f}", "-an",
                        "-vf", f"fps={CLIP_FPS},scale={CLIP_W}:{CLIP_H}:force_original_aspect_ratio=increase,crop={CLIP_W}:{CLIP_H}",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    n = CLIP_W * CLIP_H * 3
    d = r.stdout
    return [Image.frombytes("RGB", (CLIP_W, CLIP_H), d[i:i + n]) for i in range(0, len(d) - n + 1, n)]


def prepare_clips(scenes, bounds):
    for i, sc in enumerate(scenes):
        v = sc["visual"]
        if v["type"] != "clip":
            continue
        T = min(bounds[i + 1] - bounds[i] + 1.0, 8.0)
        p = fetch_clip(v.get("query", ""), f"work/clip{i}.mp4")
        fr = clip_frames(p, T) if p else []
        if len(fr) >= 5:
            v["frames"] = fr
            print("clip ok:", v.get("query"), len(fr), "frames")
        else:
            names = detect_pics(sc["say"])
            sc["visual"] = ({"type": "image", "images": names, "label": v.get("label", "")} if names
                            else {"type": "icon", "icon": v.get("icon") or "heart", "sub": v.get("label", "")})


# ================= visuals =================
def v_icon(cv, v, t, T, si):
    kind = v.get("icon", "heart")
    a0, a1 = ap(t, 0.1, 0.6), ap(t, 0.9)
    beat = 1 + (0.06 if kind == "heart" else 0.025) * math.sin(t * (6.5 if kind == "heart" else 3))
    cv.glow(360, 450, 120, icon_glow(kind), a0)
    cv.circle(360, 450, 150 * (1 + 0.03 * math.sin(t * 3)), icon_glow(kind), a=a0 * 0.25, w=2)
    cv.circle(360, 450, 128, icon_glow(kind), a=a0 * 0.6, w=2)
    draw_icon(cv, kind, 360, 450, a0, 3.1 * beat * ease(t / 0.6 + 0.4))
    for i, ln in enumerate(wrap_text(str(v.get("sub", "")), 32, 580, False)[:2]):
        cv.text(360, 700 + i * 50, ln, 32, GRAY, a1, "mm", bold=False)


def v_flow(cv, v, t, T, si):
    nodes, edges = v["nodes"], v["edges"]
    n = len(nodes)
    S = 2 * n - 1
    st = lambda i: 0.3 + (T * 0.7) * i / S
    top, bot = (340, 720) if n == 2 else (300, 780)
    ys = [top + (bot - top) * i / (n - 1) for i in range(n)]
    X = 190
    idx = 0
    for i, nd in enumerate(nodes):
        a = ap(t, st(idx)); idx += 1
        draw_icon(cv, nd.get("icon", "user"), X, ys[i], a, 1.3)
        cv.text(X + 75, ys[i] - 14, str(nd.get("label", "")), 34, WHITE, a, "lm")
        cv.text(X + 75, ys[i] + 28, str(nd.get("sub", "")), 22, GRAY, a, "lm", bold=False)
        if i < n - 1:
            a2 = ap(t, st(idx)); idx += 1
            y0, y1 = ys[i] + 46, ys[i + 1] - 46
            cv.arrow(X, y0, X, y0 + (y1 - y0) * a2, DGRAY, 1, 2)
            cv.text(X + 22, (y0 + y1) / 2, edges[i], 22, ORANGE if i % 2 == 0 else BLUE, a2, "lm")
    if t > st(S - 1) + 0.6:
        f = ((t - st(S - 1) - 0.6) % 1.6) / 1.4
        y = ys[0] + 46 + (ys[-1] - ys[0] - 92) * min(f, 1.0)
        cv.glow(X, y, 8, ORANGE, 1); cv.circle(X, y, 4, fill=ORANGE)


def v_list(cv, v, t, T, si):
    items = (v.get("items") or [])[:4]
    a = ap(t, 0.1)
    cv.text(360, 330, str(v.get("head", "")), 32, GRAY, a, "mm", bold=False)
    for i, it in enumerate(items):
        ai = ap(t, 0.5 + (T * 0.65) * i / len(items))
        y = 440 + i * 125
        cv.circle(80, y, 18, GREEN, a=ai, w=3)
        cv.line([(72, y), (78, y + 7), (89, y - 8)], GREEN, ai, 3)
        cv.text(125, y - 12, str(it.get("name", "")), 32, WHITE, ai, "lm")
        cv.text(125, y + 28, str(it.get("sub", "")), 22, GRAY, ai, "lm", bold=False)
        if i < len(items) - 1:
            cv.line([(50, y + 66), (670, y + 66)], DGRAY, ai * 0.8, 1)


def v_stat(cv, v, t, T, si):
    kind = v.get("icon") or "heart"
    a0, a1 = ap(t, 0.1), ap(t, 0.6)
    pulse = 1 + 0.04 * math.sin(t * 3)
    cv.glow(360, 430, 100, PURPLE, a0)
    cv.circle(360, 430, 135 * pulse, PURPLE, a=a0 * 0.3, w=2)
    cv.circle(360, 430, 112, PURPLE, a=a0 * 0.8, w=2)
    big = str(v.get("big", ""))
    size = 76
    while tlen(big, size, True) > 190 * SS and size > 30:
        size -= 4
    cv.text(360, 430, big, size, WHITE, a0, "mm")
    draw_icon(cv, kind, 360, 640, a1, 0.9)
    for i, ln in enumerate(wrap_text(str(v.get("label", "")), 30, 580, False)[:2]):
        cv.text(360, 720 + i * 46, ln, 30, GRAY, a1, "mm", bold=False)


def v_card(cv, v, t, T, si):
    rows = [[str(a), str(b)] for a, b in (v.get("rows") or [])[:3]]
    head = str(v.get("header") or "")
    cw = 600
    x0 = (W - cw) // 2
    items, h = [], 80
    for lab, val in rows:
        vl = wrap_text(val, 38, cw - 80)[:3]
        items.append((lab, vl))
        h += 38 + len(vl) * 60 + 34
    y0 = 230 + (540 - h) // 2
    a0 = ap(t, 0.1)
    cv.rrect(x0, y0, x0 + cw, y0 + h, 22, fill=(242, 243, 247), a=a0)
    for i in range(3):
        cv.circle(x0 + 30 + i * 24, y0 + 30, 6, fill=[(255, 95, 86), (255, 189, 46), (39, 201, 63)][i], a=a0)
    cv.text(x0 + 110, y0 + 30, head, 22, (110, 115, 135), a0, "lm", bold=False)
    y = y0 + 70
    CARD = (242, 243, 247)
    for i, (lab, vl) in enumerate(items):
        ai = ap(t, 0.4 + 0.5 * i)
        cv.text(x0 + 40, y + 16, lab, 24, (120, 125, 145), ai, "lm", bold=False, base=CARD)
        y += 38
        for ln in vl:
            cv.text(x0 + 40, y + 26, ln, 38, (20, 24, 40), ai, "lm", base=CARD)
            y += 60
        y += 14
        cv.line([(x0 + 40, y), (x0 + cw - 40, y)], (222, 224, 232), 1, 2)
        y += 20


def v_chart(cv, v, t, T, si):
    items = v["items"]
    n = len(items)
    mx = max(x[1] for x in items) or 1
    a = ap(t, 0.1)
    cv.text(360, 320, str(v.get("title", "")), 32, GRAY, a, "mm", bold=False)
    base, hmax = 740, 330
    cv.line([(50, base), (670, base)], DGRAY, a, 2)
    slot = 620 / n
    cols = [PURPLE, BLUE, GREEN, ORANGE]
    for i, (lab, val) in enumerate(items):
        g = ap(t, 0.4 + 0.35 * i, 0.9)
        bh = hmax * (val / mx) * g
        cx = 50 + slot * (i + 0.5)
        bw = min(90, slot * 0.55)
        cv.rrect(cx - bw / 2, base - bh, cx + bw / 2, base, 10, fill=cols[i % 4], a=0.95 if bh > 4 else 0)
        if g > 0.3:
            cv.text(cx, base - bh - 28, (str(int(val)) if val == int(val) else str(val)), 30, WHITE, g, "mm")
        for k, ln in enumerate(wrap_text(lab, 24, slot - 10, False)[:2]):
            cv.text(cx, base + 34 + k * 30, ln, 24, GRAY, a, "mm", bold=False)


def ecg_y(x):
    ph = x % 1.0
    g = lambda c, w, h: h * math.exp(-((ph - c) / w) ** 2)
    return g(.16, .035, .12) - g(.34, .012, .12) + g(.38, .014, 1.0) - g(.43, .014, .28) + g(.66, .05, .22)


def v_ecg(cv, v, t, T, si):
    a = ap(t, 0.1)
    cv.text(360, 330, str(v.get("value", "")), 96, WHITE, a, "mm")
    cv.text(360, 410, str(v.get("label", "")), 30, GRAY, a, "mm", bold=False)
    x0, x1, yb = 40, 680, 600
    prog = min(1.0, max(0.0, (t - 0.3) / (T * 0.7)))
    pts = []
    xs = x0 + (x1 - x0) * prog
    x = x0
    while x <= xs:
        pts.append((x, yb - 110 * ecg_y((x - x0) / 150)))
        x += 3
    cv.line([(x0, yb), (x1, yb)], DGRAY, a * 0.5, 1)
    if len(pts) > 1:
        cv.line(pts, RED, 1, 4)
        cv.glow(pts[-1][0], pts[-1][1], 10, RED, 1); cv.circle(pts[-1][0], pts[-1][1], 5, fill=WHITE)
    beat = 1 + 0.07 * math.sin(t * 6.5)
    draw_icon(cv, "heart", 360, 790, a, 1.0 * beat)


def v_outro(cv, v, t, T, si):
    a0, a1, a2 = ap(t, 0.1, 0.6), ap(t, 0.8), ap(t, 1.2)
    pulse = 1 + 0.04 * math.sin(t * 3)
    if get_logo() is not None:
        cv.glow(360, 400, 150 * pulse, BLUE, a0 * 0.8)
        cv.paste_logo(360, 400, 600, a0, 0.85 + 0.15 * ease(t / 0.7))
    else:
        cv.glow(360, 400, 100, GREEN, a0 * 0.8)
        cv.text(360, 400, CHANNEL, 60, WHITE, a0, "mm")
    by, bw_, bh_ = 600, 400, 96
    k = 1 + 0.03 * math.sin(t * 4)
    x0, x1, y0, y1 = 360 - bw_ / 2 * k, 360 + bw_ / 2 * k, by - bh_ / 2 * k, by + bh_ / 2 * k
    cv.glow(360, by, 130, RED, a2 * 0.55)
    cv.rrect(x0, y0, x1, y1, bh_ / 2 * k, fill=(222, 36, 44), a=a2)
    bx = x0 + 78
    cv.ellipse(bx, by - 6, 13, 15, WHITE, a2)
    cv.poly([(bx - 17, by + 2), (bx + 17, by + 2), (bx + 21, by + 11), (bx - 21, by + 11)], WHITE, a2)
    cv.circle(bx, by + 15, 4, fill=WHITE, a=a2)
    cv.text(bx + 40, by + 1, "FOLLOW", 44, WHITE, a2, "lm")
    cv.text(360, by + 92, FOLLOW_SUB, 32, GRAY, a2, "mm", bold=False)
    y = by + 150
    if HANDLE:
        cv.text(360, y, HANDLE, 38, WHITE, a1, "mm")
        y += 56
    if CTA:
        for i, ln in enumerate(wrap_text(CTA, 28, 600, False)[:2]):
            cv.text(360, y + i * 44, ln, 28, GRAY, ap(t, 1.5), "mm", bold=False)


def v_image(cv, v, t, T, si):
    names = [n for n in (v.get("images") or []) if get_picture(n) is not None][:2]
    if not names:
        names = ["hospital"]
    n = len(names)
    spots = [(360, 470, 520, 380)] if n == 1 else [(195, 470, 300, 330), (525, 470, 300, 330)]
    for i, name in enumerate(names):
        cx, cy, mw, mh = spots[i]
        a = ap(t, 0.1 + 0.45 * i, 0.5)
        bob = 7 * math.sin(t * 2.2 + i * 1.7)
        pop = 0.82 + 0.18 * ease((t - 0.1 - 0.45 * i) / 0.6)
        cv.glow(cx, cy + 20, 140 * (mw / 520 + 0.4), icon_glow(name), a * 0.7)
        paste_picture(cv, name, cx, cy + bob, mw, mh, a, pop)
    lab = str(v.get("label") or "")
    if lab:
        cv.text(360, 745, lab, 34, GRAY, ap(t, 0.8), "mm", bold=False)


_CMASK = {}


def v_clip(cv, v, t, T, si):
    fr = v.get("frames")
    if not fr:
        return
    a0 = ap(t, 0.05, 0.35)
    view = fr[int(t * CLIP_FPS) % len(fr)].resize((BW * SS, BH * SS), Image.BILINEAR)
    if a0 < 1:
        view = Image.blend(Image.new("RGB", view.size, BG), view, a0)
    if "m" not in _CMASK:
        m = Image.new("L", (BW * SS, BH * SS), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, BW * SS - 1, BH * SS - 1], radius=28 * SS, fill=255)
        _CMASK["m"] = m
    cv.im.paste(view, (BX * SS, BY * SS), _CMASK["m"])
    cv.d.rounded_rectangle([BX * SS, BY * SS, (BX + BW) * SS - 1, (BY + BH) * SS - 1], radius=28 * SS,
                           outline=lerp((70, 76, 130), a0), width=2 * SS)
    lab = str(v.get("label") or "")
    if lab:
        cv.text(360, 805, lab, 30, GRAY, ap(t, 0.8), "mm", bold=False)


VISUALS = {"icon": v_icon, "flow": v_flow, "list": v_list, "stat": v_stat, "card": v_card,
           "chart": v_chart, "ecg": v_ecg, "outro": v_outro, "image": v_image, "clip": v_clip}


# ================= frames, transitions =================
def draw_title(cv, heading, accent, t):
    words = heading.split() or [""]
    size = 56
    while True:
        sp = tlen(" ", size) / SS
        tw = sum(tlen(w, size) / SS for w in words) + sp * (len(words) - 1)
        if tw <= W - 70 or size <= 34:
            break
        size -= 4
    idx = next((i for i, w in enumerate(words) if clean(w) == clean(accent)), len(words) - 1)
    x = (W - tw) / 2
    for i, w in enumerate(words):
        a = ap(t, 0.05 + 0.12 * i, 0.35)
        cv.text(x, 80 + (1 - a) * 14, w, size, PURPLE if i == idx else WHITE, a, "lm")
        x += tlen(w, size) / SS + sp


def layout_caption(text):
    sp = tlen(" ", 40)
    lines, cur, cw_ = [], [], 0
    for w in text.split():
        wl = tlen(w, 40)
        add = wl if not cur else sp + wl
        if cur and cw_ + add > (W - 30) * SS:
            lines.append((cur, cw_)); cur, cw_ = [w], wl
        else:
            cur.append(w); cw_ += add
    if cur:
        lines.append((cur, cw_))
    lh = 60
    top = CAP_Y - (len(lines) - 1) * lh / 2
    pos = []
    for li, (ws, tw) in enumerate(lines):
        x, y = (W * SS - tw) / 2 / SS, top + li * lh
        for w in ws:
            pos.append((w, x, y))
            x += (tlen(w, 40) + sp) / SS
    return pos


def draw_caption(cv, pos, keys, k):
    for i, (w, x, y) in enumerate(pos):
        key = clean(w) in keys
        col = (PURPLE if key else WHITE) if i <= k else (PURPLE_DIM if key else DIM)
        cv.text(x, y, w, 40, col, 1, "lm")


def tr_slant(A, B, p):
    w, h = A.size
    sl = int(0.28 * w)
    xt = (1 - p) * (w + sl)
    xb = xt - sl
    mask = Image.new("L", A.size, 0)
    ImageDraw.Draw(mask).polygon([(xt, 0), (w, 0), (w, h), (xb, h)], fill=255)
    out = Image.composite(B, A, mask)
    if 0 < p < 1:
        ImageDraw.Draw(out).line([(xt, 0), (xb, h)], fill=PURPLE, width=int(7 * SS))
        ImageDraw.Draw(out).line([(xt + 14 * SS, 0), (xb + 14 * SS, h)], fill=(40, 46, 110), width=int(3 * SS))
    return out


def tr_slide(A, B, p):
    w, h = A.size
    out = Image.new("RGB", A.size, BG)
    out.paste(A, (-int(p * w), 0))
    out.paste(B, (int((1 - p) * w), 0))
    return out


def tr_zoom(A, B, p):
    w, h = A.size
    z = 1 + 0.12 * (1 - p)
    cw, ch = w / z, h / z
    Bz = B.crop((int((w - cw) / 2), int((h - ch) / 2), int((w + cw) / 2), int((h + ch) / 2))).resize(A.size, Image.BILINEAR)
    return Image.blend(A, Bz, p)


TRANSITIONS = [tr_slant, tr_slide, tr_zoom]


def build_video(scenes, voice, bounds):
    bg = make_bg()
    n = len(scenes)
    origin = [max(bounds[i] - TRANS / 2, 0.0) if i else 0.0 for i in range(n)]
    for sc in scenes:
        sc["keysset"] = {clean(w) for k in (sc.get("keys") or []) for w in str(k).split()}
        chunks, cur = [], []
        lim = (W - 90) * SS
        for w in sc["say"].split():
            if cur and (tlen(" ".join(cur + [w]), 40) > lim or len(cur) >= 6):
                chunks.append(cur); cur = []
            cur.append(w)
            if len(cur) >= 3 and w[-1] in ",।?!;:":
                chunks.append(cur); cur = []
        if cur:
            if chunks and len(cur) <= 1 and tlen(" ".join(chunks[-1] + cur), 40) <= lim:
                chunks[-1] += cur
            else:
                chunks.append(cur)
        sc["chunks"] = [layout_caption(" ".join(c)) for c in chunks]
        sc["flat"] = [(ci, wi) for ci, c in enumerate(chunks) for wi in range(len(c))]
        sc["wts"] = [len(clean(w)) + 1 for c in chunks for w in c]
    total = bounds[-1]

    # sound effects
    ev = []
    for i in range(1, n):
        ev.append((bounds[i] - TRANS / 2 - 0.05, "whoosh", 0.9))
    for i, sc in enumerate(scenes):
        if sc["visual"]["type"] in ("icon", "stat", "chart", "ecg", "outro"):
            ev.append((origin[i] + (0.1 if i == 0 else TRANS / 2 + 0.15), "pop", 0.5))
    build_sfx(ev, total, "work/sfx.wav")

    def layer(si, t):
        sc = scenes[si]
        T = bounds[si + 1] - origin[si]
        cv = Cv(bg)
        draw_title(cv, sc.get("heading") or "", sc.get("accent") or "", t)
        cv.fy = VMAP
        VISUALS[sc["visual"]["type"]](cv, sc["visual"], t, T, si)
        cv.fy = lambda y: y
        return cv.im

    fc = ["[1:a]volume=1.0[v]", "[2:a]volume=0.55[s]"]
    ins = ["-i", voice, "-i", "work/sfx.wav"]
    if os.path.exists("music.mp3"):
        ins += ["-stream_loop", "-1", "-i", "music.mp3"]
        fc += ["[3:a]volume=0.05[m]", "[v][s][m]amix=inputs=3:duration=first:normalize=0[a]"]
    else:
        fc += ["[v][s]amix=inputs=2:duration=first:normalize=0[a]"]
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{OUT_W}x{OUT_H}", "-r", str(FPS), "-i", "-"] + ins +
        ["-filter_complex", ";".join(fc), "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "17", "-pix_fmt", "yuv420p", "-profile:v", "high", "-c:a", "aac", "-b:a", "192k",
         "-movflags", "+faststart", "-shortest", "final.mp4"],
        stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

    for fi in range(int(total * FPS)):
        now = fi / FPS
        cap_si = min(bisect.bisect_right(bounds, now) - 1, n - 1)
        tb = next((i for i in range(1, n) if origin[i] <= now < origin[i] + TRANS), None)
        if tb is not None:
            p = ease((now - origin[tb]) / TRANS)
            img = TRANSITIONS[(tb - 1) % 3](layer(tb - 1, now - origin[tb - 1]), layer(tb, now - origin[tb]), p)
        else:
            si = max(i for i in range(n) if origin[i] <= now)
            img = layer(si, now - origin[si])
        cv = Cv.wrap(img)
        sc = scenes[cap_si]
        t = now - bounds[cap_si]
        T = bounds[cap_si + 1] - bounds[cap_si]
        sp = max(T - (0.35 if cap_si < n - 1 else 0.6), 0.5)
        p_ = min(max(t / sp, 0.0), 0.999)
        acc, tot, gk = 0.0, sum(sc["wts"]), 0
        for j, wt in enumerate(sc["wts"]):
            acc += wt / tot
            gk = j
            if p_ < acc:
                break
        ci, wi = sc["flat"][gk]
        draw_caption(cv, sc["chunks"][ci], sc["keysset"], wi)
        if cap_si < n - 1:
            if not cv.paste_logo(W / 2, 852, 150, 0.9):
                cv.text(W / 2, 852, CHANNEL, 22, (96, 106, 140), 1, "mm", bold=False)
        ff.stdin.write(cv.out().tobytes())
    ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError("ffmpeg encode failed")
    return "final.mp4"


# ================= thumbnail =================
def make_thumb(icon, l1, l2, out="thumb.jpg"):
    TW, TH = 1280, 720
    bgc = Image.new("RGB", (TW * SS, TH * SS), (8, 12, 30))
    g = Image.new("RGB", bgc.size, (0, 0, 0))
    ImageDraw.Draw(g).ellipse([TW * SS * 0.45, TH * SS * 0.05, TW * SS * 1.1, TH * SS * 1.0], fill=(40, 50, 120))
    bgc = ImageChops.add(bgc, g.filter(ImageFilter.GaussianBlur(160 * SS)))
    cv = Cv.wrap(bgc)
    col = icon_glow(icon)
    cv.glow(960, 360, 220, col, 1.0)
    cv.circle(960, 360, 250, col, a=0.35, w=3)
    draw_icon(cv, icon, 960, 360, 1.0, 7.0)
    has_logo = cv.paste_logo(210, 640, 340, 1.0)
    img = bgc.resize((TW, TH), Image.BOX)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([50, 50, 330, 120], radius=14, fill=(24, 160, 90))
    draw_runs(d, 190, 100, "स्वास्थ्य जानकारी", 34, True, (255, 255, 255), "m")

    def lines_for(text, sz):
        out_, cur = [], ""
        for w in text.split():
            t_ = (cur + " " + w).strip()
            if run_len(t_, sz, True) <= 640 or not cur: cur = t_
            else: out_.append(cur); cur = w
        if cur: out_.append(cur)
        return out_
    size = 110
    while size > 52 and (len(lines_for(l1, size)) + len(lines_for(l2, size))) * size * 1.35 > 440:
        size -= 6
    y = 170 + size
    for ln in lines_for(l1, size):
        draw_runs(d, 54, y, ln, size, True, (255, 255, 255), "l", 3, (0, 0, 0)); y += int(size * 1.35)
    for ln in lines_for(l2, size):
        draw_runs(d, 54, y, ln, size, True, (255, 214, 10), "l", 3, (0, 0, 0)); y += int(size * 1.35)
    if not has_logo:
        draw_runs(d, 54, TH - 40, CHANNEL, 34, True, (235, 235, 245), "l")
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
                        "tags": ["Health", "HealthCare", "Nepal", "Shorts"], "categoryId": "27"},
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
    print("raqm:", features.check("raqm"), "| logo:", get_logo() is not None,
          "| pixabay:", bool(os.environ.get("PIXABAY_API_KEY", "").strip()))
    os.makedirs("work", exist_ok=True)
    posted = load_posted()
    topic = pick_topic(posted)
    if not topic:
        raise SystemExit("Sabai topic sakiyo. topics.txt ma naya topic thapnu.")
    print("Topic:", topic)
    data = make_script(topic)
    if not data:
        raise SystemExit("Gemini le script banauna sakena (upar ko status/body herne)")
    voice, bounds = make_voice(data["scenes"])
    prepare_clips(data["scenes"], bounds)
    video = build_video(data["scenes"], voice, bounds)
    th = data.get("thumb") or {}
    icon = th.get("icon") if th.get("icon") in ICONS.split("|") else "heart"
    thumb = make_thumb(icon, str(th.get("l1") or topic), str(th.get("l2") or ""))
    vid, tok = upload(video, data.get("title") or topic,
                      f"{topic}\n\nयो भिडियो सामान्य जानकारीका लागि मात्र हो। स्वास्थ्य समस्या भए डाक्टरसँग सल्लाह लिनुहोस्।\n\nHealthCare+ | Better Health, Brighter Life\n#health #healthcare #nepal #shorts")
    set_thumbnail(vid, tok, thumb)
    if not os.environ.get("TOPIC", "").strip():
        posted.append(topic)
        json.dump(posted[-300:], open("posted.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
