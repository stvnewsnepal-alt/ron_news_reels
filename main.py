
import os
import json
import asyncio
import subprocess
import random
import time
import requests

from pathlib import Path
from datetime import datetime, timezone
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import edge_tts

from gemini_helper import gemini_json


# ==================================================
# RON NEWS REELS - NEPALI TECH VIDEO AUTOMATION
# ==================================================

W, H = 720, 1280
FPS = 30

OUT = Path("output")
WORK = Path("work")

OUT.mkdir(exist_ok=True)
WORK.mkdir(exist_ok=True)

CHANNEL = os.getenv("CHANNEL_NAME", "Tech Info Nepal")
VOICE = os.getenv("TTS_VOICE", "ne-NP-SagarNeural")

# Safe default: PRIVATE
PRIVACY = (
    os.getenv("UPLOAD_PRIVACY", "").strip().lower()
    or os.getenv("YOUTUBE_PRIVACY", "").strip().lower()
    or "private"
)

if PRIVACY not in ("public", "private", "unlisted"):
    print("Invalid upload privacy. Using PRIVATE.")
    PRIVACY = "private"


# ==================================================
# COMMAND RUNNER
# ==================================================

def run(cmd):

    p = subprocess.run(
        cmd,
        text=True,
        capture_output=True
    )

    if p.returncode != 0:

        print("COMMAND ERROR:")
        print(p.stderr[-3000:])

        raise RuntimeError(
            "Command failed: " + " ".join(cmd[:5])
        )

    return p.stdout.strip()


# ==================================================
# TOPIC HISTORY
# ==================================================

def load_history():

    try:

        data = json.loads(
            Path("topic_history.json").read_text(
                encoding="utf-8"
            )
        )

        return data if isinstance(data, list) else []

    except Exception:
        return []


# ==================================================
# GEMINI CONTENT GENERATION
# ==================================================

def make_content(history):

    recent = [
        x.get("topic", "")
        for x in history[-40:]
        if isinstance(x, dict)
    ]

    slot = os.getenv("VIDEO_SLOT", "daily")

    prompt = f"""
तिमी नेपाली भाषामा प्रविधि व्याख्या गर्ने अनुभवी
YouTube Shorts लेखक हौ।

आजको लागि नयाँ, उपयोगी र रोचक TECH INFORMATION
भिडियो बनाऊ।

Publishing slot: {slot}

हालै प्रयोग भएका विषय:
{json.dumps(recent, ensure_ascii=False)}

विषय क्षेत्र:
Cybersecurity awareness, smartphone features, Wi-Fi,
internet, AI, Android, Google tools, social media privacy,
5G/6G, digital safety, computer technology, useful apps.

महत्त्वपूर्ण:

- कुनै वास्तविक व्यक्तिको अकाउन्ट वा डिभाइस ह्याक गर्ने
निर्देशन नदेऊ।
- Password चोरी, malware वा phishing बनाउने
चरणबद्ध निर्देशन नदेऊ।
- नबनाइएको घटना, तथ्याङ्क वा अनुसन्धानको दाबी नगर।
- स्थायी र व्याख्यात्मक विषय रोज।
- नेपाली प्राकृतिक र बोलिचालीमा होस्।
- आवश्यक Technical Terms English मै राख।
- भिडियो ६० देखि ९० सेकेन्डको बनाऊ।
- जम्मा ८ वटा Scenes बनाऊ।
- पहिलो ३ सेकेन्डमा बलियो Hook राख।
- अन्त्यमा छोटो निष्कर्ष राख।
- प्रत्येक Scene मा १–२ छोटा वाक्य राख।
- सबै narration जम्मा करिब 130–170 नेपाली शब्द होस्।
- दृश्यको text narration सँग मेल खानुपर्छ।
- Title आकर्षक तर भ्रामक नहोस्।
- Title ७० अक्षरभित्र राख।
- Description मा छोटो सारांश, 3–5 hashtags
र विश्वसनीय वेबसाइटको नाम राख।
- बनावटी URL नबनाऊ।
- Tags 8–15 वटा राख।
- JSON मात्र Output गर।

JSON FORMAT:

{{
 "topic":"विषय",
 "title":"YouTube title",
 "description":"YouTube description",
 "tags":["technology","Nepali tech"],
 "scenes":[
   {{
     "heading":"SHORT ENGLISH HEADING",
     "narration":"नेपाली voice-over",
     "caption":"छोटो नेपाली subtitle",
     "visual":"phone|wifi|ai|shield|chip|network|cloud|robot"
   }}
 ]
}}
"""

    data = gemini_json(prompt)

    if not isinstance(data, dict):
        raise RuntimeError("Gemini JSON object आएन।")

    scenes = data.get("scenes", [])

    if not isinstance(scenes, list) or len(scenes) < 6:
        raise RuntimeError(
            "Gemini बाट पर्याप्त scenes आएनन्।"
        )

    data["scenes"] = scenes[:8]

    for sc in data["scenes"]:

        if not isinstance(sc, dict):
            raise RuntimeError("Invalid scene format.")

        for key in (
            "heading",
            "narration",
            "caption",
            "visual"
        ):

            sc[key] = str(
                sc.get(key, "")
            ).strip()

        if not sc["narration"]:
            raise RuntimeError(
                "Scene narration खाली आयो।"
            )

        if not sc["caption"]:
            sc["caption"] = sc["narration"][:100]

        if not sc["heading"]:
            sc["heading"] = "TECH INFORMATION"

        if sc["visual"] not in (
            "phone", "wifi", "ai", "shield",
            "chip", "network", "cloud", "robot"
        ):
            sc["visual"] = "chip"

    if not data.get("topic"):
        raise RuntimeError("Topic खाली आयो।")

    print("CONTENT GENERATED SUCCESSFULLY")

    return data


