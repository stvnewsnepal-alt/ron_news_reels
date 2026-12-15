import os, json, math, asyncio, subprocess, glob, shutil
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import datetime as dt
from zoneinfo import ZoneInfo

NPT = ZoneInfo("Asia/Kathmandu")
TEST = os.getenv("TEST") == "true"
CHANNEL = "Hamrai Khabar"
TOPICS = [
    "चिसो पेय र पेट", "धेरै चिनी र कलेजो", "चिनी र अग्न्याशय", "धेरै नुन र मिर्गौला",
    "पानी कम पिउँदा", "धूमपान र फोक्सो", "मदिरा र कलेजो", "तारेको खाना र मुटु",
    "निद्रा नपुग्दा दिमाग", "धेरै मोबाइल र आँखा", "बिहानको खाजा छोड्दा", "व्यायाम र मुटु",
    "रातो मासु र आन्द्रा", "फाइबर र पाचन", "घाम र भिटामिन डी", "क्याल्सियम र हड्डी",
    "तनाव र मुटु", "ठूलो आवाज र कान", "दाँत र गुलियो", "लामो समय बस्दा ढाड",
    "जंक फुड र तौल", "हरियो सागपात र रगत", "प्रदूषण र फोक्सो", "हात धुने बानी",
]
now = dt.datetime.now(NPT)
morning = now.hour < 14

W, H, FPS = 720, 900, 20
BG, BLUE, WHITE, GREY = (5,10,24), (125,128,255), (245,246,250), (120,126,145)
topic = TOPICS[(now.date().toordinal()*2 + (0 if morning else 1)) % len(TOPICS)]
FDIR = "/usr/share/fonts/truetype/noto/"

def font(size, bold=True):
    return ImageFont.truetype(FDIR + f"NotoSansDevanagari-{'Bold' if bold else 'Regular'}.ttf",
                              size, layout_engine=ImageFont.Layout.RAQM)

