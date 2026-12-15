import os, json, math, array, random, asyncio, subprocess, datetime as dt
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw

NPT = ZoneInfo("Asia/Kathmandu")
TEST = os.getenv("TEST") == "true"
CHANNEL = "Hamrai Khabar"
W, H, FPS = 720, 1280, 15
TOPICS = [
    "चिसो पेय र पेट", "धेरै चिनी र कलेजो", "चिनी र अग्न्याशय", "धेरै नुन र मिर्गौला",
    "पानी कम पिउँदा", "धूमपान र फोक्सो", "मदिरा र कलेजो", "तारेको खाना र मुटु",
    "निद्रा नपुग्दा दिमाग", "धेरै मोबाइल र आँखा", "बिहानको खाजा छोड्दा", "व्यायाम र मुटु",
    "रातो मासु र आन्द्रा", "फाइबर र पाचन", "घाम र भिटामिन डी", "क्याल्सियम र हड्डी",
    "तनाव र मुटु", "ठूलो आवाज र कान", "दाँत र गुलियो", "लामो समय बस्दा ढाड",
    "जंक फुड र तौल", "हरियो सागपात र रगत", "प्रदूषण र फोक्सो", "हात धुने बानी",
]
# पात्रको नाम: रङ
COLORS = {"stomach": (232,128,128), "liver": (150,62,45), "pancreas": (232,185,95),
          "heart": (210,45,60), "lungs": (225,130,150), "kidney": (165,65,70),
          "brain": (235,150,180), "tooth": (245,245,235), "eye": (90,150,220),
          "bone": (230,220,195), "germ": (110,170,70), "doctor": (240,190,150)}

now = dt.datetime.now(NPT)
morning = now.hour < 14
topic = TOPICS[(now.date().toordinal() * 2 + (0 if morning else 1)) % len(TOPICS)]

def make_script():
    from google import genai
    from google.genai import types
    prompt = f"""विषय: {topic}
नेपालीमा कार्टुन स्वास्थ्य भिडियो: ठ्याक्कै ४ दृश्य। १-३ मा रिसाएका अङ्गले गुनासो,
४ मा डाक्टरको सल्लाह। प्रमाणित सामान्य जानकारी मात्र; औषधि वा निको पार्ने दाबी नलेख।
character यीमध्ये एक: {", ".join(COLORS)}
JSON मात्र: {{"title": "७० अक्षरभित्र नेपाली शीर्षक", "description": "२-३ वाक्य",
"hashtags": ["#..."], "scenes": [{{"character": "liver", "line": "१५ शब्दभित्र संवाद"}}]}}"""
    client = genai.Client()
    r = client.models.generate_content(
        model="gemini-3.8-flash", contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"))
    data = json.loads(r.text)
    assert len(data["scenes"]) == 4
    return data

async def speak(line, who, path):
    import edge_tts
    if who == "doctor":
        t = edge_tts.Communicate(line, "ne-NP-SagarNeural")
    else:  # कार्टुन आवाज
        t = edge_tts.Communicate(line, "ne-NP-HemkalaNeural", pitch="+25Hz", rate="+10%")
    await t.save(path)

def loudness(path):
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "s16le",
        "-ac", "1", "-ar", "16000", "-"], capture_output=True, check=True).stdout
    a = array.array("h", pcm)
    step = 16000 // FPS
    v = [math.sqrt(sum(x*x for x in a[i:i+step]) / step) for i in range(0, len(a), step)]
    top = max(v + [1])
    return [x / top for x in v]

def background(who):
    top, bot = ((190,225,245), (120,170,210)) if who == "doctor" else ((110,35,50), (200,90,95))
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    for y in range(H):
        k = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(a+(b-a)*k) for a, b in zip(top, bot)))
    rnd = random.Random(who)
    for _ in range(25):
        x, y, r = rnd.randrange(W), rnd.randrange(H), rnd.randrange(15, 70)
        d.ellipse([x-r, y-r, x+r, y+r], outline=(255,255,255), width=3)
    return im

def face(d, cx, cy, mouth, angry):
    for s in (-1, 1):
        x = cx + s*80
        d.ellipse([x-55, cy-60, x+55, cy+55], fill="white", outline="black", width=5)
        d.ellipse([x-22-s*8, cy-20, x+22-s*8, cy+28], fill=(60,35,20))
        d.ellipse([x-8-s*8, cy-10, x+4-s*8, cy+2], fill="white")
        inner = 30 if angry else -10
        d.line([(x+s*55, cy-90), (x-s*40, cy-90+inner)], fill=(40,20,20), width=18)
    m = int(10 + mouth*75)
    d.ellipse([cx-65, cy+100, cx+65, cy+100+m], fill=(70,10,20), outline="black", width=5)
    if mouth > .25:
        d.rectangle([cx-40, cy+106, cx+40, cy+118], fill="white")

