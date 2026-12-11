
import os
import json
import re
import asyncio
import subprocess
import random
import shutil
from pathlib import Path
from datetime import datetime, timezone

from PIL import Image, ImageDraw, ImageFont, ImageFilter
import edge_tts
from gemini_helper import gemini_json

# =========================================================
# RON NEWS REELS - NEPALI + ENGLISH TECH VIDEO GENERATOR
# =========================================================

W, H = 720, 1280
FPS = 30

OUT = Path("output")
WORK = Path("work")

OUT.mkdir(exist_ok=True)
WORK.mkdir(exist_ok=True)

CHANNEL = os.getenv("CHANNEL_NAME", "Tech Info Nepal")
VOICE = os.getenv("TTS_VOICE", "ne-NP-SagarNeural")

PRIVACY = (os.getenv("UPLOAD_PRIVACY", "").strip().lower() or "private")
if PRIVACY not in ("public", "private", "unlisted"):
    PRIVACY = "private"


# =========================================================
# FONT SYSTEM - ENGLISH + NEPALI SUPPORT
# =========================================================

def font(size, bold=False, text=""):

    text = str(text)

    has_nepali = bool(re.search(r'[\u0900-\u097F]', text))

    if has_nepali:
        candidates = [
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
            if bold else
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",

            "/usr/share/fonts/truetype/noto/NotoSansDevanagariUI-Bold.ttf"
            if bold else
            "/usr/share/fonts/truetype/noto/NotoSansDevanagariUI-Regular.ttf",

            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
            if bold else
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        ]

    else:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
            if bold else
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",

            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
            if bold else
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"
        ]

    for path in candidates:
        if os.path.exists(path):
            try:
                if hasattr(ImageFont, "Layout"):
                    return ImageFont.truetype(
                        path,
                        size,
                        layout_engine=ImageFont.Layout.RAQM
                    )

                return ImageFont.truetype(path, size)

            except Exception:
                try:
                    return ImageFont.truetype(path, size)
                except Exception:
                    pass

    return ImageFont.load_default()


# =========================================================
# FFMPEG COMMAND
# =========================================================

def run(cmd):

    p = subprocess.run(
        cmd,
        text=True,
        capture_output=True
    )

    if p.returncode:
        print(p.stderr[-2500:])
        raise RuntimeError(
            "Command failed: " + " ".join(cmd[:4])
        )

    return p.stdout.strip()


# =========================================================
# TOPIC HISTORY
# =========================================================

def load_history():

    try:
        return json.loads(
            Path("topic_history.json").read_text(
                encoding="utf-8"
            )
        )

    except Exception:
        return []


# =========================================================
# GEMINI CONTENT GENERATION
# =========================================================