def make_script():
    from google import genai
    from google.genai import types
    prompt = f"""विषय: {topic}. नेपालीमा ३६ सेकेन्डको स्वास्थ्य भिडियो, ठ्याक्कै ८ दृश्य।
"line" मा बोलिने कुरा मात्र (२ छोटा टुक्रा, प्रत्येक ३-७ शब्द); कुनै निर्देशन, दृश्य वर्णन वा
कोष्ठक नलेख। प्रमाणित सामान्य जानकारी मात्र। "title" २ शब्द।
organ यीमध्ये: stomach, liver, kidney, heart, lungs, brain, tooth, eye, bone, hospital, water
क्रम र ढाँचा (JSON मात्र):
{{"title":"YouTube शीर्षक","description":"२ वाक्य","hashtags":["#.."],"scenes":[
{{"type":"hero","title":"","organ":"","small":"","line":["",""]}},
{{"type":"flow","title":"","a":{{"organ":"","head":"","sub":""}},"b":{{"organ":"","head":"","sub":""}},"line":["",""]}},
{{"type":"check","title":"","small":"","items":[{{"head":"","sub":""}},{{"head":"","sub":""}}],"line":["",""]}},
{{"type":"card","title":"","small":"","items":[{{"head":"","sub":""}},{{"head":"","sub":""}}],"line":["",""]}},
{{"type":"hero","title":"","organ":"","small":"","line":["",""]}},
{{"type":"circle","title":"","big":"८ गिलास","small":"","line":["",""]}},
{{"type":"hero","title":"अस्पताल जाँच","organ":"hospital","small":"","line":["",""]}},
{{"type":"follow","title":"स्वास्थ्य सल्लाह","line":["",""]}}]}}"""
    client = genai.Client()
    r = client.models.generate_content(model="gemini-3.8-flash", contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"))
    data = json.loads(r.text)
    assert len(data["scenes"]) == 8
    return data

# ---------- चित्र: images/<organ>.png > emoji > आफैं कोरेको ----------
EMOJI = {"heart":"❤️","lungs":"🫁","brain":"🧠","tooth":"🦷","eye":"👁️","bone":"🦴",
         "hospital":"🏥","water":"💧"}
CACHE = {}

def icon(name):
    if name in CACHE: return CACHE[name]
    path = f"images/{name}.png"
    if os.path.exists(path):
        im = Image.open(path).convert("RGBA")
        if im.getextrema()[3][0] == 255:     # transparent छैन भने सेतो background हटाउने
            for xy in [(0,0), (im.width-1,0), (0,im.height-1), (im.width-1,im.height-1)]:
                if min(im.getpixel(xy)[:3]) > 225:
                    ImageDraw.floodfill(im, xy, (0,0,0,0), thresh=40)
    elif name in EMOJI:
        f = ImageFont.truetype(FDIR + "NotoColorEmoji.ttf", 109)
        im = Image.new("RGBA", (160,160))
        ImageDraw.Draw(im).text((80,80), EMOJI[name], font=f, anchor="mm", embedded_color=True)
    else:
        im = Image.new("RGBA", (200,200))
        d = ImageDraw.Draw(im)
        o, dk = (245,150,55), (225,115,40)
        if name == "liver":
            d.polygon([(15,70),(90,40),(185,60),(170,100),(95,120),(50,160),(20,130)], fill=(165,75,55))
        elif name == "kidney":
            d.ellipse([50,25,155,180], fill=(180,70,70)); d.ellipse([30,70,95,135], fill=(0,0,0,0))
        else:  # पेट
            d.rounded_rectangle([62,5,100,100], 16, fill=o)
            d.ellipse([45,62,180,180], fill=o); d.ellipse([20,130,90,175], fill=o)
            d.ellipse([90,100,160,160], fill=dk)
    im = im.crop(im.getbbox())
    CACHE[name] = im
    return im

# ---------- AI video clip: clips/<organ>.mp4 ----------
def clip_frames(name):
    if not os.path.exists(f"clips/{name}.mp4"): return []
    out = f"frames_{name}"
    if not os.path.isdir(out):
        os.makedirs(out)
        subprocess.run(["ffmpeg","-v","error","-i",f"clips/{name}.mp4","-t","8","-vf",
            f"fps={FPS},scale=460:460:force_original_aspect_ratio=increase,crop=460:460",
            f"{out}/%04d.jpg"], check=True)
    return sorted(glob.glob(f"{out}/*.jpg"))

def put(base, im, cx, cy, size, alpha=1.0):
    k = size / max(im.size)
    im = im.resize((max(1,int(im.width*k)), max(1,int(im.height*k))), Image.LANCZOS)
    if alpha < 1:
        im.putalpha(im.getchannel("A").point(lambda a: int(a*alpha)))
    base.alpha_composite(im, (int(cx-im.width/2), int(cy-im.height/2)))

def glow(base, cx, cy, r, color, a=90):
    g = Image.new("RGBA", (r*4, r*4))
    ImageDraw.Draw(g).ellipse([r,r,r*3,r*3], fill=color+(a,))
    base.alpha_composite(g.filter(ImageFilter.GaussianBlur(r//2)), (cx-r*2, cy-r*2))

def txt(d, xy, s, size, fill=WHITE, anchor="mm", bold=True):
    f = font(size, bold)
    while d.textlength(s, font=f) > W-60 and size > 16:
        size -= 2; f = font(size, bold)
    d.text(xy, s, font=f, fill=fill, anchor=anchor)

def two_color(d, s, y):
    a, _, b = s.partition(" ")
    f = font(46)
    wa, wb = d.textlength(a+" ", font=f), d.textlength(b, font=f)
    x = (W-wa-wb)/2
    d.text((x,y), a, font=f, fill=WHITE, anchor="lm")
    d.text((x+wa,y), b, font=f, fill=BLUE, anchor="lm")

def karaoke(d, text, prog):
    words, f = text.split(), font(30)
    lines, cur = [], []
    for w in words:
        if cur and d.textlength(" ".join(cur+[w]), font=f) > W-80:
            lines.append(cur); cur = []
        cur.append(w)
    lines.append(cur)
    total, done, y = sum(len(w) for w in words) or 1, 0, 780
    for ln in lines:
        x = (W - d.textlength(" ".join(ln), font=f))/2
        for w in ln:
            start = done/total; done += len(w)
            col = (70,74,100) if prog < start else BLUE if prog < done/total else WHITE
            d.text((x,y), w, font=f, fill=col, anchor="lm")
            x += d.textlength(w+" ", font=f)
        y += 46

def draw_scene(sc, t, dur, part, prog):
    im = Image.new("RGBA", (W,H), BG+(255,))
    glow(im, 360, 340, 170, (40,60,130), 70)
    d = ImageDraw.Draw(im)
    two_color(d, sc["title"], 60)
    kind, pop = sc["type"], min(1, t/0.4)
    beat = 1 + 0.06*math.sin(t*6)
    if kind == "hero":
        name = sc["organ"]
        frames = clip_frames(name)
        if frames:
            v = Image.open(frames[int(t*FPS) % len(frames)]).convert("RGBA")
            m = Image.new("L", v.size); ImageDraw.Draw(m).rounded_rectangle([0,0,459,459], 40, fill=255)
            v.putalpha(m); im.alpha_composite(v, (130,130))
            d = ImageDraw.Draw(im)
        else:
            col = (230,60,90) if name=="heart" else (60,120,220) if name=="hospital" else (240,150,60)
            glow(im, 360, 330, 130, col)
            d = ImageDraw.Draw(im)
            if name != "hospital":
                d.ellipse([220,190,500,470], outline=col, width=2)
            put(im, icon(name), 360, 330, int((280 if name=="hospital" else 180)*beat*(0.6+0.4*pop)), pop)
        txt(d, (360,630), sc.get("small",""), 24, GREY, bold=False)
    elif kind == "flow":
        for key, y, start in (("a",190,0), ("b",530,dur*0.45)):
            if t >= start:
                n = sc[key]
                put(im, icon(n["organ"]), 190, y, 80)
                txt(d, (250,y-14), n["head"], 30, anchor="lm")
                txt(d, (250,y+24), n["sub"], 20, GREY, "lm", False)
        end = 250 + int(210*min(1, t/(dur*0.45)))
        d.line([(190,245),(190,end)], fill=(70,80,120), width=3)
        d.ellipse([184,end-6,196,end+6], fill=(240,180,60))
        txt(d, (215,360), "कारण", 22, (240,180,60), "lm")
    elif kind in ("check", "card"):
        txt(d, (360,160), sc.get("small",""), 26, GREY, bold=False)
        if kind == "card":
            d.rounded_rectangle([70,200,650,520], 18, fill=(242,244,248))
            for i,c in enumerate([(255,95,86),(255,189,46),(39,201,63)]):
                d.ellipse([92+i*24,218,104+i*24,230], fill=c)
        for i, it in enumerate(sc["items"]):
            if t < i*dur*0.4: continue
            y = 280 + i*120
            slide = int(60*max(0, 1-(t-i*dur*0.4)/0.3))
            if kind == "check":
                d.ellipse([80-slide,y-16,112-slide,y+16], outline=(60,200,120), width=3)
                d.line([(88-slide,y),(94-slide,y+7),(105-slide,y-7)], fill=(60,200,120), width=4)
                txt(d, (135-slide,y-14), it["head"], 30, anchor="lm")
                txt(d, (135-slide,y+24), it["sub"], 20, GREY, "lm", False)
            else:
                txt(d, (105-slide,y-10), it["sub"], 20, GREY, "lm", False)
                txt(d, (105-slide,y+30), it["head"], 34, (20,24,40), "lm")
    elif kind == "circle":
        glow(im, 360, 310, 110, (90,90,230), 130)
        d = ImageDraw.Draw(im)
        r = int(110*(0.7+0.3*pop))
        d.ellipse([360-r,310-r,360+r,310+r], outline=BLUE, width=3)
        txt(d, (360,310), sc["big"], 48)
        put(im, icon("water"), 360, 475 + int(math.sin(t*4)*10), 60)
        txt(d, (360,550), sc.get("small",""), 24, GREY, bold=False)
    else:  # follow
        glow(im, 360, 300, 100, (50,200,110), 110)
        d = ImageDraw.Draw(im)
        k = int(6*math.sin(t*5))
        d.rounded_rectangle([210-k,470-k,510+k,540+k], 36, fill=(222,35,45))
        txt(d, (360,505), "FOLLOW", 36)
        txt(d, (360,575), "for more health tips", 22, GREY, bold=False)
    karaoke(d, part, prog)
    return im.convert("RGB")

async def speak(text, path):
    import edge_tts
    await edge_tts.Communicate(text, "ne-NP-SagarNeural", rate="+8%").save(path)

def duration(p):
    return float(subprocess.check_output(["ffprobe","-v","error","-show_entries",
        "format=duration","-of","csv=p=0",p]))

def render(data):
    prev, clips = None, []
    for i, sc in enumerate(data["scenes"]):
        audios, lens = [], []
        for j, part in enumerate(sc["line"]):      # बोलिने कुरा यति मात्र
            a = f"a{i}_{j}.mp3"
            asyncio.run(speak(part, a)); audios.append(a); lens.append(duration(a))
        dur = sum(lens) + 0.25
        out = f"s{i}.mp4"
        p = subprocess.Popen(["ffmpeg","-y","-v","error","-f","rawvideo","-pix_fmt","rgb24",
            "-s",f"{W}x{H}","-r",str(FPS),"-i","-","-i",audios[0],"-i",audios[1],
            "-filter_complex","[1:a][2:a]concat=n=2:v=0:a=1,apad[a]","-map","0:v","-map","[a]",
            "-t",f"{dur:.3f}","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac",
            "-ar","48000","-ac","2",out], stdin=subprocess.PIPE)
        for n in range(math.ceil(dur*FPS)):
            t = n/FPS
            j = 0 if t < lens[0] else 1
            prog = (t - (0 if j == 0 else lens[0])) / lens[j]
            frame = draw_scene(sc, t, dur, sc["line"][j], prog)
            if prev is not None and t < 0.35:
                k = t/0.35
                if i % 2:   # तिर्छो बैजनी wipe
                    x = int((W+300)*(1-k)) - 150
                    mask = Image.new("L", (W,H))
                    ImageDraw.Draw(mask).polygon([(x+80,0),(W+400,0),(W+400,H),(x-80,H)], fill=255)
                    frame = Image.composite(frame, prev, mask)
                    ImageDraw.Draw(frame).line([(x+80,0),(x-80,H)], fill=BLUE, width=5)
                else:       # crossfade
                    frame = Image.blend(prev, frame, k)
            p.stdin.write(frame.tobytes())
            last = frame
        p.stdin.close()
        if p.wait(): raise RuntimeError("ffmpeg failed")
        prev, clips = last, clips + [out]
    open("list.txt","w").write("".join(f"file '{c}'\n" for c in clips))
    subprocess.run(["ffmpeg","-y","-v","error","-f","concat","-safe","0","-i","list.txt",
                    "-c","copy","final.mp4"], check=True)
    if os.path.exists("music.mp3"):      # optional हल्का background music
        shutil.move("final.mp4", "voice.mp4")
        subprocess.run(["ffmpeg","-y","-v","error","-i","voice.mp4","-stream_loop","-1","-i","music.mp3",
            "-filter_complex","[1:a]volume=0.08[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[a]",
            "-map","0:v","-map","[a]","-c:v","copy","-c:a","aac","final.mp4"], check=True)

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
    render(data)
    open("post.txt","w",encoding="utf-8").write(data["title"] + "\n\n" + data["full"])
    if os.getenv("YT_REFRESH_TOKEN"):
        upload("final.mp4", data)

if __name__ == "__main__":
    main()