# ==================================================
# FONT SYSTEM
# ==================================================

def font(size, bold=False):

    candidates = [

        "/usr/share/fonts/truetype/noto/"
        + (
            "NotoSansDevanagari-Bold.ttf"
            if bold else
            "NotoSansDevanagari-Regular.ttf"
        ),

        "/usr/share/fonts/truetype/noto/"
        + (
            "NotoSansDevanagariUI-Bold.ttf"
            if bold else
            "NotoSansDevanagariUI-Regular.ttf"
        ),

        "/usr/share/fonts/truetype/dejavu/"
        + (
            "DejaVuSans-Bold.ttf"
            if bold else
            "DejaVuSans.ttf"
        )
    ]

    for p in candidates:

        if os.path.exists(p):

            return ImageFont.truetype(p, size)

    return ImageFont.load_default()


# ==================================================
# TEXT WRAPPER
# ==================================================

def wrap(draw, text, f, maxw):

    lines = []
    cur = ""

    for word in text.split():

        test = (cur + " " + word).strip()

        if (
            draw.textbbox((0, 0), test, font=f)[2] <= maxw
            or not cur
        ):

            cur = test

        else:

            lines.append(cur)
            cur = word

    if cur:
        lines.append(cur)

    return lines


# ==================================================
# TECH VISUALS
# ==================================================

def draw_visual(draw, kind):

    cx, cy = 360, 535

    draw.ellipse(
        (145, 320, 575, 750),
        outline=(35, 85, 160),
        width=4
    )

    draw.ellipse(
        (185, 360, 535, 710),
        outline=(22, 55, 105),
        width=3
    )

    col = (58, 205, 255)

    if kind == "phone":

        draw.rounded_rectangle(
            (270, 365, 450, 690),
            radius=28,
            outline=col,
            width=9
        )

        draw.rounded_rectangle(
            (290, 405, 430, 645),
            radius=12,
            fill=(15, 35, 70)
        )

        draw.ellipse(
            (348, 660, 372, 684),
            fill=col
        )

    elif kind in ("wifi", "network"):

        for r in (75, 125, 175):

            draw.arc(
                (cx-r, cy-r, cx+r, cy+r),
                215, 325,
                fill=col,
                width=12
            )

        draw.ellipse(
            (345, 570, 375, 600),
            fill=col
        )

        draw.line(
            (360, 590, 360, 680),
            fill=col,
            width=10
        )

    elif kind == "shield":

        pts = [
            (360, 350),
            (500, 405),
            (480, 590),
            (360, 700),
            (240, 590),
            (220, 405)
        ]

        draw.polygon(
            pts,
            outline=col,
            fill=(15, 45, 85),
            width=8
        )

        draw.line(
            (300, 520, 345, 565, 430, 460),
            fill=(100, 255, 190),
            width=18
        )

    elif kind in ("ai", "robot"):

        draw.rounded_rectangle(
            (245, 390, 475, 640),
            radius=48,
            outline=col,
            width=10
        )

        draw.ellipse(
            (295, 475, 335, 515),
            fill=(100, 255, 210)
        )

        draw.ellipse(
            (385, 475, 425, 515),
            fill=(100, 255, 210)
        )

        draw.arc(
            (310, 500, 410, 590),
            15, 165,
            fill=col,
            width=8
        )

        draw.line(
            (360, 390, 360, 335),
            fill=col,
            width=8
        )

        draw.ellipse(
            (345, 315, 375, 345),
            fill=col
        )

    elif kind == "chip":

        draw.rounded_rectangle(
            (260, 405, 460, 625),
            radius=22,
            outline=col,
            width=10
        )

        for x in range(280, 441, 40):

            draw.line(
                (x, 370, x, 405),
                fill=col,
                width=8
            )

            draw.line(
                (x, 625, x, 660),
                fill=col,
                width=8
            )

        for y in range(430, 601, 40):

            draw.line(
                (225, y, 260, y),
                fill=col,
                width=8
            )

            draw.line(
                (460, y, 495, y),
                fill=col,
                width=8
            )

        draw.text(
            (300, 490),
            "AI",
            font=font(72, True),
            fill=(220, 245, 255)
        )

    else:

        draw.ellipse(
            (260, 420, 460, 620),
            outline=col,
            width=10
        )

        draw.arc(
            (210, 370, 510, 670),
            0, 360,
            fill=col,
            width=8
        )

        draw.line(
            (360, 390, 360, 650),
            fill=col,
            width=6
        )

        draw.line(
            (230, 520, 490, 520),
            fill=col,
            width=6
        )


