import os
import re
import json
import random
import asyncio
import time
import subprocess
import urllib.parse
import shutil
from pathlib import Path

import requests
import edge_tts
import numpy as np

from PIL import (
    Image, ImageDraw, ImageFont, ImageOps, ImageEnhance,
    ImageFilter
)

from moviepy.editor import (
    ImageClip,
    AudioFileClip,
    CompositeVideoClip,
    CompositeAudioClip
)

# =====================================================
# RON NEWS REELS - NEPALI STORY SHORTS
# =====================================================

W, H, FPS = 1080, 1920, 30

OUTPUT = "out.mp4"
GAP = 0.35
TRANSITION = 0.40

VOICE = os.environ.get(
    "NEPALI_VOICE",
    "ne-NP-HemkalaNeural"
)

VOICE_RATE = "-5%"

FONT_CANDIDATES = [
    "Mukta-Bold.ttf",
    "NotoSansDevanagari-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
]

GREEN = (60, 213, 85)
BAND = 300

STYLE = (
    "cinematic 3D animated movie style, "
    "highly detailed, expressive characters, "
    "beautiful environment, realistic lighting, "
    "professional color grading, vertical 9:16 composition, "
    "no text, no watermark"
)

GEMINI_MODELS = [
    os.environ.get("GEMINI_MODEL", "gemini-3.8-flash"),
    "gemini-3.5-flash-lite"
]

TOPICS = [
    "a poor student who failed but never gave up",
    "a mother who sacrificed everything for her child",
    "a farmer whose hard work finally paid off",
    "a young man who lost everything and started again",
    "a teacher who changed one student's life",
    "a friend who helped in the darkest time",
    "a village boy who became successful in the city",
    "a lesson about time, patience and discipline",
    "a poor family that found happiness through kindness",
    "a hardworking girl who achieved her dream"
]

API_KEY = os.environ.get("GEMINI_API_KEY", "")


# =====================================================
# FONTS
# =====================================================

def get_font(size):
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                # RAQM helps render joined Devanagari characters correctly.
                layout = getattr(ImageFont, "Layout", None)
                if layout and hasattr(layout, "RAQM"):
                    return ImageFont.truetype(
                        path, size, layout_engine=layout.RAQM
                    )
                return ImageFont.truetype(path, size)
            except Exception:
                pass

    raise RuntimeError(
        "Nepali font not found. Install fonts-noto-core "
        "or add Mukta-Bold.ttf to the repository."
    )


# =====================================================
# GEMINI STORY GENERATION
# =====================================================

def extract_json(text):
    text = text.strip()
    text = re.sub(
        r"^```(?:json)?\s*",
        "",
        text,
        flags=re.I
    )
    text = re.sub(r"\s*```$", "", text)

    start = text.find("{")
    end = text.rfind("}")

    if start < 0 or end < 0:
        raise ValueError("Gemini did not return JSON")

    return json.loads(text[start:end + 1])