def character(who, mouth, custom):
    c = Image.new("RGBA", (W, 900), (0,0,0,0))
    d = ImageDraw.Draw(c)
    if custom:  # images/<name>.png भए त्यही प्रयोग हुन्छ
        img = custom.copy()
        img.thumbnail((640, 820))
        k = 1 + mouth * .05
        img = img.resize((int(img.width*k), int(img.height*k)))
        c.alpha_composite(img, ((W-img.width)//2, max(0, 880-img.height)))
        return c
    col = COLORS[who]
    dark = tuple(int(v*.65) for v in col)
    for s in (-1, 1):  # खुट्टा र हात
        d.line([(360+s*90, 650), (360+s*110, 820)], fill=dark, width=38)
        d.ellipse([360+s*110-55, 800, 360+s*110+55, 850], fill=dark)
        d.line([(360+s*200, 450), (360+s*310, 340-int(mouth*90))], fill=dark, width=34)
    if who == "doctor":
        d.rounded_rectangle([170, 470, 550, 760], 90, fill="white", outline=(90,90,110), width=6)
        d.polygon([(300,475), (420,475), (360,580)], fill=(70,130,200))
        d.arc([260, 430, 460, 660], 0, 180, fill=(40,50,70), width=14)
        d.ellipse([180, 100, 540, 500], fill=col)
        d.chord([180, 85, 540, 330], 180, 360, fill=(60,40,30))
        face(d, 360, 280, mouth, False)
    else:
        d.ellipse([130, 170, 590, 700], fill=col, outline=dark, width=12)
        d.ellipse([190, 210, 300, 290], fill=tuple(min(255, v+45) for v in col))
        face(d, 360, 370, mouth, True)
    return c

def make_clip(i, scene):
    who = scene["character"] if scene["character"] in COLORS else "germ"
    mp3, out = f"a{i}.mp3", f"c{i}.mp4"
    line = scene["line"].replace("\n", " ")
    asyncio.run(speak(line, who, mp3))
    vol = loudness(mp3) + [0] * FPS
    end = len(vol) / FPS
    t = f"0:00:{end:05.2f}"
    with open(f"s{i}.ass", "w", encoding="utf-8") as f:
        f.write(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,BorderStyle,Outline,Alignment,MarginL,MarginR,MarginV,Encoding
Style: D,Noto Sans Devanagari,52,&H0000FFFF,&H00000000,1,5,2,40,40,170,1
Style: T,Noto Sans Devanagari,46,&H00FFFFFF,&H00000000,1,5,8,40,40,80,1
[Events]
Format: Layer,Start,End,Style,Text
Dialogue: 0,0:00:00.00,{t},T,{topic}
Dialogue: 0,0:00:00.00,{t},D,{line}
""")
    path = f"images/{who}.png"
    custom = Image.open(path).convert("RGBA") if os.path.exists(path) else None
    bg = background(who)
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", mp3, "-vf", f"ass=s{i}.ass",
        "-af", "apad", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", "48000", "-ac", "2", out], stdin=subprocess.PIPE)
    for n, m in enumerate(vol):
        frame = bg.copy()
        ch = character(who, m, custom)
        enter = max(0, 1 - n / 6)  # सुरुमा छेउबाट आउने
        frame.paste(ch, (int(enter * W), 170 + int(math.sin(n / 3) * 14)), ch)
        p.stdin.write(frame.tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError("ffmpeg failed")
    return out

def upload(path, data):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"],
        client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token")
    status = {"privacyStatus": "public", "selfDeclaredMadeForKids": False,
              "containsSyntheticMedia": True}
    target = now.replace(hour=8 if morning else 20, minute=0, second=0, microsecond=0)
    if TEST:
        status["privacyStatus"] = "private"
    elif target > dt.datetime.now(NPT) + dt.timedelta(minutes=5):
        status["privacyStatus"] = "private"
        status["publishAt"] = target.astimezone(dt.timezone.utc).isoformat()
    body = {"snippet": {"title": data["title"][:95], "description": data["full"],
                        "categoryId": "27"}, "status": status}
    r = build("youtube", "v3", credentials=creds).videos().insert(
        part="snippet,status", body=body,
        media_body=MediaFileUpload(path, resumable=True)).execute()
    print("Uploaded: https://youtu.be/" + r["id"])

def main():
    data = make_script()
    data["full"] = (f"{data['description']}\n\nसामान्य जानकारी मात्र; समस्या भए चिकित्सकसँग "
                    f"सल्लाह लिनुहोस्।\n\n{CHANNEL}\n{' '.join(data['hashtags'][:10])} #Shorts")
    clips = [make_clip(i, s) for i, s in enumerate(data["scenes"])]
    open("list.txt", "w").write("".join(f"file '{c}'\n" for c in clips))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "list.txt",
                    "-c", "copy", "final.mp4"], check=True)
    open("post.txt", "w", encoding="utf-8").write(data["title"] + "\n\n" + data["full"])
    if os.getenv("YT_REFRESH_TOKEN"):
        upload("final.mp4", data)

if __name__ == "__main__":
    main()