def make_content(history):

    recent = [
        x.get("topic", "")
        for x in history[-40:]
    ]

    slot = os.getenv("VIDEO_SLOT", "daily")

    prompt = f"""
तिमी नेपाली भाषामा प्रविधि व्याख्या गर्ने अनुभवी YouTube Shorts लेखक हौ।

आजको लागि नयाँ, उपयोगी र रोचक TECH INFORMATION भिडियो बनाऊ।

यस पटकको publishing slot: {slot}

हालै प्रयोग भएका विषय (यी नदोहोर्‍याऊ):
{json.dumps(recent, ensure_ascii=False)}

विषय क्षेत्र:
Cybersecurity awareness, smartphone features, Wi-Fi, internet,
AI, Android, Google tools, social media privacy, 5G/6G,
digital safety, computer technology, useful apps and technology explainers.

महत्त्वपूर्ण:

- कुनै वास्तविक व्यक्तिको अकाउन्ट/डिभाइस ह्याक गर्ने निर्देशन नदेऊ।
- पासवर्ड चोरी, malware, phishing बनाउन चरणबद्ध निर्देशन नदेऊ।
- नबनाइएको नयाँ घटना, तथ्याङ्क, मिति वा अनुसन्धानको दाबी नगर।
- स्थायी/व्याख्यात्मक विषय रोज; तथ्य अनिश्चित भए सामान्य भाषामा भन।
- नेपाली प्राकृतिक र बोलिचालीमा होस्; आवश्यक technical terms English मै राख।
- भिडियो ६०–९० सेकेन्डको बोल्ने समय पुग्ने गरी ८ दृश्य बनाऊ।
- पहिलो ३ सेकेन्डमा बलियो Hook, अन्त्यमा छोटो निष्कर्ष।
- प्रत्येक scene मा १–२ छोटा वाक्य।
- सबै scene को narration जम्मा करिब 130–170 नेपाली शब्द।
- दृश्यको text narration सँग मेल खानुपर्छ।

Reference style:
Dark cinematic technology explainer;
minimal white + violet heading;
center technical infographic;
bottom two-line subtitle.

- Caption 2 छोटा लाइनभित्र अट्ने बनाऊ।
- Highlight मा caption को मुख्य 1–2 शब्द देऊ।
- Visual लाई विषयअनुसार tower, map, phone, radar,
  settings, wifi, signal, chip, ai वा cloud मध्ये छान।
- Title आकर्षक तर भ्रामक नहोस्। Title ७० अक्षरभित्र।
- Description मा छोटो सारांश, 3–5 hashtags
  र स्रोत/थप पढाइका लागि सामान्य विश्वसनीय वेबसाइटको नाम उल्लेख गर।
- बनावटी URL नबनाऊ।
- Tags 8–15 वटा।
- Output JSON मात्र।

JSON ढाँचा:

{{
 "topic":"विषय",
 "title":"YouTube title",
 "description":"YouTube description",
 "tags":["technology","Nepali tech"],
 "scenes":[
   {{
     "heading":"SHORT ENGLISH HEADING",
     "narration":"नेपाली voice-over वाक्यहरू",
     "caption":"छोटो नेपाली subtitle",
     "highlight":"मुख्य शब्द",
     "visual":"phone|wifi|ai|shield|chip|network|cloud|robot"
   }}
 ]
}}
"""

    data = gemini_json(prompt)

    if not isinstance(data, dict) or len(data.get("scenes", [])) < 6:
        raise RuntimeError(
            "Gemini बाट पर्याप्त scenes आएनन्। "
            "GEMINI_API_KEY र quota जाँच्नुहोस्।"
        )

    data["scenes"] = data["scenes"][:8]

    for sc in data["scenes"]:

        for k in (
            "heading",
            "narration",
            "caption",
            "visual",
            "highlight"
        ):
            sc[k] = str(sc.get(k, "")).strip()

        if not sc["narration"]:
            raise RuntimeError(
                "Scene narration खाली आयो।"
            )

    return data


# =========================================================
# TEXT WRAPPING
# =========================================================

def wrap(draw, text, f, maxw):

    lines = []
    cur = ""

    for word in text.split():

        test = (cur + " " + word).strip()

        if draw.textbbox(
            (0, 0),
            test,
            font=f
        )[2] <= maxw or not cur:

            cur = test

        else:
            lines.append(cur)
            cur = word

    if cur:
        lines.append(cur)

    return lines


def centered_text(draw, text, y, f, fill, maxw=650):

    lines = wrap(draw, text, f, maxw)

    for line in lines[:2]:

        box = draw.textbbox(
            (0, 0),
            line,
            font=f
        )

        width = box[2] - box[0]

        draw.text(
            ((W - width) / 2, y),
            line,
            font=f,
            fill=fill
        )

        y += int((box[3] - box[1]) * 1.25)

    return y


# =========================================================
# TECHNICAL INFOGRAPHICS
# =========================================================