# ==================================================
# SCENE IMAGE GENERATOR
# ==================================================

def make_scene(sc, index, total):

    im = Image.new(
        "RGB",
        (W, H),
        (5, 9, 22)
    )

    glow = Image.new(
        "RGBA",
        (W, H),
        (0, 0, 0, 0)
    )

    gd = ImageDraw.Draw(glow)

    gd.ellipse(
        (100, 250, 620, 820),
        fill=(0, 90, 180, 75)
    )

    glow = glow.filter(
        ImageFilter.GaussianBlur(90)
    )

    im = Image.alpha_composite(
        im.convert("RGBA"),
        glow
    ).convert("RGB")

    d = ImageDraw.Draw(im)

    # Background circuit pattern
    for x in range(30, W, 90):

        d.line(
            (x, 0, x, 150),
            fill=(12, 28, 55),
            width=2
        )

    d.text(
        (38, 35),
        CHANNEL.upper(),
        font=font(22, True),
        fill=(100, 180, 220)
    )

    d.text(
        (W-110, 35),
        f"{index+1:02d}/{total:02d}",
        font=font(22, True),
        fill=(100, 120, 155)
    )

    heading = sc["heading"][:42]
    hf = font(48, True)

    lines = wrap(d, heading, hf, 640)

    y = 115

    for line in lines[:2]:

        box = d.textbbox(
            (0, 0),
            line,
            font=hf
        )

        d.text(
            ((W-(box[2]-box[0]))/2, y),
            line,
            font=hf,
            fill=(245, 248, 255)
        )

        y += 62

    draw_visual(
        d,
        sc.get("visual", "chip").lower()
    )

    # Subtitle panel
    d.rounded_rectangle(
        (32, 865, 688, 1160),
        radius=28,
        fill=(10, 18, 38),
        outline=(35, 75, 125),
        width=2
    )

    cf = font(34, True)

    lines = wrap(
        d,
        sc["caption"],
        cf,
        590
    )

    y = 900

    for line in lines[:5]:

        box = d.textbbox(
            (0, 0),
            line,
            font=cf
        )

        d.text(
            ((W-(box[2]-box[0]))/2, y),
            line,
            font=cf,
            fill=(245, 247, 255)
        )

        y += 55

    d.text(
        (40, 1215),
        "TECH EXPLAINER  •  NEPALI",
        font=font(18, True),
        fill=(75, 125, 175)
    )

    path = WORK / f"scene_{index:02d}.png"

    im.save(path)

    return path


# ==================================================
# NEPALI VOICE GENERATOR
# ==================================================

async def make_voice(text, path):

    communicate = edge_tts.Communicate(
        text,
        VOICE,
        rate="+5%",
        volume="+0%"
    )

    await communicate.save(str(path))


# ==================================================
# AUDIO DURATION
# ==================================================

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


# ==================================================
# VIDEO BUILDER
# ==================================================

def build_video(data):

    images = []
    audios = []

    for i, sc in enumerate(data["scenes"]):

        print(
            f"Creating scene {i+1}/{len(data['scenes'])}"
        )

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

    segments = []

    for i, (img, aud) in enumerate(
        zip(images, audios)
    ):

        dur = probe_duration(aud) + 0.15

        seg = WORK / f"segment_{i:02d}.mp4"

        frames = max(
            1,
            int(dur * FPS)
        )

        vf = (
            f"zoompan=z='min(zoom+0.00035,1.035)'"
            f":d={frames}:s={W}x{H}:fps={FPS},"
            "format=yuv420p"
        )

        run([
            "ffmpeg",
            "-y",
            "-loop", "1",
            "-i", str(img),
            "-i", str(aud),
            "-vf", vf,
            "-t", str(dur),
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "22",
            "-c:a", "aac",
            "-b:a", "128k",
            "-shortest",
            str(seg)
        ])

        segments.append(seg)

    concat = WORK / "concat.txt"

    concat.write_text(
        "".join(
            f"file '{p.resolve()}'\n"
            for p in segments
        ),
        encoding="utf-8"
    )

    out = OUT / "tech_video.mp4"

    run([
        "ffmpeg",
        "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(concat),
        "-c", "copy",
        "-movflags", "+faststart",
        str(out)
    ])

    # Save cover image
    from shutil import copy2

    copy2(
        images[0],
        OUT / "cover.png"
    )

    print("VIDEO CREATED:", out)

    return out


