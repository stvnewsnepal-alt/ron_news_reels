import os, re, json, asyncio, subprocess, requests
import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageEnhance
import edge_tts
from gemini_helper import gemini_json

W, H = 1080, 1920
CHANNEL = os.environ.get("CHANNEL_NAME", "Ron News Nepal")
PRIVACY = os.environ.get("UPLOAD_PRIVACY", "private")
VOICE = "ne-NP-SagarNeural"
FEEDS = ["https://www.onlinekhabar.com/feed", "https://www.setopati.com/feed"]
FONTS = [
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
]
UA = {"User-Agent": "Mozilla/5.0"}


def sh(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def load_posted():
    try:
        return json.load(open("posted.json"))
    except Exception:
        return []


def pick_news(posted):
    for url in FEEDS:
        try:
            r = requests.get(url, headers=UA, timeout=30)
            root = ET.fromstring(r.content)
        except Exception as e:
            print("feed error", url, e)
            continue
        for it in root.iter("item"):
            link = (it.findtext("link") or "").strip()
            if not link or link in posted:
                continue
            title = (it.findtext("title") or "").strip()
            desc = re.sub(r"<[^>]+>", " ", it.findtext("description") or "").strip()
            return {"title": title, "desc": desc[:800], "link": link}
    return None


def get_image(link, out):
    try:
        html = requests.get(link, headers=UA, timeout=30).text
        m = re.search(r'property=["\']og:image["\'][^>]*content=["\']([^"\']+)', html) \
            or re.search(r'content=["\']([^"\']+)["\'][^>]*property=["\']og:image', html)
        if not m:
            return None
        img = requests.get(m.group(1), headers=UA, timeout=30)
        open(out, "wb").write(img.content)
        Image.open(out).verify()
        return out
    except Exception as e:
        print("image error", e)
        return None


def make_script(news):
    prompt = f"""तिमी नेपाली समाचार YouTube Shorts को स्क्रिप्ट लेखक हौ।
तल दिइएको समाचारमा आधारित, शुद्ध औपचारिक नेपालीमा, करिब ५० सेकेन्डको भिडियो स्क्रिप्ट लेख।
नियम: ५ वटा दृश्य (scene), प्रत्येक दृश्यमा १-२ छोटा वाक्य, तथ्य मात्र, कुनै अनुमान नगर्ने।
पहिलो दृश्यले ध्यान तान्ने गरी समाचारको मुख्य कुरा भन्ने।
केवल JSON फर्काऊ: {{"title": "छोटो शीर्षक", "scenes": ["वाक्य १", "वाक्य २", ...]}}

समाचार शीर्षक: {news['title']}
विवरण: {news['desc']}"""
    data = gemini_json(prompt)
    if not data or not data.get("scenes"):
        return None
    return data


async def tts(text, out):
    await edge_tts.Communicate(text, VOICE, rate="+12%").save(out)


def duration(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path], capture_output=True, text=True)
    return float(r.stdout.strip())


def wrap(font, text, maxw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if font.getlength(t) <= maxw:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def make_frame(text, bg, out):
    font_path = next(p for p in FONTS if os.path.exists(p))
    if bg:
        img = ImageOps.fit(Image.open(bg).convert("RGB"), (W, H))
        img = ImageEnhance.Brightness(img).enhance(0.55)
    else:
        img = Image.new("RGB", (W, H), (15, 20, 45))
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(font_path, 64)
    small = ImageFont.truetype(font_path, 44)
    lines = wrap(font, text, W - 160)
    lh = 100
    block = len(lines) * lh + 80
    top = H - block - 260
    d.rectangle([0, top, W, top + block], fill=(200, 16, 46))
    y = top + 40
    for ln in lines:
        w = font.getlength(ln)
        d.text(((W - w) / 2, y), ln, font=font, fill="white")
        y += lh
    d.rectangle([0, 70, W, 170], fill=(0, 0, 0))
    d.text((50, 85), CHANNEL, font=small, fill="white")
    img.save(out)


def build_video(scenes, bg):
    os.makedirs("work", exist_ok=True)
    clips = []
    for i, text in enumerate(scenes):
        mp3, png, mp4 = f"work/{i}.mp3", f"work/{i}.png", f"work/{i}.mp4"
        asyncio.run(tts(text, mp3))
        make_frame(text, bg, png)
        d = duration(mp3) + 0.3
        sh(["ffmpeg", "-y", "-loop", "1", "-t", f"{d:.2f}", "-i", png, "-i", mp3,
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-shortest", mp4])
        clips.append(mp4)
    with open("work/list.txt", "w") as f:
        for c in clips:
            f.write(f"file '{os.path.basename(c)}'\n")
    sh(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "work/list.txt",
        "-c", "copy", "final.mp4"])
    return "final.mp4"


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
    bg = get_image(news["link"], "work_bg.jpg")
    video = build_video(data["scenes"], bg)
    upload(video, data.get("title") or news["title"], news["title"] + "\n\n" + news["link"])
    posted.append(news["link"])
    json.dump(posted[-200:], open("posted.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