def draw_visual(draw, kind, seed=1):

    cx, cy = 360, 590

    violet = (137, 111, 255)
    cyan = (75, 205, 255)
    pale = (205, 220, 255)
    faint = (28, 48, 83)
    panel = (8, 17, 37)

    for x in range(70, 680, 50):
        draw.line(
            (x, 285, x, 850),
            fill=(11, 22, 43),
            width=1
        )

    for y in range(300, 850, 50):
        draw.line(
            (55, y, 665, y),
            fill=(11, 22, 43),
            width=1
        )

    draw.ellipse(
        (115, 345, 605, 835),
        outline=(24, 42, 76),
        width=2
    )

    draw.ellipse(
        (165, 395, 555, 785),
        outline=(19, 34, 64),
        width=2
    )

    if kind in ("tower", "signal", "5g"):

        top = (360, 365)
        base = (270, 790), (450, 790)

        draw.line(
            (top, base[0]),
            fill=pale,
            width=7
        )

        draw.line(
            (top, base[1]),
            fill=pale,
            width=7
        )

        for yy, ww in [
            (455, 65),
            (545, 95),
            (640, 125),
            (735, 155)
        ]:

            draw.line(
                (360-ww, yy, 360+ww, yy),
                fill=cyan,
                width=5
            )

            draw.line(
                (360-ww, yy, 360+ww, yy+55),
                fill=faint,
                width=3
            )

            draw.line(
                (360+ww, yy, 360-ww, yy+55),
                fill=faint,
                width=3
            )

        draw.ellipse(
            (344, 348, 376, 380),
            fill=violet
        )

        for r in (65, 105, 145):
            draw.arc(
                (360-r, 355-r, 360+r, 355+r),
                205,
                335,
                fill=violet,
                width=5
            )

        draw.line(
            (270, 790, 450, 790),
            fill=cyan,
            width=5
        )

        for x, y in [
            (205, 505),
            (510, 570),
            (220, 720),
            (500, 735)
        ]:

            draw.ellipse(
                (x-10, y-10, x+10, y+10),
                fill=violet
            )

            draw.line(
                (360, 520, x, y),
                fill=(40, 78, 125),
                width=2
            )

    elif kind in ("map", "locator", "location"):

        for x in range(110, 620, 75):

            draw.line(
                (
                    x,
                    365,
                    x + random.randint(-35, 35),
                    790
                ),
                fill=(32, 59, 93),
                width=10
            )

        for y in range(390, 790, 75):

            draw.line(
                (
                    105,
                    y,
                    615,
                    y + random.randint(-20, 20)
                ),
                fill=(32, 59, 93),
                width=9
            )

        draw.ellipse(
            (250, 455, 470, 675),
            outline=violet,
            width=5
        )

        draw.ellipse(
            (285, 490, 435, 640),
            outline=cyan,
            width=4
        )

        draw.ellipse(
            (335, 540, 385, 590),
            fill=violet
        )

        draw.polygon(
            [(360, 670), (315, 580), (405, 580)],
            fill=violet
        )

        draw.ellipse(
            (346, 552, 374, 580),
            fill=(245, 248, 255)
        )

        for r in (75, 125):

            draw.arc(
                (360-r, 565-r, 360+r, 565+r),
                200,
                340,
                fill=cyan,
                width=3
            )

    elif kind in ("phone", "settings"):

        draw.rounded_rectangle(
            (245, 330, 475, 835),
            radius=34,
            outline=pale,
            width=7,
            fill=(7, 15, 31)
        )

        draw.rounded_rectangle(
            (263, 375, 457, 790),
            radius=18,
            fill=(12, 27, 54),
            outline=(35, 61, 101),
            width=2
        )

        draw.rounded_rectangle(
            (320, 348, 400, 360),
            radius=6,
            fill=(95, 115, 150)
        )

        draw.text(
            (285, 405),
            "10:42",
            font=font(25, True),
            fill=pale
        )

        for i, (lab, col) in enumerate([
            ("Location", violet),
            ("Wi-Fi", cyan),
            ("Bluetooth", pale),
            ("Privacy", violet)
        ]):

            yy = 475 + i * 72

            draw.rounded_rectangle(
                (282, yy, 438, yy+54),
                radius=13,
                fill=(23, 41, 75)
            )

            draw.ellipse(
                (296, yy+14, 322, yy+40),
                fill=col
            )

            draw.text(
                (333, yy+12),
                lab,
                font=font(19, True, lab),
                fill=pale
            )

            draw.rounded_rectangle(
                (402, yy+17, 426, yy+37),
                radius=10,
                fill=(70, 180, 150)
            )

    elif kind in ("radar", "sensing"):

        for r in (75, 135, 195):

            draw.ellipse(
                (cx-r, cy-r, cx+r, cy+r),
                outline=(43, 73, 117),
                width=3
            )

        draw.line(
            (cx-220, cy, cx+220, cy),
            fill=faint,
            width=2
        )

        draw.line(
            (cx, cy-220, cx, cy+220),
            fill=faint,
            width=2
        )

        draw.pieslice(
            (cx-195, cy-195, cx+195, cy+195),
            255,
            310,
            fill=(70, 80, 190, 70),
            outline=violet
        )

        for x, y in [
            (255, 475),
            (455, 535),
            (300, 730),
            (490, 700),
            (390, 420)
        ]:

            draw.ellipse(
                (x-9, y-9, x+9, y+9),
                fill=cyan
            )

        draw.ellipse(
            (cx-13, cy-13, cx+13, cy+13),
            fill=violet
        )

    elif kind in ("wifi", "network"):

        for r in (85, 145, 205):

            draw.arc(
                (cx-r, cy-r, cx+r, cy+r),
                215,
                325,
                fill=cyan,
                width=11
            )

        draw.ellipse(
            (345, 600, 375, 630),
            fill=violet
        )

        draw.line(
            (360, 620, 360, 745),
            fill=cyan,
            width=10
        )

        for x, y in [
            (215, 475),
            (505, 475),
            (250, 740),
            (470, 740)
        ]:

            draw.ellipse(
                (x-20, y-20, x+20, y+20),
                fill=violet
            )

            draw.line(
                (360, 620, x, y),
                fill=(45, 79, 125),
                width=3
            )

    elif kind in ("ai", "robot", "chip"):

        draw.rounded_rectangle(
            (225, 405, 495, 710),
            radius=35,
            outline=cyan,
            width=7,
            fill=(10, 24, 50)
        )

        for x in range(255, 470, 45):

            draw.line(
                (x, 370, x, 405),
                fill=violet,
                width=5
            )

            draw.line(
                (x, 710, x, 745),
                fill=violet,
                width=5
            )

        for y in range(440, 690, 50):

            draw.line(
                (190, y, 225, y),
                fill=violet,
                width=5
            )

            draw.line(
                (495, y, 530, y),
                fill=violet,
                width=5
            )

        draw.ellipse(
            (285, 500, 335, 550),
            fill=violet
        )

        draw.ellipse(
            (385, 500, 435, 550),
            fill=cyan
        )

        draw.arc(
            (295, 535, 425, 650),
            10,
            170,
            fill=pale,
            width=7
        )

        draw.text(
            (315, 430),
            "AI",
            font=font(36, True, "AI"),
            fill=pale
        )

    else:

        draw.ellipse(
            (240, 420, 480, 660),
            outline=cyan,
            width=8
        )

        draw.arc(
            (200, 380, 520, 700),
            0,
            360,
            fill=violet,
            width=5
        )

        draw.line(
            (360, 395, 360, 685),
            fill=pale,
            width=4
        )

        draw.line(
            (215, 540, 505, 540),
            fill=pale,
            width=4
        )

        draw.ellipse(
            (340, 520, 380, 560),
            fill=violet
        )

    # Floating English data labels

    labels = [
        ("LIVE", (82, 335)),
        ("5G", (550, 390)),
        ("SIGNAL", (70, 790))
    ]

    for lab, (x, y) in labels:

        draw.rounded_rectangle(
            (x, y, x+78, y+30),
            radius=8,
            fill=(12, 25, 50),
            outline=(37, 65, 110),
            width=1
        )

        draw.text(
            (x+9, y+5),
            lab,
            font=font(14, True, lab),
            fill=(135, 154, 195)
        )