def validate_story(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid story format")

    if not data.get("title"):
        raise ValueError("Story title missing")

    scenes = data.get("scenes")

    if not isinstance(scenes, list) or len(scenes) != 8:
        raise ValueError("Story must contain exactly 8 scenes")

    for scene in scenes:
        if not scene.get("text"):
            raise ValueError("Scene narration missing")
        if not scene.get("image"):
            raise ValueError("Scene image prompt missing")

    return data


def make_story():
    if not API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY is missing in GitHub Secrets"
        )

    topic = random.choice(TOPICS)

    prompt = f"""
Create an emotional and engaging Nepali motivational story.

TOPIC: {topic}

IMPORTANT RULES:
1. Write in natural spoken Nepali.
2. Use Devanagari script.
3. Total narration must be approximately 95-105 Nepali words.
4. Divide the story into exactly 8 scenes.
5. First scene must have a powerful hook.
6. Maintain the same main character throughout.
7. Give the story an emotional ending and a meaningful lesson.
8. Image prompts must be written in English.
9. Character appearance must remain consistent in all scenes.

Return ONLY valid JSON in this format:
{{
  "title": "नेपाली शीर्षक",
  "character": "English description of main character",
  "scenes": [
    {{
      "text": "नेपाली narration",
      "image": "Detailed English cinematic image description"
    }}
  ]
}}
"""

    last_error = None

    for model in GEMINI_MODELS:
        url = (
            "https://generativelanguage.googleapis.com/"
            f"v1beta/models/{model}:generateContent"
        )

        try:
            response = requests.post(
                url,
                params={"key": API_KEY},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {
                        "temperature": 0.85,
                        "responseMimeType": "application/json"
                    }
                },
                timeout=120
            )

            if response.status_code in (404, 429, 503):
                print(
                    "Gemini model unavailable or busy:",
                    model,
                    response.status_code
                )
                last_error = response.text[:500]
                continue

            response.raise_for_status()
            result = response.json()
            candidates = result.get("candidates", [])

            if not candidates:
                raise ValueError("Gemini returned no candidates")

            parts = candidates[0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
            story = validate_story(extract_json(text))

            print("Story generated using:", model)
            return story

        except Exception as error:
            last_error = str(error)
            print("Gemini error:", model, last_error[:300])

    raise RuntimeError(
        f"All Gemini models failed: {last_error}"
    )


# =====================================================
# IMAGE GENERATION WITH OFFLINE FALLBACK
# =====================================================

def make_fallback_image(path, previous_image=None, seed=1):
    """
    Never stop the whole video just because the image provider fails.
    If a previous scene image exists, reuse it with a different crop/tone.
    Otherwise create a local cinematic background with Pillow.
    """
    random.seed(seed)

    if previous_image and os.path.exists(previous_image):
        try:
            img = Image.open(previous_image).convert("RGB")
            img = ImageOps.fit(
                img,
                (W, H),
                method=Image.Resampling.LANCZOS,
                centering=(
                    random.uniform(0.35, 0.65),
                    random.uniform(0.35, 0.65)
                )
            )
            img = ImageEnhance.Brightness(img).enhance(
                random.uniform(0.78, 1.12)
            )
            img = ImageEnhance.Color(img).enhance(
                random.uniform(0.75, 1.20)
            )
            img = img.filter(ImageFilter.GaussianBlur(radius=0.4))
            img.save(path, "JPEG", quality=90)
            print(
                "WARNING: Image service failed. "
                "Using a variation of the previous scene image:",
                path
            )
            return path
        except Exception as error:
            print("Previous-image fallback failed:", str(error)[:150])

    # Local-only fallback: a cinematic sky and landscape.
    top = tuple(random.choice([
        (18, 27, 62), (28, 35, 75), (42, 28, 64), (14, 48, 67)
    ]))
    bottom = tuple(random.choice([
        (214, 105, 61), (160, 83, 70), (74, 93, 105), (95, 70, 93)
    ]))

    img = Image.new("RGB", (W, H))
    draw = ImageDraw.Draw(img)

    for y in range(H):
        ratio = y / max(1, H - 1)
        color = tuple(
            int(top[i] * (1 - ratio) + bottom[i] * ratio)
            for i in range(3)
        )
        draw.line((0, y, W, y), fill=color)

    # Sun / moon glow.
    cx = random.randint(W // 3, 2 * W // 3)
    cy = random.randint(H // 3, H // 2)
    radius = random.randint(100, 190)
    draw.ellipse(
        (cx-radius, cy-radius, cx+radius, cy+radius),
        fill=(245, 183, 112)
    )

    # Distant hills and foreground silhouettes.
    draw.polygon(
        [(0, int(H*0.64)), (int(W*0.25), int(H*0.48)),
         (int(W*0.48), int(H*0.66)), (int(W*0.72), int(H*0.50)),
         (W, int(H*0.65)), (W, H), (0, H)],
        fill=(37, 43, 57)
    )
    draw.polygon(
        [(0, int(H*0.78)), (int(W*0.30), int(H*0.67)),
         (int(W*0.58), int(H*0.80)), (int(W*0.82), int(H*0.68)),
         (W, int(H*0.76)), (W, H), (0, H)],
        fill=(17, 25, 36)
    )

    img = img.filter(ImageFilter.GaussianBlur(radius=1.2))
    img.save(path, "JPEG", quality=90)
    print(
        "WARNING: Image service unavailable. "
        "Created a local fallback background:",
        path
    )
    return path


def get_image(prompt, path, previous_image=None):
    full_prompt = f"{prompt}. {STYLE}"

    encoded = urllib.parse.quote(full_prompt, safe="")
    base_url = "https://image.pollinations.ai/prompt/" + encoded

    # Vary seeds and cache-busting values between retries.
    for attempt in range(1, 7):
        seed = random.randint(1, 999999)
        params = {
            "width": W,
            "height": H,
            "nologo": "true",
            "seed": seed
        }

        try:
            print(f"Image request attempt {attempt}/6")

            response = requests.get(
                base_url,
                params=params,
                headers={
                    "User-Agent": "Mozilla/5.0 (compatible; RonNewsReels/1.0)",
                    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"
                },
                timeout=(30, 180)
            )

            content_type = response.headers.get(
                "content-type", ""
            ).lower()

            if response.status_code == 200 and "image" in content_type:
                temp_path = path + ".download"

                with open(temp_path, "wb") as file:
                    file.write(response.content)

                try:
                    img = Image.open(temp_path).convert("RGB")
                    img = ImageOps.fit(
                        img,
                        (W, H),
                        method=Image.Resampling.LANCZOS
                    )
                    img = ImageEnhance.Contrast(img).enhance(1.08)
                    img = ImageEnhance.Color(img).enhance(1.10)
                    img.save(path, "JPEG", quality=92)
                    os.remove(temp_path)

                    print("Image generated:", path)
                    return path

                except Exception:
                    if os.path.exists(temp_path):
                        os.remove(temp_path)
                    raise

            print(
                "Image service response:",
                response.status_code,
                content_type,
                response.text[:120] if "text" in content_type else ""
            )

        except Exception as error:
            print(
                "Image retry",
                attempt,
                str(error)[:180]
            )

        if attempt < 6:
            time.sleep(min(8 * attempt, 30))

    # IMPORTANT: do not raise an error here; continue video creation.
    return make_fallback_image(
        path,
        previous_image=previous_image,
        seed=random.randint(1, 999999)
    )


# =====================================================
# NEPALI AI VOICE
# =====================================================

async def make_voice(text, path):
    try:
        await edge_tts.Communicate(
            text,
            VOICE,
            rate=VOICE_RATE
        ).save(path)
    except Exception as error:
        print("Primary voice failed:", str(error)[:150])
        print("Trying Sagar voice.")
        await edge_tts.Communicate(
            text,
            "ne-NP-SagarNeural",
            rate=VOICE_RATE
        ).save(path)


def to_wav(mp3, wav):
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", mp3,
            "-ar", "44100", "-ac", "2", wav
        ],
        check=True,
        capture_output=True
    )


# =====================================================
# WORD HIGHLIGHT CAPTIONS
# =====================================================

def make_chunks(words):
    chunks = []
    current = []

    for word in words:
        current.append(word)
        if len(current) >= 3 or word[-1] in "।.,?!":
            chunks.append(current)
            current = []

    if current:
        chunks.append(current)

    return chunks


def caption_img(chunk, active):
    size = 66

    while True:
        font = get_font(size)
        space = font.getlength(" ")
        widths = [font.getlength(word) for word in chunk]
        total = (
            sum(widths)
            + space * (len(chunk) - 1)
            + 24 * len(chunk)
        )

        if total <= W - 70 or size <= 28:
            break
        size -= 4

    img = Image.new("RGBA", (W, BAND), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    x = (W - total) / 2
    cy = BAND // 2

    for index, word in enumerate(chunk):
        word_width = widths[index]
        box_width = word_width + 24

        if index == active:
            draw.rounded_rectangle(
                [
                    x,
                    cy - size * 0.72,
                    x + box_width,
                    cy + size * 0.72
                ],
                radius=16,
                fill=GREEN
            )

        draw.text(
            (x + 14, cy + 3),
            word,
            font=font,
            fill=(0, 0, 0, 150),
            anchor="lm"
        )

        draw.text(
            (x + 12, cy),
            word,
            font=font,
            fill="white",
            anchor="lm",
            stroke_width=5,
            stroke_fill="black"
        )

        x += box_width + space

    return np.array(img)


# =====================================================
# TRANSITIONS
# =====================================================

def ease(value):
    value = min(max(value, 0.0), 1.0)
    return value * value * (3 - 2 * value)


def make_pos(length, enter, leave):
    def pos(t):
        x = 0.0

        if enter and t < TRANSITION:
            x = -W + W * ease(t / TRANSITION)

        if leave and t > length - TRANSITION:
            x = W * ease(
                (t - (length - TRANSITION)) / TRANSITION
            )

        return (int(x), 0)

    return pos


# =====================================================
# BUILD EACH SCENE
# =====================================================

def build_scene(index, total_scenes, text, image_path, audio):
    enter = index > 0
    leave = index < total_scenes - 1

    offset = TRANSITION if enter else 0.0
    audio_duration = audio.duration
    duration = audio_duration + GAP
    length = duration + offset

    bg = (
        ImageClip(image_path)
        .set_duration(length)
        .resize(lambda t: 1 + 0.045 * t / length)
        .set_position("center")
    )

    layers = [bg]
    words = text.split()

    if not words:
        raise ValueError("Empty scene narration")

    weights = [
        max(1, len(word) + 1)
        + (3 if word[-1] in "।.,?!" else 0)
        for word in words
    ]

    scale = audio_duration / sum(weights)
    current_time = offset
    word_index = 0

    for chunk in make_chunks(words):
        for active_index in range(len(chunk)):
            word_duration = weights[word_index] * scale
            arr = caption_img(chunk, active_index)

            layers.append(
                ImageClip(arr)
                .set_start(current_time)
                .set_duration(word_duration)
                .set_position((0, H // 2 - BAND // 2))
            )

            current_time += word_duration
            word_index += 1

    scene = (
        CompositeVideoClip(layers, size=(W, H))
        .set_duration(length)
    )

    scene = scene.set_position(
        make_pos(length, enter, leave)
    )

    return scene, duration, offset


# =====================================================
# YOUTUBE UPLOAD
# =====================================================

def upload(path, title, description):
    required = [
        "YT_REFRESH_TOKEN",
        "YT_CLIENT_ID",
        "YT_CLIENT_SECRET"
    ]

    missing = [
        name for name in required
        if not os.environ.get(name)
    ]

    if missing:
        print(
            "YouTube upload skipped. Missing secrets:",
            ", ".join(missing)
        )
        return False

    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    credentials = Credentials(
        None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=[
            "https://www.googleapis.com/auth/youtube.upload"
        ]
    )

    youtube = build(
        "youtube",
        "v3",
        credentials=credentials
    )

    body = {
        "snippet": {
            "title": title[:90] + " #Shorts",
            "description": (
                description
                + "\n\n#Shorts #Nepali #Motivation "
                "#NepaliStory #RonNewsReels"
            ),
            "tags": [
                "Shorts",
                "Nepali",
                "Nepali Story",
                "Motivation",
                "Ron News Reels"
            ],
            "categoryId": "22"
        },
        "status": {
            "privacyStatus": os.environ.get("PRIVACY", "private"),
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": True
        }
    }

    media = MediaFileUpload(
        path,
        mimetype="video/mp4",
        chunksize=8 * 1024 * 1024,
        resumable=True
    )

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media
    )

    response = None

    while response is None:
        status, response = request.next_chunk()
        if status:
            print(
                "YouTube upload progress:",
                int(status.progress() * 100),
                "%"
            )

    print(
        "YouTube uploaded successfully:",
        response["id"]
    )
    return True


# =====================================================
# MAIN VIDEO GENERATION
# =====================================================

def main():
    print("=" * 50)
    print("RON NEWS REELS")
    print("NEPALI STORY SHORTS GENERATOR")
    print("=" * 50)

    for old_file in Path(".").glob("scene*"):
        if old_file.is_file():
            old_file.unlink()

    story = make_story()
    print("\nTITLE:", story["title"])

    character = story.get("character", "")
    scenes = story["scenes"]

    video_clips = []
    audio_clips = []
    timeline = 0.0
    audio_files = []

    previous_image = None

    for index, scene_data in enumerate(scenes):
        print(f"\nProcessing scene {index + 1}/8")

        image_path = f"scene{index}.jpg"
        mp3_path = f"scene{index}.mp3"
        wav_path = f"scene{index}.wav"

        image_prompt = (
            f"{character}. {scene_data['image']}"
        )

        get_image(
            image_prompt,
            image_path,
            previous_image=previous_image
        )
        previous_image = image_path

        asyncio.run(
            make_voice(scene_data["text"], mp3_path)
        )

        to_wav(mp3_path, wav_path)
        audio_files.append((mp3_path, wav_path))

        audio = AudioFileClip(wav_path)

        if audio.duration > 0.05:
            audio = audio.subclip(0, audio.duration - 0.02)

        clip, duration, offset = build_scene(
            index,
            len(scenes),
            scene_data["text"],
            image_path,
            audio
        )

        video_clips.append(
            clip.set_start(timeline - offset)
        )

        audio_clips.append(
            audio.set_start(timeline)
        )

        timeline += duration

    print("\nCombining all scenes...")

    final_video = CompositeVideoClip(
        video_clips,
        size=(W, H)
    ).set_duration(timeline)

    final_audio = CompositeAudioClip(
        audio_clips
    ).set_duration(timeline)

    final_video = final_video.set_audio(final_audio)

    final_video.write_videofile(
        OUTPUT,
        fps=FPS,
        codec="libx264",
        audio_codec="aac",
        bitrate="3500k",
        audio_bitrate="128k",
        preset="veryfast",
        threads=2,
        temp_audiofile="temp_audio.m4a",
        remove_temp=True
    )

    full_text = " ".join(
        scene["text"] for scene in scenes
    )

    print("\nVideo generation completed.")

    upload(
        OUTPUT,
        story["title"],
        full_text
    )

    print("\nRON NEWS REELS FINISHED SUCCESSFULLY!")


if __name__ == "__main__":
    main()