# ==================================================
# YOUTUBE OAUTH TOKEN
# ==================================================

def youtube_token():

    required = [
        "YT_CLIENT_ID",
        "YT_CLIENT_SECRET",
        "YT_REFRESH_TOKEN"
    ]

    missing = [
        key for key in required
        if not os.getenv(key, "").strip()
    ]

    if missing:

        raise RuntimeError(
            "Missing GitHub Secrets: "
            + ", ".join(missing)
        )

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
            + r.text[:700]
        )

    token = r.json().get("access_token")

    if not token:
        raise RuntimeError(
            "Google ले access token दिएन।"
        )

    return token


# ==================================================
# YOUTUBE VIDEO UPLOAD
# ==================================================

def upload_video(path, data):

    if not path.exists():
        raise RuntimeError("Video file भेटिएन।")

    if path.stat().st_size == 0:
        raise RuntimeError("Video file खाली छ।")

    title = (
        data.get("title")
        or data.get("topic")
        or "Nepali Tech Information"
    ).strip()

    if "#Shorts" not in title:
        title += " #Shorts"

    title = title[:100]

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

    # IMPORTANT: Never send an empty privacy status.
    privacy = (
        os.getenv("UPLOAD_PRIVACY", "").strip().lower()
        or os.getenv("YOUTUBE_PRIVACY", "").strip().lower()
        or "private"
    )

    if privacy not in (
        "public",
        "private",
        "unlisted"
    ):
        privacy = "private"

    meta = {
        "snippet": {
            "title": title,
            "description": desc[:5000],
            "tags": tags,
            "categoryId": "28"
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False
        }
    }

    print("YouTube privacy:", privacy)
    print("Getting YouTube access token...")

    token = youtube_token()

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "X-Upload-Content-Type": "video/mp4",
        "X-Upload-Content-Length": str(
            path.stat().st_size
        )
    }

    session_url = (
        "https://www.googleapis.com/upload/youtube/v3/videos"
        "?uploadType=resumable&part=snippet,status"
    )

    print("Starting YouTube upload session...")

    r = requests.post(
        session_url,
        headers=headers,
        json=meta,
        timeout=60
    )

    if r.status_code not in (200, 201):

        raise RuntimeError(
            "YouTube upload session failed: "
            + r.text[:1000]
        )

    upload_url = r.headers.get("Location")

    if not upload_url:

        raise RuntimeError(
            "YouTube upload URL प्राप्त भएन।"
        )

    print("Uploading video...")

    with path.open("rb") as f:

        u = requests.put(
            upload_url,
            data=f,
            headers={
                "Content-Type": "video/mp4"
            },
            timeout=(30, 900)
        )

    if u.status_code not in (200, 201):

        raise RuntimeError(
            "YouTube video upload failed: "
            + u.text[:1000]
        )

    result = u.json()

    video_id = result.get("id")

    if not video_id:
        raise RuntimeError(
            "Upload response मा Video ID भेटिएन।"
        )

    print("=" * 45)
    print("YOUTUBE UPLOAD SUCCESS")
    print("VIDEO ID:", video_id)
    print("TITLE:", title)
    print("PRIVACY:", privacy)
    print(
        "VIDEO URL:",
        f"https://www.youtube.com/watch?v={video_id}"
    )
    print("=" * 45)

    return video_id


# ==================================================
# MAIN AUTOMATION
# ==================================================

def main():

    print("=" * 50)
    print("RON NEWS REELS")
    print("NEPALI TECH VIDEO AUTOMATION")
    print("=" * 50)

    print("Channel:", CHANNEL)
    print("Voice:", VOICE)
    print("Upload privacy:", PRIVACY)

    history = load_history()

    # Generate content
    data = make_content(history)

    print("TOPIC:", data.get("topic"))

    # Build video
    video = build_video(data)

    # Upload video
    video_id = upload_video(
        video,
        data
    )

    # Update history only after successful upload
    history.append({
        "topic": data.get("topic", ""),
        "date": datetime.now(
            timezone.utc
        ).isoformat(),
        "youtube_id": video_id
    })

    Path("topic_history.json").write_text(
        json.dumps(
            history[-100:],
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print("=" * 50)
    print("AUTOMATION COMPLETED SUCCESSFULLY")
    print("VIDEO:", video)
    print("YOUTUBE ID:", video_id)
    print("=" * 50)


if __name__ == "__main__":

    main()