# =========================================================
# SCENE IMAGE GENERATOR
# =========================================================

def make_scene(sc, index, total):

    im = Image.new(
        "RGB",
        (W, H),
        (3, 6, 16)
    )

    glow = Image.new(
        "RGBA",
        (W, H),
        (0, 0, 0, 0)
    )

    gd = ImageDraw.Draw(glow)

    gd.ellipse(
        (70, 300, 650, 880),
        fill=(40, 55, 150, 55)
    )

    glow = glow.filter(
        ImageFilter.GaussianBlur(100)
    )

    im = Image.alpha_composite(
        im.convert("RGBA"),
        glow
    ).convert("RGB")

    d = ImageDraw.Draw(im)

    # Cinematic dark gradient

    for y in range(H):

        shade = int(4 + 5*y/H)

        d.line(
            (0, y, W, y),
            fill=(shade, shade+2, shade+10)
        )

    rng = random.Random(index+31)

    for _ in range(75):

        x = rng.randint(15, W-15)
        y = rng.randint(180, 870)

        d.ellipse(
            (x, y, x+2, y+2),
            fill=(24, 37, 65)
        )

    # Top brand and chapter counter

    brand_font = font(
        17,
        True,
        CHANNEL
    )

    d.text(
        (34, 28),
        CHANNEL.upper()[:26],
        font=brand_font,
        fill=(102, 119, 160)
    )

    d.text(
        (W-82, 28),
        f"{index+1:02d}/{total:02d}",
        font=font(17, True),
        fill=(90, 105, 145)
    )

    # Heading

    heading = str(
        sc.get("heading", "TECH EXPLAINER")
    ).strip()[:48]

    hf = font(
        43,
        True,
        heading
    )

    words = heading.split()
    lines = []
    cur = ""

    for word in words:

        test = (cur + " " + word).strip()

        if d.textbbox(
            (0, 0),
            test,
            font=hf
        )[2] < 650 or not cur:

            cur = test

        else:
            lines.append(cur)
            cur = word

    if cur:
        lines.append(cur)

    y = 105

    for li, line in enumerate(lines[:2]):

        parts = line.split(" ", 1)

        if len(parts) == 2:

            b = d.textbbox(
                (0, 0),
                parts[0],
                font=hf
            )

            totalw = d.textbbox(
                (0, 0),
                line,
                font=hf
            )[2]

            x = (W-totalw)//2

            d.text(
                (x, y),
                parts[0],
                font=hf,
                fill=(151, 126, 255)
            )

            d.text(
                (x+b[2]+8, y),
                parts[1],
                font=hf,
                fill=(239, 242, 255)
            )

        else:

            centered_text(
                d,
                line,
                y,
                hf,
                (151, 126, 255),
                650
            )

        y += 58

    # Divider

    d.line(
        (250, 230, 470, 230),
        fill=(70, 62, 155),
        width=2
    )

    # Center infographic

    draw_visual(
        d,
        str(sc.get("visual", "network")).lower(),
        index
    )

    # Subtitle

    caption = str(
        sc.get("caption", "")
    ).strip()

    cf = font(
        29,
        True,
        caption
    )

    d.rectangle(
        (0, 930, W, 1150),
        fill=(4, 8, 20)
    )

    d.line(
        (85, 930, 635, 930),
        fill=(48, 54, 105),
        width=2
    )

    highlight = str(
        sc.get("highlight", "")
    ).strip()

    if highlight and highlight in caption:

        before, after = caption.split(
            highlight,
            1
        )

        chunks = (
            before + "|" + highlight + "|" + after
        ).split("|")

        y = 985

        for chunk in chunks:

            if not chunk:
                continue

            col = (
                (153, 128, 255)
                if chunk == highlight
                else (231, 235, 248)
            )

            centered_text(
                d,
                chunk,
                y,
                cf,
                col,
                630
            )

            y += 42

    else:

        centered_text(
            d,
            caption,
            982,
            cf,
            (231, 235, 248),
            630
        )

    # Footer

    d.text(
        (35, 1215),
        "TECH EXPLAINER",
        font=font(15, True, "TECH EXPLAINER"),
        fill=(75, 89, 135)
    )

    d.text(
        (W-185, 1215),
        "NEPALI • TECH",
        font=font(15, True, "NEPALI • TECH"),
        fill=(75, 89, 135)
    )

    path = WORK / f"scene_{index:02d}.png"

    im.save(path, quality=95)

    return path


# =========================================================
# NEPALI AI VOICE
# =========================================================

async def make_voice(text, path):

    await edge_tts.Communicate(
        text,
        VOICE,
        rate="+5%",
        volume="+0%"
    ).save(str(path))


# =========================================================
# AUDIO / VIDEO DURATION
# =========================================================

def probe_duration(path):

    return float(
        run([
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "csv=p=0",
            str(path)
        ])
    )


# =========================================================
# ORIGINAL TRANSITION SOUND EFFECTS
# =========================================================

def make_sound_bed(path, duration, transition_times):

    import math
    import wave
    import struct

    rate = 22050
    n = int(rate*duration)

    samples = []
    rng = random.Random(2026)

    for i in range(n):

        t = i/rate

        bed = (
            math.sin(2*math.pi*82*t)*0.010
            + math.sin(2*math.pi*123*t)*0.006
            + math.sin(2*math.pi*164*t)*0.003
        )

        fx = 0.0

        for at in transition_times:

            dt = t-at

            if 0 <= dt < 0.42:

                env = math.sin(
                    math.pi*dt/0.42
                )**1.7

                noise = rng.random()*2-1

                sweep = math.sin(
                    2*math.pi*(180+850*dt)*dt
                )

                fx += (
                    noise*0.045 + sweep*0.025
                )*env

        val = max(
            -0.85,
            min(0.85, bed+fx)
        )

        samples.append(
            struct.pack(
                '<h',
                int(val*32767)
            )
        )

    with wave.open(str(path), 'wb') as w:

        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)

        w.writeframes(
            b''.join(samples)
        )


# =========================================================
# VIDEO BUILDER
# =========================================================

def build_video(data):

    images = []
    audios = []
    segments = []
    durations = []

    for i, sc in enumerate(data["scenes"]):

        img = make_scene(
            sc,
            i,
            len(data["scenes"])
        )

        audio = WORK / f"voice_{i:02d}.mp3"

        asyncio.run(
            make_voice(
                sc["narration"],
                audio
            )
        )

        images.append(img)
        audios.append(audio)

        dur = max(
            1.0,
            probe_duration(audio)+0.08
        )

        durations.append(dur)

        seg = WORK / f"segment_{i:02d}.mp4"

        frames = max(
            1,
            int(dur*FPS)
        )

        # Original motion graphics preserved

        if i % 3 == 0:

            zoom = "min(zoom+0.00042,1.055)"
            x = "iw/2-(iw/zoom/2)+sin(on/38)*7"
            y = "ih/2-(ih/zoom/2)"

        elif i % 3 == 1:

            zoom = "max(1.055-on*0.00042,1.0)"
            x = "iw/2-(iw/zoom/2)-sin(on/42)*7"
            y = "ih/2-(ih/zoom/2)"

        else:

            zoom = "1.035"
            x = "iw/2-(iw/zoom/2)+sin(on/35)*12"
            y = "ih/2-(ih/zoom/2)+cos(on/42)*8"

        vf = (
            f"zoompan=z='{zoom}':x='{x}':y='{y}':"
            f"d={frames}:s={W}x{H}:fps={FPS},"
            "eq=contrast=1.06:saturation=1.08,"
            "format=yuv420p"
        )

        run([
            "ffmpeg",
            "-y",
            "-loop", "1",
            "-i", str(img),
            "-i", str(audio),
            "-vf", vf,
            "-t", str(dur),
            "-r", str(FPS),
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "21",
            "-af", "apad=pad_dur=0.08",
            "-c:a", "aac",
            "-b:a", "128k",
            str(seg)
        ])

        segments.append(seg)

    # =====================================================
    # CROSSFADE TRANSITIONS
    # =====================================================

    td = 0.28

    cmd = ["ffmpeg", "-y"]

    for seg in segments:
        cmd += ["-i", str(seg)]

    total = (
        sum(durations)
        - td*(len(segments)-1)
    )

    transition_times = []

    elapsed = durations[0]

    for i in range(1, len(durations)):

        transition_times.append(
            elapsed-td
        )

        elapsed += durations[i]-td

    bed = WORK / "transition_sound_bed.wav"

    make_sound_bed(
        bed,
        total,
        transition_times
    )

    cmd += ["-i", str(bed)]

    filters = []

    lastv = "[0:v]"
    lasta = "[0:a]"

    elapsed = durations[0]

    transitions = [
        "fade",
        "smoothleft",
        "wipeleft",
        "fadeblack",
        "circleopen",
        "smoothright",
        "wipedown"
    ]

    for i in range(1, len(segments)):

        vout = f"[v{i}]"
        aout = f"[a{i}]"

        offset = elapsed-td

        trans = transitions[
            (i-1) % len(transitions)
        ]

        filters.append(
            f"{lastv}[{i}:v]"
            f"xfade=transition={trans}:"
            f"duration={td}:"
            f"offset={max(0, offset):.3f}"
            f"{vout}"
        )

        filters.append(
            f"{lasta}[{i}:a]"
            f"acrossfade=d={td}:c1=tri:c2=tri"
            f"{aout}"
        )

        lastv = vout
        lasta = aout

        elapsed += durations[i]-td

    filters.append(
        f"{lasta}[{len(segments)}:a]"
        "amix=inputs=2:duration=first:"
        "dropout_transition=0,"
        "alimiter=limit=0.95[aout]"
    )

    cmd += [
        "-filter_complex",
        ";".join(filters),
        "-map", lastv,
        "-map", "[aout]",
        "-t", f"{total:.3f}",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "21",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "160k",
        "-movflags", "+faststart",
        str(OUT/"tech_video.mp4")
    ]

    out = OUT / "tech_video.mp4"

    run(cmd)

    # Preserve original first scene as cover

    shutil.copy2(
        images[0],
        OUT/"cover.png"
    )

    return out


# =========================================================
# YOUTUBE OAUTH
# =========================================================

def youtube_token():

    import requests

    r = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": os.environ["YT_CLIENT_ID"],
            "client_secret": os.environ["YT_CLIENT_SECRET"],
            "refresh_token": os.environ["YT_REFRESH_TOKEN"],
            "grant_type": "refresh_token"
        },
        timeout=40
    )

    if r.status_code != 200:

        raise RuntimeError(
            "YouTube OAuth refresh failed: "
            + r.text[:500]
        )

    return r.json()["access_token"]


# =========================================================
# YOUTUBE UPLOAD
# =========================================================

def upload_video(path, data):

    import requests

    title = (
        data.get("title")
        or data.get("topic")
        or "Nepali Tech Information"
    ).strip()

    if "#Shorts" not in title:
        title += " #Shorts"

    desc = (
        data.get("description") or ""
    ).strip()

    if not desc:

        desc = (
            f"{data.get('topic', 'Tech Information')} "
            "बारे नेपालीमा छोटो जानकारी।"
        )

    if "#Shorts" not in desc:

        desc += (
            "\n\n#Shorts #NepaliTech #Technology"
        )

    tags = [
        str(t)[:30]
        for t in data.get("tags", [])[:15]
    ]

    meta = {
        "snippet": {
            "title": title[:100],
            "description": desc[:5000],
            "tags": tags,
            "categoryId": "28"
        },
        "status": {
            "privacyStatus": PRIVACY,
            "selfDeclaredMadeForKids": False
        }
    }

    token = youtube_token()

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "X-Upload-Content-Type": "video/mp4",
        "X-Upload-Content-Length": str(path.stat().st_size)
    }

    r = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos"
        "?uploadType=resumable&part=snippet,status",
        headers=headers,
        json=meta,
        timeout=60
    )

    if r.status_code not in (200, 201):

        raise RuntimeError(
            "YouTube upload session failed: "
            + r.text[:600]
        )

    upload_url = r.headers.get("Location")

    if not upload_url:

        raise RuntimeError(
            "YouTube upload URL प्राप्त भएन।"
        )

    with path.open("rb") as f:

        u = requests.put(
            upload_url,
            data=f,
            headers={
                "Content-Type": "video/mp4"
            },
            timeout=900
        )

    if u.status_code not in (200, 201):

        raise RuntimeError(
            "YouTube video upload failed: "
            + u.text[:800]
        )

    result = u.json()

    print(
        "UPLOAD SUCCESS:",
        result.get("id"),
        "TITLE:",
        title
    )


# =========================================================
# MAIN
# =========================================================

def main():

    print("="*55)
    print("RON NEWS REELS")
    print("NEPALI + ENGLISH TECH VIDEO GENERATOR")
    print("="*55)

    history = load_history()

    data = make_content(history)

    print(
        "TOPIC:",
        data.get("topic")
    )

    video = build_video(data)

    upload_video(
        video,
        data
    )

    history.append({
        "topic": data.get("topic", ""),
        "date": datetime.now(
            timezone.utc
        ).isoformat()
    })

    Path("topic_history.json").write_text(
        json.dumps(
            history[-100:],
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print(
        "DONE:",
        video
    )


if __name__ == "__main__":
    main()
