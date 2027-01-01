#!/usr/bin/env python3
"""1-ရွှေမြန်မာ Recap Studio (single file)
    python movie_recap.py                 -> Studio (browser UI) at http://127.0.0.1:8765
    python movie_recap.py movie.mp4       -> CLI: analyze -> script -> render in one go (no review step)

Workflow in the Studio
    1. ကားတင် -> "Script ဖန်တီးမယ်"   (transcribe + shot analysis + frame sheets are CACHED per project)
    2. Script ကို ပြန်ကြည့်/ပြင် (စာ၊ ခံစားချက်၊ scene ပုံလဲ၊ အစီအစဉ်၊ အသံစမ်းနားထောင်)
    3. Render  (16:9 / 9:16 / 1:1 တစ်ပြိုင်နက်၊ TikTok Part ခွဲ၊ စာတန်းပုံစံ၊ music၊ logo/watermark၊ loudness ညှိ၊
       thumbnail၊ title/description/hashtag၊ rights မှတ်တမ်း)

Needs: Python 3.10+ and  pip install faster-whisper edge-tts pillow numpy
ffmpeg: used from PATH if present, otherwise the bundled one from `pip install imageio-ffmpeg`.
(the script offers to install the missing pip packages on first run)

API key is OPTIONAL. With ANTHROPIC_API_KEY (or GEMINI_API_KEY) set, or typed into the page, the Burmese script is
written automatically from the film's frames + dialogue. Without it, the Studio pauses at the script step: you attach
the frame sheets + prompt in claude.ai and paste Claude's reply back.

Only use footage you own or have permission/licence to use.
"""
import argparse
import asyncio
import hashlib
import importlib.util
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid
import webbrowser
import zipfile
from fractions import Fraction
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

try:  # Windows console (cp1252) မှာ မြန်မာစာ/emoji print ထုတ်ရင် UnicodeEncodeError တက်လို့ UTF-8 ပြောင်းတယ်
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent
PROJ_DIR = ROOT / "projects"
OUT_DIR = ROOT / "recaps"
AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac")
LIB = {"logo": ROOT / "logos", "music": ROOT / "music", "voice": ROOT / "voices"}
LIB_EXTS = {"logo": (".png", ".jpg", ".jpeg", ".webp"), "music": AUDIO_EXTS, "voice": AUDIO_EXTS}
VOICE_EXTS = AUDIO_EXTS
MODEL = os.environ.get("RECAP_MODEL", "claude-sonnet-5-5")

VOICES = {"male": "my-MM-ThihaNeural", "female": "my-MM-NilarNeural"}
THIHA, NILAR = "my-MM-ThihaNeural", "my-MM-NilarNeural"
# အသံ preset ၁၀ မျိုး: id -> (နာမည်, edge voice, rate%, pitch Hz, volume%, Gemini voice)
# မှတ်ချက်: မြန်မာ edge-tts အသံစစ်က ၂ ခုပဲရှိတယ် (Thiha, Nilar) — ဒီ preset တွေက အဲဒီ ၂ ခုကို
# အနိမ့်အမြင့်/အမြန်နှေး ပြောင်းထားတာ၊ လူအသစ် ၁၀ ယောက် မဟုတ်ဘူး
PRESETS = {
    "m_narrator": ("ယောက်ျား ၁ · ပုံမှန် ဇာတ်ကြေညာသူ", THIHA, 0, 0, 0, "Charon"),
    "m_deep":     ("ယောက်ျား ၂ · အသံနက် အေးအေး (trailer)", THIHA, -8, -14, 2, "Orus"),
    "m_young":    ("ယောက်ျား ၃ · လူငယ် တက်ကြွ", THIHA, 10, 6, 3, "Puck"),
    "m_fast":     ("ယောက်ျား ၄ · မြန်မြန် (TikTok)", THIHA, 22, 2, 4, "Fenrir"),
    "m_story":    ("ယောက်ျား ၅ · ပုံပြင်ပြောသူ နှေးနှေး", THIHA, -12, -4, 0, "Enceladus"),
    "f_narrator": ("မ ၁ · ပုံမှန် ဇာတ်ကြေညာသူ", NILAR, 0, 0, 0, "Kore"),
    "f_soft":     ("မ ၂ · နူးညံ့ ညင်သာ", NILAR, -8, 2, -3, "Leda"),
    "f_bright":   ("မ ၃ · တောက်ပ ရွှင်လန်း", NILAR, 8, 8, 3, "Aoede"),
    "f_fast":     ("မ ၄ · မြန်မြန် (TikTok)", NILAR, 20, 4, 4, "Zephyr"),
    "f_deep":     ("မ ၅ · အသံနိမ့် လေးနက်", NILAR, -6, -6, 0, "Umbriel"),
    # ကလေးအသံ (edge-tts မှာ မြန်မာ ကလေးအသံ အစစ် မရှိလို့ အသံမြင့်ပြီး ကလေးဆန်အောင် ညှိထားတာ)
    "k_girl":     ("👧 ကလေး · မိန်းကလေး (အသံမြင့်)", NILAR, 6, 42, 2, "Leda"),
    "k_boy":      ("👦 ကလေး · ယောက်ျားလေး (အသံမြင့်)", THIHA, 8, 34, 3, "Puck"),
    "k_baby":     ("🍼 ကလေးငယ် · ချစ်စရာ နှေးနှေး", NILAR, -8, 55, 0, "Aoede"),
    "k_teacher":  ("👩‍🏫 ဆရာမ · ကလေးကို ပြောသလို ရှင်းရှင်း", NILAR, -4, 14, 2, "Kore"),
}


# ဘာသာစကားများ: code -> (UI နာမည်, English နာမည်, edge ယောက်ျားအသံ, edge မအသံ, subtitle font အမျိုးအစား, နမူနာစာ)
LANGS = {
    "my": ("မြန်မာ", "Burmese", "", "", "my", ""),
    "en": ("English", "English", "en-US-GuyNeural", "en-US-JennyNeural", "latin", "A young boy followed small hoof prints into the hills, and what he found changed his whole village."),
    "th": ("ไทย (Thai)", "Thai", "th-TH-NiwatNeural", "th-TH-PremwadeeNeural", "th", "เด็กชายคนหนึ่งตามรอยเท้าเล็กๆ ขึ้นไปบนเขา และสิ่งที่เขาพบก็เปลี่ยนชีวิตของคนทั้งหมู่บ้าน"),
    "zh": ("中文 (Chinese)", "Mandarin Chinese", "zh-CN-YunxiNeural", "zh-CN-XiaoxiaoNeural", "zh", "一个小男孩沿着小小的蹄印走进山里，他发现的东西改变了整个村庄。"),
    "hi": ("हिन्दी (Hindi)", "Hindi", "hi-IN-MadhurNeural", "hi-IN-SwaraNeural", "hi", "एक छोटा लड़का छोटे खुरों के निशानों के पीछे पहाड़ी में गया, और जो उसने पाया उसने पूरे गाँव की जिंदगी बदल दी।"),
    "ja": ("日本語 (Japanese)", "Japanese", "ja-JP-KeitaNeural", "ja-JP-NanamiNeural", "ja", "小さな男の子が小さなひづめの跡を追って山へ入り、そこで見つけたものが村全体を変えました。"),
    "ko": ("한국어 (Korean)", "Korean", "ko-KR-InJoonNeural", "ko-KR-SunHiNeural", "ko", "어린 소년이 작은 발굽 자국을 따라 산으로 들어갔고, 그가 찾은 것은 마을 전체를 바꿔 놓았습니다."),
    "es": ("Español", "Spanish", "es-ES-AlvaroNeural", "es-ES-ElviraNeural", "latin", "Un niño siguió unas pequeñas huellas hasta las montañas, y lo que encontró cambió a todo su pueblo."),
    "id": ("Bahasa Indonesia", "Indonesian", "id-ID-ArdiNeural", "id-ID-GadisNeural", "latin", "Seorang anak laki-laki mengikuti jejak kaki kecil ke pegunungan, dan apa yang ia temukan mengubah seluruh desanya."),
    "vi": ("Tiếng Việt", "Vietnamese", "vi-VN-NamMinhNeural", "vi-VN-HoaiMyNeural", "latin", "Một cậu bé lần theo dấu chân nhỏ vào núi, và điều cậu tìm thấy đã thay đổi cả ngôi làng."),
    "fr": ("Français", "French", "fr-FR-HenriNeural", "fr-FR-DeniseNeural", "latin", "Un petit garçon a suivi de petites traces de sabots dans les collines, et sa découverte a changé tout son village."),
    "pt": ("Português", "Portuguese", "pt-BR-AntonioNeural", "pt-BR-FranciscaNeural", "latin", "Um menino seguiu pequenas pegadas até as colinas, e o que ele encontrou mudou toda a sua aldeia."),
    "ru": ("Русский", "Russian", "ru-RU-DmitryNeural", "ru-RU-SvetlanaNeural", "latin", "Маленький мальчик пошёл по следам копыт в горы, и то, что он нашёл, изменило всю его деревню."),
    "de": ("Deutsch", "German", "de-DE-ConradNeural", "de-DE-KatjaNeural", "latin", "Ein kleiner Junge folgte winzigen Hufspuren in die Berge, und was er fand, veränderte sein ganzes Dorf."),
    "ar": ("العربية (Arabic)", "Arabic", "ar-SA-HamedNeural", "ar-SA-ZariyahNeural", "ar", "تبع صبي صغير آثار حوافر صغيرة إلى الجبال، وما وجده غيّر قريته كلها."),
}
NOSPACE_LANGS = ("zh", "ja")  # ထိုင်းက စကားစုကြားမှာ နေရာလပ်ပါလို့ ပုံမှန်အတိုင်း (စာလုံးကြားမှာ မဖြတ်ဖို့)  # စာလုံးကြားမှာ နေရာလပ်မထားတဲ့ ဘာသာတွေ
for _code, (_ui, _en, _m, _f, _fk, _smp) in LANGS.items():
    if _code == "my":
        continue
    for _n, (_lab, _ev, _r, _p, _v, _gv) in enumerate((
            ("ယောက်ျား · ပုံမှန်", _m, 0, 0, 0, "Charon"), ("မ · ပုံမှန်", _f, 0, 0, 0, "Kore"),
            ("ယောက်ျား · အသံနက် နှေးနှေး", _m, -8, -12, 2, "Orus"), ("မ · နူးညံ့ ညင်သာ", _f, -6, 2, -3, "Leda"),
            ("ယောက်ျား · တက်ကြွ မြန်မြန်", _m, 12, 4, 3, "Puck"), ("မ · တောက်ပ ရွှင်လန်း", _f, 10, 6, 3, "Aoede")), 1):
        PRESETS[f"{_code}_{_n}"] = (f"{_ui.split(' (')[0]} · {_lab}", _ev, _r, _p, _v, _gv)
for _code, (_ui, _en, _m, _f, _fk, _smp) in LANGS.items():
    if _code == "my":
        continue
    PRESETS[f"{_code}_7"] = (f"{_ui.split(' (')[0]} · 👧 ကလေးသံ (မိန်းကလေး)", _f, 6, 40, 2, "Leda")
    PRESETS[f"{_code}_8"] = (f"{_ui.split(' (')[0]} · 👦 ကလေးသံ (ယောက်ျားလေး)", _m, 8, 32, 3, "Puck")
PRESETS["en_9"] = ("English · 🧒 ကလေးအသံ အစစ် (Ana)", "en-US-AnaNeural", 0, 0, 0, "Leda")
PRESETS["zh_9"] = ("中文 · 🧒 ကလေးအသံ အစစ် (Xiaoyou)", "zh-CN-XiaoyouNeural", 0, 0, 0, "Leda")
LANG_RE = re.compile(r"^[a-z]{2}_\d$")


def lang_prompt(prompt, lang):
    """Burmese ရေးခိုင်းတဲ့ ညွှန်ကြားချက်ကို တခြားဘာသာအတွက် ပြောင်း"""
    if lang == "my" or lang not in LANGS:
        return prompt
    name = LANGS[lang][1]
    return prompt.replace("natural, SPOKEN Burmese (မြန်မာ)", f"natural, SPOKEN {name}").replace("Burmese", name)


def resolve_voice(v):
    """preset id / male / female / edge voice နာမည် → (edge voice, rate, pitch, vol, gemini voice)"""
    if v in PRESETS:
        _, ev, r, p, vol, gv = PRESETS[v]
        return ev, r, p, vol, gv
    if v in VOICES:
        return VOICES[v], 0, 0, 0, "Charon" if v == "male" else "Kore"
    return v, 0, 0, 0, "Charon"


# ======================= basics =======================
def ffmpeg_path():
    """ffmpeg ကို PATH ထဲမှာ ရှာ၊ မရှိရင် imageio-ffmpeg နဲ့ ပါလာတဲ့ binary ကို သုံး"""
    p = shutil.which("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise RuntimeError("ffmpeg မတွေ့ပါ — `pip install imageio-ffmpeg` လုပ်ပါ (သို့) ffmpeg ကို install လုပ်ပြီး PATH ထဲထည့်ပါ")


def sh(cmd, cwd=None):
    cmd = list(cmd)
    if cmd[0] == "ffmpeg":
        cmd[0] = ffmpeg_path()
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd)
    if r.returncode != 0:
        err = r.stderr or ""
        # အကြောင်းရင်းက စစမှာ ပါတတ်လို့ (ဥပမာ [png] chunk too big) error စာကြောင်းတွေကို ရှေ့က ထုတ် ပြတယ်
        interesting = [ln.strip()[:300] for ln in err.splitlines()
                       if any(k in ln.lower() for k in ("error", "failed", "invalid", "chunk too big",
                                                        "cannot", "no such", "permission", "decode"))]
        detail = ("\n".join(dict.fromkeys(interesting[:6])) + "\n" if interesting else "") + err[-1200:]
        raise RuntimeError(f"Command failed: {' '.join(map(str, cmd))}\n{detail}")
    return r.stdout


def _probe(path):
    r = subprocess.run([ffmpeg_path(), "-i", str(path)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.stderr


def duration(path):
    # ffprobe မလိုအောင် ffmpeg -i ရဲ့ "Duration: hh:mm:ss.xx" ကို ဖတ်တယ်
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", _probe(path))
    if not m:
        raise RuntimeError(f"ကြာချိန် ဖတ်မရပါ: {path}")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def video_duration(path):
    """ရုပ် (video stream) တကယ်ရှိတဲ့ အရှည် — ကားဖိုင်တချို့မှာ အသံက ရုပ်ထက် ရှည်နေတတ်လို့ သီးခြားတိုင်းတယ်"""
    total = duration(path)
    r = subprocess.run([ffmpeg_path(), "-v", "error", "-i", str(path), "-map", "0:v:0", "-c", "copy",
                        "-f", "null", "-progress", "pipe:1", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    t = re.findall(r"out_time=(\d+):(\d+):(\d+(?:\.\d+)?)", r.stdout)
    if not t:
        return total
    h, m, sec = t[-1]
    v = int(h) * 3600 + int(m) * 60 + float(sec)
    return min(total, v) if v > 0.5 else total


def video_size(path):
    m = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})", _probe(path))
    return (int(m.group(1)), int(m.group(2))) if m else (1920, 1080)


def has_audio(path):
    return "Audio:" in _probe(path)


def fmt_ts(sec):
    sec = int(sec)
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def srt_ts(sec):
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def load_json(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(p, obj):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(p) + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def safe_name(s, default="file", n=60):
    return re.sub(r"[^\w.\-\u1000-\u109F\uAA60-\uAA7F\uA9E0-\uA9FF]+", "_", s).strip("_")[:n] or default


# ======================= projects =======================
def pdir(pid):
    if not re.fullmatch(r"[0-9a-f]{12}", str(pid)):
        raise ValueError("bad project id")
    return PROJ_DIR / pid


def new_project(name, movie_src=None, movie_ref=None):
    """movie_src = အဆင်သင့်ဖိုင် (copy/move) ၊ movie_ref = CLI အတွက် မူရင်းလမ်းကြောင်းကိုပဲ မှတ်ထား"""
    pid = uuid.uuid4().hex[:12]
    d = pdir(pid)
    d.mkdir(parents=True)
    proj = {"id": pid, "name": name, "created": time.time(), "settings": {}, "rights": {}}
    if movie_ref:
        proj["movie"] = str(Path(movie_ref).resolve())
    elif movie_src:
        dst = d / ("movie" + (Path(name).suffix.lower() or ".mp4"))
        shutil.move(str(movie_src), dst)
        proj["movie"] = str(dst)
    save_json(d / "project.json", proj)
    return pid


def get_project(pid):
    return load_json(pdir(pid) / "project.json")


def update_project(pid, **kw):
    p = get_project(pid) or {}
    p.update(kw)
    save_json(pdir(pid) / "project.json", p)
    return p


def out_dir_of(pid):
    return pdir(pid) / ((get_project(pid) or {}).get("outdir") or "out")


def movie_path(pid):
    p = get_project(pid) or {}
    if not p.get("movie"):
        raise RuntimeError("ဗီဒီယိုဖိုင် မရှိသေးပါ (link ဒေါင်းလုဒ် မပြီးသေး/မအောင်ခဲ့ပါ)")
    return Path(p["movie"])


def list_projects(email=None):
    out = []
    if PROJ_DIR.exists():
        for d in PROJ_DIR.iterdir():
            p = load_json(d / "project.json")
            if p and p.get("mode") != "story" and (email is None or p.get("owner") == email):
                out.append({"id": p["id"], "name": p.get("name", ""), "created": p.get("created", 0),
                            "status": proj_status(p["id"])})
    return sorted(out, key=lambda x: -x["created"])


def proj_status(pid):
    j = JOBS.get(pid)
    if j and j.get("status") in ("queued", "analyzing", "scripting", "need_script", "rendering"):
        return j["status"]
    d = pdir(pid)
    od = out_dir_of(pid)
    if any(od.glob("*.mp4")) if od.exists() else False:
        return "done"
    if (d / "script.json").exists():
        return "review"
    if (d / "analysis.json").exists():
        return "analyzed"
    return "new"


# ======================= 1. Transcribe + scene analysis =======================
_whisper_cache = {}


def transcribe(movie, work, whisper_size, log):
    """return (segments [(start, end, text)], language, audio float32 16kHz mono)"""
    from faster_whisper import WhisperModel
    import numpy as np
    import wave
    wav = work / "audio.wav"
    log("1/5 Audio extract လုပ်နေတယ်...")
    sh(["ffmpeg", "-y", "-i", str(movie), "-vn", "-ac", "1", "-ar", "16000",
        "-c:a", "pcm_s16le", str(wav)])
    log(f"2/5 Transcribe လုပ်နေတယ် (whisper {whisper_size})...")
    # faster-whisper ရဲ့ ကိုယ်ပိုင် decoder (PyAV) က version မကိုက်ရင် error တက်လို့
    # ffmpeg နဲ့ ထုတ်ပြီးသား wav ကို ကိုယ်တိုင်ဖတ်ပြီး array အဖြစ် ပေးတယ်
    with wave.open(str(wav), "rb") as w:
        audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0

    def run(device):
        t0 = time.time()
        log(f"   Whisper model ဖွင့်နေတယ် ({device}) — ပထမဆုံးအကြိမ်ဆို download လုပ်ရလို့ ကြာနိုင်တယ်...")
        key = (whisper_size, device)
        if key not in _whisper_cache:
            _whisper_cache[key] = WhisperModel(whisper_size, device=device, compute_type="int8")
        model = _whisper_cache[key]
        segs, info = model.transcribe(audio, vad_filter=True, beam_size=1)
        dur = float(getattr(info, "duration", 0) or len(audio) / 16000) or 1.0
        out, last = [], -1
        # segs က lazy ဖြစ်လို့ ဒီမှာ အကုန်ဖတ်မှ GPU/CUDA error တွေ ဒီအဆင့်မှာပဲ ပေါ်မယ်
        for s in segs:
            out.append((s.start, s.end, s.text.strip()))
            pct = int(min(99, s.end / dur * 100)) // 10 * 10
            if pct > last:
                last = pct
                log(f"   Transcribe {pct}%  ({int(time.time() - t0)} စက္ကန့်ကြာပြီ)")
                prog(log, 3 + pct * 0.22, f"ပြောစကားကို စာပြောင်းနေတယ် {pct}%")
        log(f"   Transcribe ပြီးပါပြီ ({int(time.time() - t0)} စက္ကန့်)")
        return out, info

    try:
        segs, info = run("auto")  # NVIDIA GPU ရှိရင် သုံးမယ်
    except RuntimeError as e:
        # CUDA library (cublas/cudnn) မပြည့်စုံတာမျိုးဆိုရင် CPU နဲ့ ပြန်လုပ်မယ်
        log(f"   GPU သုံးမရလို့ CPU နဲ့ ပြောင်းလုပ်မယ် ({str(e)[:80]})")
        segs, info = run("cpu")
    return segs, info.language, audio


def detect_cuts(movie, log, thr=0.30):
    """ကင်မရာ/ရှော့ ပြောင်းတဲ့ အချိန်တွေ (စက္ကန့်) ကို ffmpeg scene detection နဲ့ ရှာတယ်"""
    log("2/5 Scene ပြောင်းတဲ့နေရာတွေ ရှာနေတယ် (ကားရှည်ရင် မိနစ်အနည်းငယ် ကြာနိုင်တယ်)...")
    r = subprocess.run(
        [ffmpeg_path(), "-hide_banner", "-i", str(movie), "-an", "-sn",
         "-vf", f"fps=3,scale=320:-2,select='gt(scene,{thr})',showinfo", "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    return sorted({float(t) for t in re.findall(r"pts_time:([\d.]+)", r.stderr)})


def analyze(segs, cuts, audio, total, max_items=96):
    """ကားကို candidate clip တွေအဖြစ် ခွဲပြီး တစ်ခုချင်း 'energy' (အသံကျယ်မှု + ရှော့ပြောင်းမြန်မှု) တွက်တယ်"""
    import numpy as np
    sr = 16000
    n = max(1, int(len(audio) / sr))
    rms = np.sqrt(np.mean(audio[: n * sr].reshape(n, sr) ** 2, axis=1))
    loud_ref = float(np.percentile(rms, 95)) + 1e-9
    end_limit = total * 0.97 if total > 300 else total  # ကားအဆုံး credit တွေ မပါအောင်

    def make(min_len):
        max_len = min_len * 2.5
        out, t0, ci = [], 0.0, 0
        while t0 < end_limit - 3:
            while ci < len(cuts) and cuts[ci] < t0 + min_len:
                ci += 1
            t1 = cuts[ci] if ci < len(cuts) and cuts[ci] - t0 <= max_len else t0 + max_len
            t1 = min(t1, end_limit)
            out.append((t0, t1))
            t0 = t1
        return out

    min_len = 6.0
    spans = make(min_len)
    while len(spans) > max_items:
        min_len *= 1.25
        spans = make(min_len)

    rates = [sum(1 for c in cuts if a <= c < b) / max(b - a, 1) * 10 for a, b in spans]
    cr_ref = (float(np.percentile(rates, 90)) if rates else 0) + 1e-9
    lines, scored, energies = [], [], []
    for (a, b), cr in zip(spans, rates):
        seg_rms = rms[int(a): max(int(a) + 1, int(b))]
        loud = (min(float(seg_rms.mean()) / loud_ref, 1.2) / 1.2) if len(seg_rms) else 0.0
        energy = int(round(9 * (0.55 * loud + 0.45 * min(cr / cr_ref, 1.2) / 1.2)))
        text = " ".join(t for (s0, s1, t) in segs if s1 > a and s0 < b and t)
        text = (text[:120] + "…") if len(text) > 120 else (text or "(no dialogue)")
        lines.append(f"start={int(a)} | {fmt_ts(a)} | {int(b - a)}s | energy {energy} | {text}")
        scored.append((energy, int(a)))
        energies.append(energy)
    top = ", ".join(f"start={s}" for e, s in sorted(scored, reverse=True)[:12])
    return {"shots": "\n".join(lines), "top": top, "count": len(lines), "energies": energies,
            "spans": [[a, b] for a, b in spans], "starts": [int(a) for a, _ in spans], "cuts": list(cuts)}


def make_sheets(movie, info, pd, log, cols=4, rows=3):
    """candidate clip တစ်ခုချင်းရဲ့ ပုံ (frame) ကို frames/ ထဲသိမ်းပြီး start=<စက္ကန့်> အမည်တပ် contact sheet အဖြစ် ပေါင်းတယ်။
    Claude က ဇာတ်လမ်းကို မျက်စိနဲ့ မြင်ပြီး ရေးနိုင်ဖို့ — စကားပြောနည်းတဲ့ ကားတွေမှာ ဒါက အရေးကြီးဆုံးပဲ"""
    from PIL import Image, ImageDraw
    movie = Path(movie)
    pd = Path(pd)
    info = info if isinstance(info, dict) else {}
    cols = max(1, int(cols or 4))
    rows = max(1, int(rows or 3))
    sheets_dir = pd / "sheets"
    frames_dir = pd / "frames"
    sheets_dir.mkdir(parents=True, exist_ok=True)
    frames_dir.mkdir(parents=True, exist_ok=True)

    def _sheet_log(message):
        if callable(log):
            try:
                log(message)
                return
            except Exception:
                pass
        print(message, flush=True)

    def _sheet_num(value, default=None):
        try:
            if value is None:
                return default
            return float(value)
        except (TypeError, ValueError):
            return default

    def _sheet_entry_time(entry):
        """Best representative time (usually the midpoint) for a shot/span."""
        if isinstance(entry, dict):
            for key in ("mid", "middle", "time", "timestamp", "at"):
                value = _sheet_num(entry.get(key))
                if value is not None:
                    return value
            start = _sheet_num(entry.get("start", entry.get("begin", entry.get("from"))))
            end = _sheet_num(entry.get("end", entry.get("to", entry.get("until"))))
            if start is not None and end is not None and end > start:
                return start + (end - start) / 2.0
            if start is not None:
                # A shot start can be a transition frame; nudge into the shot.
                return start + 0.35
            return None
        if isinstance(entry, (list, tuple)):
            nums = [_sheet_num(v) for v in entry]
            nums = [v for v in nums if v is not None]
            if len(nums) >= 2 and nums[1] > nums[0]:
                return nums[0] + (nums[1] - nums[0]) / 2.0
            if nums:
                return nums[0] + 0.35
            return None
        value = _sheet_num(entry)
        return None if value is None else value + 0.35

    total = _sheet_num(info.get("total", info.get("duration")), 0.0) or 0.0
    if total <= 0:
        try:
            total = float(video_duration(movie) or 0)
        except Exception:
            try:
                total = float(duration(movie) or 0)
            except Exception:
                total = 0.0

    times = []
    for key in ("shots", "spans", "starts", "cuts"):
        entries = info.get(key)
        if isinstance(entries, (list, tuple)) and entries:
            found = [_sheet_entry_time(e) for e in entries]
            found = [t for t in found if t is not None]
            if found:
                times = found
                break
    if not times:
        if total > 0:
            count = min(48, max(12, int(total // 5) or 12))
            times = [total * (i + 0.5) / count for i in range(count)]
        else:
            times = [0.5]

    # Chronological, de-duplicated, and capped so a very cut-heavy film does
    # not produce an unbounded number of sheets / AI images.
    times = sorted(times)
    deduped = []
    for t in times:
        if total > 0:
            t = min(max(0.0, t), max(0.0, total - 0.05))
        else:
            t = max(0.0, t)
        if not deduped or abs(t - deduped[-1]) >= 0.45:
            deduped.append(t)
    times = deduped or [0.0]
    max_frames = cols * rows * 10
    if len(times) > max_frames:
        step = (len(times) - 1) / float(max_frames - 1)
        times = [times[int(round(i * step))] for i in range(max_frames)]

    try:
        ff = ffmpeg_path()
    except Exception:
        ff = None
    ff = str(ff) if ff else (shutil.which("ffmpeg") or "")
    if not ff:
        raise RuntimeError(
            "ffmpeg မတွေ့ပါ။ ffmpeg တပ်ဆင်ပါ သို့မဟုတ် imageio-ffmpeg ထည့်ပါ။ "
            "(ffmpeg not found; install ffmpeg or imageio-ffmpeg.)"
        )

    frame_paths = []
    for index, t in enumerate(times, 1):
        frame = frames_dir / ("frame_%04d_%07.2f.jpg" % (index, t))
        if not (frame.is_file() and frame.stat().st_size > 0):
            cmd = [
                ff, "-hide_banner", "-loglevel", "error", "-y",
                "-ss", "%.3f" % t, "-i", str(movie),
                "-frames:v", "1", "-vf", "scale=360:-2", "-q:v", "3",
                str(frame),
            ]
            proc = subprocess.run(cmd, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True)
            if proc.returncode != 0 or not frame.is_file() or frame.stat().st_size == 0:
                # One retry without the scale filter (odd dimensions etc.).
                cmd = [
                    ff, "-hide_banner", "-loglevel", "error", "-y",
                    "-ss", "%.3f" % t, "-i", str(movie),
                    "-frames:v", "1", "-q:v", "3", str(frame),
                ]
                proc = subprocess.run(cmd, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, text=True)
            if proc.returncode != 0 or not frame.is_file() or frame.stat().st_size == 0:
                detail = (proc.stderr or "").strip().splitlines()
                _sheet_log("Frame ထုတ်မရပါ %s: %s" % (
                    fmt_ts(t), detail[-1] if detail else "ffmpeg error"))
                continue
        frame_paths.append((t, frame))
    if not frame_paths:
        raise RuntimeError("Video မှ frame များ ထုတ်မရပါ။ (Could not extract any frames.)")

    # Remove stale sheets only after the new frames are known to exist.
    for old in sheets_dir.glob("sheet_*.jpg"):
        try:
            old.unlink()
        except OSError:
            pass

    thumb_w, thumb_h, label_h, gap = 360, 240, 30, 6
    per_sheet = cols * rows
    sheet_paths = []
    for sheet_index in range(0, len(frame_paths), per_sheet):
        batch = frame_paths[sheet_index:sheet_index + per_sheet]
        sheet_w = cols * thumb_w + (cols + 1) * gap
        sheet_h = rows * (thumb_h + label_h) + (rows + 1) * gap
        sheet = Image.new("RGB", (sheet_w, sheet_h), (18, 18, 20))
        draw = ImageDraw.Draw(sheet)
        for pos, (t, frame) in enumerate(batch):
            col, row = pos % cols, pos // cols
            x = gap + col * (thumb_w + gap)
            y = gap + row * (thumb_h + label_h + gap)
            try:
                with Image.open(frame) as im:
                    im = im.convert("RGB")
                    im.thumbnail((thumb_w, thumb_h))
                    paste_x = x + (thumb_w - im.width) // 2
                    paste_y = y + (thumb_h - im.height) // 2
                    sheet.paste(im, (paste_x, paste_y))
            except Exception as exc:
                _sheet_log("Frame ဖတ်မရပါ %s: %s" % (frame.name, exc))
            number = sheet_index + pos + 1
            try:
                stamp = fmt_ts(t)
            except Exception:
                stamp = "%.1fs" % t
            draw.rectangle([x, y + thumb_h, x + thumb_w, y + thumb_h + label_h],
                           fill=(32, 32, 38))
            draw.text((x + 8, y + thumb_h + 8),
                      "#%02d  %s  (%.1fs)" % (number, stamp, t),
                      fill=(255, 255, 255))
        out = sheets_dir / ("sheet_%02d.jpg" % (len(sheet_paths) + 1))
        sheet.save(str(out), "JPEG", quality=86)
        sheet_paths.append(out)
    _sheet_log("Contact sheet %d ခု ဖန်တီးပြီး (%d frame)။" % (
        len(sheet_paths), len(frame_paths)))
    return sheet_paths


# ---------------------------------------------------------------------------
# Jobs / progress / cancellation
# ---------------------------------------------------------------------------

JOBS = {}
JOBS_LOCK = threading.Lock()
JOB_LOCK = JOBS_LOCK


class JobCancelled(Exception):
    """Raised when the user cancels a running job."""


class NeedScriptInput(Exception):
    """No AI API key was available; the prompt was saved for manual use."""

    def __init__(self, prompt, prompt_path=None):
        self.prompt = prompt
        self.prompt_path = str(prompt_path) if prompt_path else ""
        where = (" Prompt ကို %s တွင် သိမ်းထားပါသည်။" % self.prompt_path) if self.prompt_path else ""
        super().__init__(
            "AI API key မရှိပါ။ Anthropic သို့မဟုတ် Gemini key ထည့်ပါ၊ "
            "သို့မဟုတ် prompt ကို ကိုယ်တိုင် AI ထံ ပို့၍ ရလာသော JSON ကို ပြန်ထည့်ပါ။" + where
        )


# Backwards-friendly alias.
NoApiKeyError = NeedScriptInput


def _a_pid_of(log, pid=None):
    if pid:
        return pid
    if isinstance(log, str) and log:
        return log
    return getattr(log, "pid", None)


def _a_ensure_job(pid):
    with JOBS_LOCK:
        job = JOBS.get(pid)
        if not isinstance(job, dict):
            job = {
                "pid": pid, "status": "running", "progress": 0,
                "message": "", "lines": [], "created": time.time(),
                "updated": time.time(), "cancel": False,
            }
            JOBS[pid] = job
        job.setdefault("lines", [])
        return job


def make_logger(pid):
    """Return log(msg) appending timestamped lines to JOBS[pid] and stdout."""
    _a_ensure_job(pid)

    def log(msg):
        text = str(msg)
        stamp = time.strftime("%H:%M:%S")
        line = "[%s] %s" % (stamp, text)
        with JOBS_LOCK:
            job = JOBS.get(pid)
            if isinstance(job, dict):
                lines = job.setdefault("lines", [])
                lines.append(line)
                if len(lines) > 600:
                    del lines[:-600]
                job["message"] = text
                job["updated"] = time.time()
        print(line, flush=True)

    log.pid = pid
    return log


def prog(log, pct, msg):
    """Update JOBS progress/message (via log.pid) and emit the log line."""
    pid = _a_pid_of(log)
    try:
        pct = float(pct)
    except (TypeError, ValueError):
        pct = 0.0
    pct = max(0.0, min(100.0, pct))
    if pid:
        with JOBS_LOCK:
            job = JOBS.get(pid)
            if not isinstance(job, dict):
                job = {"pid": pid, "lines": [], "created": time.time(),
                       "cancel": False}
                JOBS[pid] = job
            job["progress"] = int(round(pct))
            job["message"] = str(msg)
            job["updated"] = time.time()
            if job.get("status") not in ("done", "error", "cancelled"):
                job["status"] = "running"
    if callable(log):
        log(msg)
    elif isinstance(log, str):
        make_logger(log)(msg)
    else:
        print(str(msg), flush=True)


def check_cancel(pid):
    """Raise JobCancelled if cancellation was requested for pid (or log)."""
    real_pid = _a_pid_of(pid)
    if not real_pid:
        return
    with JOBS_LOCK:
        job = JOBS.get(real_pid) or {}
        cancelled = bool(
            job.get("cancel") or job.get("cancelled")
            or job.get("status") in ("cancelled", "cancelling")
        )
    if cancelled:
        raise JobCancelled("အလုပ်ကို ရပ်တန့်လိုက်ပါသည်။ (Job cancelled.)")


# ---------------------------------------------------------------------------
# Optional package checks (never install silently)
# ---------------------------------------------------------------------------

def ensure_packages(no_install=False):
    """Return missing import names; offer pip install only on a real TTY."""
    wanted = {
        "faster_whisper": "faster-whisper",
        "edge_tts": "edge-tts",
        "PIL": "Pillow",
        "numpy": "numpy",
    }

    def _missing():
        missing = [name for name in wanted
                   if importlib.util.find_spec(name) is None]
        have_ffmpeg = False
        try:
            ff = ffmpeg_path()
            have_ffmpeg = bool(ff) and (Path(str(ff)).exists()
                                        or bool(shutil.which(str(ff))))
        except Exception:
            have_ffmpeg = False
        if not have_ffmpeg:
            have_ffmpeg = bool(shutil.which("ffmpeg"))
        if not have_ffmpeg and importlib.util.find_spec("imageio_ffmpeg") is None:
            missing.append("imageio_ffmpeg")
        return missing

    missing = _missing()
    if not missing:
        return []
    pip_names = dict(wanted)
    pip_names["imageio_ffmpeg"] = "imageio-ffmpeg"
    packages = [pip_names[name] for name in missing]
    print("လိုအပ်သော package များ မရှိသေးပါ: %s" % ", ".join(missing), flush=True)
    print("တပ်ဆင်ရန်: %s -m pip install %s" % (
        sys.executable, " ".join(packages)), flush=True)
    if no_install or not (sys.stdin and sys.stdin.isatty()):
        return missing
    try:
        answer = input("ယခု တပ်ဆင်မလား? Install now? [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return missing
    if answer not in ("y", "yes"):
        return missing
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install"] + packages)
    except Exception as exc:
        print("Package တပ်ဆင်မရပါ: %s" % exc, flush=True)
    return _missing()


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

DEFAULT_SETTINGS = {
    "language": "my",
    "voice": "m_narrator",
    "target_seconds": 95,
    "ratios": ["16:9", "9:16", "1:1"],
    "subtitle_style": "classic",
    "music": "",
    "logo": "",
    "watermark": "",
    "original_audio": "mute",
    "duck_volume": 0.06,
    "music_volume": 0.12,
    "tiktok_part_seconds": 0,
    "whisper_size": "small",
    "rights_owner": "",
    "rights_license": "",
    "rights_notes": "",
    "license": "",
    "notes": "",
    "ai_provider": "auto",
    "tts_engine": "edge",
    "model": "",
    "gemini_model": "",
}


def _a_deepcopy(value):
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def _a_merge_settings(*layers):
    merged = _a_deepcopy(DEFAULT_SETTINGS)
    for layer in layers:
        if not isinstance(layer, dict):
            continue
        for key, value in layer.items():
            if value is not None:
                merged[key] = _a_deepcopy(value)
    # Coerce / validate the fields later stages rely on.
    merged["language"] = str(merged.get("language") or "my").strip().lower()
    merged["voice"] = str(merged.get("voice") or "m_narrator").strip()
    try:
        merged["target_seconds"] = max(10, min(3600, float(merged["target_seconds"])))
    except (TypeError, ValueError):
        merged["target_seconds"] = 95
    if float(merged["target_seconds"]).is_integer():
        merged["target_seconds"] = int(merged["target_seconds"])
    ratios = merged.get("ratios")
    if isinstance(ratios, str):
        ratios = [r.strip() for r in ratios.split(",") if r.strip()]
    allowed_ratios = ("16:9", "9:16", "1:1", "4:5", "21:9")
    clean_ratios = []
    for ratio in ratios or []:
        ratio = str(ratio).strip()
        if ratio in allowed_ratios and ratio not in clean_ratios:
            clean_ratios.append(ratio)
    merged["ratios"] = clean_ratios or list(DEFAULT_SETTINGS["ratios"])
    for key in ("duck_volume", "music_volume"):
        try:
            merged[key] = max(0.0, min(1.0, float(merged[key])))
        except (TypeError, ValueError):
            merged[key] = DEFAULT_SETTINGS[key]
    try:
        merged["tiktok_part_seconds"] = max(0, int(float(merged["tiktok_part_seconds"])))
    except (TypeError, ValueError):
        merged["tiktok_part_seconds"] = 0
    audio_mode = str(merged.get("original_audio") or "mute").strip().lower()
    merged["original_audio"] = {
        "mute": "mute", "muted": "mute", "off": "mute",
        "duck": "duck", "ducked": "duck", "low": "duck",
        "keep": "keep", "original": "keep", "on": "keep",
    }.get(audio_mode, "mute")
    for key in ("music", "logo", "watermark", "whisper_size", "rights_owner",
                "rights_license", "rights_notes", "license", "notes",
                "ai_provider", "tts_engine", "model", "gemini_model"):
        merged[key] = str(merged.get(key) or "").strip()
    # Keep rights_license/license and rights_notes/notes in sync either way.
    merged["rights_license"] = merged["rights_license"] or merged["license"]
    merged["license"] = merged["rights_license"]
    merged["rights_notes"] = merged["rights_notes"] or merged["notes"]
    merged["notes"] = merged["rights_notes"]
    merged["whisper_size"] = merged["whisper_size"] or "small"
    merged["ai_provider"] = (merged["ai_provider"] or "auto").lower()
    merged["tts_engine"] = (merged["tts_engine"] or "edge").lower()
    if not isinstance(merged.get("subtitle_style"), (str, dict)):
        merged["subtitle_style"] = "classic"
    elif isinstance(merged.get("subtitle_style"), str):
        merged["subtitle_style"] = merged["subtitle_style"].strip() or "classic"
    return merged


def get_settings(pid, overrides=None):
    """Defaults <- saved project settings <- overrides, validated."""
    saved = {}
    if pid:
        try:
            project = get_project(pid)
        except Exception:
            project = None
        if isinstance(project, dict):
            if isinstance(project.get("settings"), dict):
                saved = project["settings"]
            else:
                saved = {k: project[k] for k in DEFAULT_SETTINGS if k in project}
    return _a_merge_settings(saved, overrides)


# ---------------------------------------------------------------------------
# Small adapters for prefix helpers whose exact signatures may vary
# ---------------------------------------------------------------------------

def _a_varnames(fn):
    code = getattr(fn, "__code__", None)
    if code is None:
        return []
    return list(code.co_varnames[:code.co_argcount])


def _a_load_json_file(path, default=None):
    path = Path(path)
    if not path.is_file():
        return default
    try:
        names = _a_varnames(load_json)
        if len(names) >= 2:
            return load_json(path, default)
        return load_json(path)
    except TypeError:
        pass
    except Exception:
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _a_save_json_file(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        save_json(path, data)
        if path.is_file():
            return path
    except Exception:
        pass
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return path


def _a_movie_path(pid, project=None):
    """Resolve the movie path whether movie_path() takes a pid or a project."""
    candidates = []
    names = _a_varnames(movie_path)
    order = [project, pid] if (names and "proj" in names[0]) else [pid, project]
    for arg in order:
        if arg is None:
            continue
        try:
            result = movie_path(arg)
        except Exception:
            continue
        if result:
            candidates.append(Path(result))
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    if candidates:
        return candidates[0]
    # Last resort: conventional project layout.
    try:
        pd = Path(pdir(pid))
        for candidate in sorted(pd.iterdir()):
            if candidate.is_file() and candidate.suffix.lower() in LIB_EXTS:
                return candidate
    except Exception:
        pass
    return None


def _a_jsonable(value):
    if isinstance(value, dict):
        return {str(k): _a_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_a_jsonable(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (str, int, bool)) or value is None:
        return value
    if isinstance(value, float):
        return round(value, 4)
    # numpy scalars / other numbers without importing numpy here.
    try:
        return round(float(value), 4)
    except (TypeError, ValueError):
        return str(value)


def _a_norm_segments(segs):
    out = []
    for seg in segs or []:
        if isinstance(seg, dict):
            start = seg.get("start", seg.get("begin", 0))
            end = seg.get("end", seg.get("until", start))
            text = seg.get("text", seg.get("transcript", ""))
            item = dict(seg)
        elif isinstance(seg, (list, tuple)) and len(seg) >= 3:
            start, end, text = seg[0], seg[1], seg[2]
            item = {}
        else:
            continue
        try:
            start = float(start or 0)
            end = float(end or start)
        except (TypeError, ValueError):
            continue
        item.update({"start": round(start, 3), "end": round(max(end, start), 3),
                     "text": str(text or "").strip()})
        out.append(item)
    out.sort(key=lambda s: s["start"])
    return out


def _a_candidate_starts(info):
    starts = []
    if isinstance(info, dict):
        for value in info.get("starts") or []:
            try:
                starts.append(float(value))
            except (TypeError, ValueError):
                pass
        if not starts:
            for key in ("spans", "shots"):
                for entry in info.get(key) or []:
                    if isinstance(entry, dict):
                        value = entry.get("start", entry.get("begin"))
                    elif isinstance(entry, (list, tuple)) and entry:
                        value = entry[0]
                    else:
                        value = entry
                    try:
                        starts.append(float(value))
                    except (TypeError, ValueError):
                        pass
                if starts:
                    break
        if not starts:
            for value in info.get("cuts") or []:
                try:
                    starts.append(float(value))
                except (TypeError, ValueError):
                    pass
    clean = []
    for value in sorted(starts):
        value = max(0.0, value)
        if not clean or abs(value - clean[-1]) >= 0.25:
            clean.append(round(value, 3))
    return clean


def _a_chars_per_second(language):
    return {
        "my": 21.6, "en": 14.0, "th": 18.0, "zh": 5.5, "ja": 7.0,
        "ko": 9.0, "hi": 13.0, "id": 14.0, "vi": 15.0,
    }.get(str(language or "my").lower(), 15.0)


def _a_lang_instruction(language):
    try:
        names = _a_varnames(lang_prompt)
        result = lang_prompt(language) if names else lang_prompt()
        if result:
            return str(result).strip()
    except Exception:
        pass
    if str(language).lower() == "my":
        return "natural spoken Burmese (မြန်မာစကားပြော), not formal written Burmese"
    return "natural spoken language code '%s'" % language


# ---------------------------------------------------------------------------
# Analysis (transcribe + cuts + shots + contact sheets), cached
# ---------------------------------------------------------------------------

def analyze_project(pid, settings, log, force=False):
    """Analyze a project's movie; cache keyed by movie size+mtime hash."""
    settings = get_settings(pid, settings)
    if not callable(log):
        log = make_logger(pid)
    elif not getattr(log, "pid", None):
        try:
            log.pid = pid
        except Exception:
            pass
    check_cancel(pid)
    pd = Path(pdir(pid))
    pd.mkdir(parents=True, exist_ok=True)
    try:
        project = get_project(pid)
    except Exception:
        project = None
    movie = _a_movie_path(pid, project)
    if not movie or not Path(movie).is_file():
        raise FileNotFoundError(
            "Project ထဲတွင် video file မတွေ့ပါ။ (Movie file not found for project %s.)" % pid)
    movie = Path(movie)
    stat = movie.stat()
    cache_key = hashlib.sha256(
        ("%s:%s:%s" % (movie.name, stat.st_size, stat.st_mtime_ns)).encode("utf-8")
    ).hexdigest()
    cache_path = pd / "analysis.json"
    if not force:
        cached = _a_load_json_file(cache_path, None)
        if isinstance(cached, dict) and cached.get("cache_key") == cache_key:
            sheets = cached.get("sheets") or []
            if sheets and all((pd / "sheets" / str(s)).is_file() for s in sheets):
                prog(log, 100, "Analysis cache ကို သုံးပါသည်။")
                return cached
            if not sheets:
                prog(log, 100, "Analysis cache ကို သုံးပါသည်။")
                return cached

    prog(log, 5, "Video စစ်ဆေးနေပါသည်: %s" % movie.name)
    try:
        total = float(video_duration(movie) or 0)
    except Exception:
        total = 0.0
    if total <= 0:
        try:
            total = float(duration(movie) or 0)
        except Exception:
            total = 0.0
    try:
        size = video_size(movie)
    except Exception:
        size = None
    if isinstance(size, dict):
        size = [size.get("width", 0), size.get("height", 0)]
    elif isinstance(size, (list, tuple)) and len(size) >= 2:
        size = [int(size[0] or 0), int(size[1] or 0)]
    else:
        size = [0, 0]

    work = pd / "work"
    work.mkdir(parents=True, exist_ok=True)
    check_cancel(pid)
    prog(log, 15, "အသံကို စာသားပြောင်းနေပါသည် (Whisper: %s)…" % settings["whisper_size"])
    segs, language, audio = transcribe(movie, work, settings["whisper_size"], log)
    segments = _a_norm_segments(segs)
    if total <= 0 and segments:
        total = max(s["end"] for s in segments)

    check_cancel(pid)
    prog(log, 45, "Scene ဖြတ်နေရာများ ရှာနေပါသည်…")
    names = _a_varnames(detect_cuts)
    if len(names) <= 1:
        cuts = detect_cuts(movie)
    elif len(names) == 2:
        second = names[1].lower()
        if any(k in second for k in ("total", "dur", "length")):
            cuts = detect_cuts(movie, total)
        elif any(k in second for k in ("work", "dir", "path", "out")):
            cuts = detect_cuts(movie, work)
        else:
            cuts = detect_cuts(movie, log)
    else:
        second = names[1].lower()
        if any(k in second for k in ("work", "dir", "path", "out")):
            cuts = detect_cuts(movie, work, log)
        else:
            cuts = detect_cuts(movie, total, log)

    check_cancel(pid)
    prog(log, 60, "Shot များကို အဆင့်သတ်မှတ်နေပါသည်…")
    info = analyze(segs, cuts, audio, total)
    if not isinstance(info, dict):
        info = {}
    info = _a_jsonable(info)

    check_cancel(pid)
    prog(log, 75, "Contact sheet များ ဖန်တီးနေပါသည်…")
    sheet_paths = make_sheets(movie, info, pd, log) or []
    sheet_names = [Path(s).name for s in sheet_paths]

    check_cancel(pid)
    starts = _a_candidate_starts(info)
    analysis = {
        "pid": pid,
        "cache_key": cache_key,
        "movie": movie.name,
        "movie_path": str(movie),
        "movie_size": stat.st_size,
        "movie_mtime": stat.st_mtime,
        "language": language or "",
        "total": round(float(total or 0), 3),
        "duration": round(float(total or 0), 3),
        "video_size": size,
        "segments": segments,
        "transcript": segments,
        "spans": info.get("spans") or [],
        "starts": starts,
        "shots": info.get("shots") or [],
        "top": info.get("top") or [],
        "count": info.get("count", len(info.get("shots") or [])),
        "energies": info.get("energies") or [],
        "cuts": info.get("cuts") or _a_jsonable(cuts) or [],
        "sheets": sheet_names,
        "sheet_paths": [str(pd / "sheets" / name) for name in sheet_names],
        "sheets_dir": str(pd / "sheets"),
        "frames_dir": str(pd / "frames"),
        "analyzed_at": time.time(),
    }
    _a_save_json_file(cache_path, analysis)
    prog(log, 100, "Analysis ပြီးပါပြီ: shot %s ခု၊ sheet %d ခု။" % (
        analysis["count"], len(sheet_names)))
    return analysis


def _a_load_analysis(pid):
    pd = Path(pdir(pid))
    analysis = _a_load_json_file(pd / "analysis.json", None)
    return analysis if isinstance(analysis, dict) else None


# ---------------------------------------------------------------------------
# Script prompt / parsing / storage
# ---------------------------------------------------------------------------

def build_script_prompt(pid, settings):
    """Build the AI prompt. The model must reply with ONLY the JSON object."""
    settings = get_settings(pid, settings)
    analysis = _a_load_analysis(pid)
    if not analysis:
        raise RuntimeError(
            "Analysis မရှိသေးပါ။ အရင် analyze လုပ်ပါ။ (Run analysis first.)")
    language = settings["language"]
    target = float(settings["target_seconds"])
    cps = _a_chars_per_second(language)
    target_chars = int(round(target * cps))
    seg_count = max(4, int(round(target / 7.5)))
    seg_chars = int(round(7.5 * cps))
    starts = _a_candidate_starts(analysis)
    int_starts = []
    for value in starts:
        ivalue = int(round(value))
        if ivalue not in int_starts:
            int_starts.append(ivalue)
    if not int_starts:
        total = float(analysis.get("total") or target)
        step = max(5, int(total // max(1, seg_count)) or 5)
        int_starts = list(range(0, max(step, int(total)), step))
    if len(int_starts) > 600:
        step = (len(int_starts) - 1) / 599.0
        int_starts = [int_starts[int(round(i * step))] for i in range(600)]

    transcript = analysis.get("segments") or analysis.get("transcript") or []
    lines = []
    for seg in transcript:
        text = str(seg.get("text") or "").strip()
        if text:
            lines.append("[%s-%s] %s" % (
                fmt_ts(seg.get("start", 0)), fmt_ts(seg.get("end", 0)), text))
    excerpt = "\n".join(lines)
    if len(excerpt) > 14000:
        # Sample head/middle/tail evenly instead of losing the ending.
        keep, used = [], 0
        stride = max(1, len(lines) // 220)
        for line in lines[::stride]:
            if used + len(line) > 14000:
                break
            keep.append(line)
            used += len(line) + 1
        excerpt = "\n".join(keep) + "\n[transcript excerpt sampled evenly]"
    if not excerpt:
        excerpt = "(no transcript text; rely only on the contact-sheet frames)"

    shots_blob = json.dumps(
        {"shots": analysis.get("shots") or [], "top": analysis.get("top") or []},
        ensure_ascii=False)
    if len(shots_blob) > 6000:
        shots_blob = shots_blob[:6000] + "…[truncated]"

    rights = []
    if settings.get("rights_owner"):
        rights.append("rights owner: %s" % settings["rights_owner"])
    if settings.get("rights_license"):
        rights.append("license/permission: %s" % settings["rights_license"])
    if settings.get("rights_notes"):
        rights.append("notes: %s" % settings["rights_notes"])
    rights_text = "; ".join(rights) if rights else (
        "not stated — do not claim ownership or permission in the script")

    return """You are writing a movie-recap narration script from the attached contact sheets (each frame is labelled with its timestamp) and the transcript excerpt below.

Reply with ONLY one JSON object. No markdown fences, no explanation, no text before or after the JSON.

Exact JSON shape:
{"title": "...", "description": "...", "hashtags": ["#...", "#..."], "segments": [{"start": 0, "text": "...", "emotion": "neutral"}]}

Rules:
- Write in %s. For Burmese this means everyday spoken Burmese a narrator would actually say aloud (စကားပြော), not formal/literary written style (စာသား). Keep proper names as they are; avoid English words except unavoidable proper names.
- Target narration length: about %d seconds, i.e. about %d characters total at roughly %.1f characters/second. Aim for about %d segments; each segment roughly 5-9 seconds (about %d characters). Do not write far more or far less.
- The FIRST segment is a hook for the first 10 seconds: start with the most gripping question, danger, secret or twist, without spoiling the ending. Then tell the story chronologically.
- Every segment "start" MUST be an integer chosen from this candidate starts list (seconds): %s
- Segment starts must be strictly increasing and spread across the whole film, including near the end. Prefer the interesting/high-energy shots listed under "top".
- Each segment text must describe what is visible/heard around its start time. Attribute dialogue clearly when the transcript supports it (for example: သူက "…" လို့ ပြောပါတယ်). Never invent dialogue, names, places, relationships or events that are not supported by the frames or transcript. If something is unclear, describe only what is visible.
- "emotion" must be one of: neutral, excited, tense, sad, happy, fearful, angry, calm, mysterious, dramatic, romantic, funny.
- "title": a short, clickable title in the narration language. "description": 1-3 sentences. "hashtags": 5-10 hashtags, each starting with #, no spaces inside a hashtag.
- Rights note (%s): do not state or imply ownership/permission beyond this note, and do not include copyrighted lyrics or long verbatim dialogue.

Film duration: %s (%s seconds). Transcript language detected: %s.
Shots/top (JSON): %s

Transcript excerpt:
%s
""" % (
        _a_lang_instruction(language), int(round(target)), target_chars, cps,
        seg_count, seg_chars, json.dumps(int_starts), rights_text,
        fmt_ts(analysis.get("total") or 0), analysis.get("total") or 0,
        analysis.get("language") or "unknown", shots_blob, excerpt,
    )


def _a_extract_json(text):
    if isinstance(text, dict):
        return text
    if isinstance(text, list):
        return {"segments": text}
    raw = str(text or "").strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except Exception:
        pass
    # Find the first balanced {...} or [...] object, respecting strings.
    for opener, closer in (("{", "}"), ("[", "]")):
        start = raw.find(opener)
        while start != -1:
            depth, in_string, escaped = 0, False, False
            for pos in range(start, len(raw)):
                ch = raw[pos]
                if in_string:
                    if escaped:
                        escaped = False
                    elif ch == "\\":
                        escaped = True
                    elif ch == '"':
                        in_string = False
                    continue
                if ch == '"':
                    in_string = True
                elif ch == opener:
                    depth += 1
                elif ch == closer:
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(raw[start:pos + 1])
                        except Exception:
                            break
            start = raw.find(opener, start + 1)
    return None


def parse_script_reply(text, info, settings):
    """Validate/repair an AI reply into a script dict. Burmese error if none."""
    settings = _a_merge_settings(settings)
    data = _a_extract_json(text)
    if isinstance(data, list):
        data = {"segments": data}
    if not isinstance(data, dict):
        raise ValueError(
            "AI အဖြေထဲတွင် JSON script မတွေ့ပါ။ JSON သက်သက်သာ ပြန်ပို့ခိုင်းပါ။ "
            "(No JSON script found in the AI reply.)")
    raw_segments = data.get("segments") or data.get("script") or data.get("scenes") or []
    if not isinstance(raw_segments, list) or not raw_segments:
        raise ValueError(
            "AI script ထဲတွင် segments မပါပါ။ ပြန်စမ်းပါ။ "
            "(The AI script has no segments.)")
    candidates = _a_candidate_starts(info if isinstance(info, dict) else {})
    allowed_emotions = {
        "neutral", "excited", "tense", "sad", "happy", "fearful", "angry",
        "calm", "mysterious", "dramatic", "romantic", "funny",
    }
    cps = _a_chars_per_second(settings["language"])
    cleaned = []
    for entry in raw_segments:
        if isinstance(entry, str):
            entry = {"text": entry}
        if not isinstance(entry, dict):
            continue
        seg_text = re.sub(r"\s+", " ", str(
            entry.get("text") or entry.get("narration") or "")).strip()
        if not seg_text:
            continue
        try:
            start = float(entry.get("start", entry.get("time", 0)) or 0)
        except (TypeError, ValueError):
            start = 0.0
        start = max(0.0, start)
        if candidates:
            start = min(candidates, key=lambda c: (abs(c - start), c))
        emotion = str(entry.get("emotion") or "neutral").strip().lower()
        if emotion not in allowed_emotions:
            emotion = "neutral"
        cleaned.append({
            "start": int(round(start)),
            "text": seg_text,
            "emotion": emotion,
            "voice": str(entry.get("voice") or settings["voice"]),
            "chars": len(seg_text),
            "duration_est": round(len(seg_text) / cps, 2) if cps else 0,
        })
    if not cleaned:
        raise ValueError(
            "AI script segments များတွင် စာသား မပါပါ။ ပြန်စမ်းပါ။ "
            "(The AI script segments contain no text.)")
    cleaned.sort(key=lambda s: s["start"])
    deduped = []
    for seg in cleaned:
        if deduped and deduped[-1]["start"] == seg["start"]:
            if len(seg["text"]) > len(deduped[-1]["text"]):
                deduped[-1] = seg
            continue
        deduped.append(seg)
    for index, seg in enumerate(deduped, 1):
        seg["id"] = "seg-%03d" % index

    title = re.sub(r"\s+", " ", str(data.get("title") or "")).strip()
    if not title:
        title = "ရုပ်ရှင် အကျဉ်းချုပ်" if settings["language"] == "my" else "Movie Recap"
    description = re.sub(r"\s+", " ", str(data.get("description") or "")).strip()
    if not description:
        description = deduped[0]["text"][:180]
    hashtags = []
    raw_tags = data.get("hashtags") or data.get("tags") or []
    if isinstance(raw_tags, str):
        raw_tags = re.split(r"[\s,]+", raw_tags)
    for tag in raw_tags or []:
        tag = re.sub(r"\s+", "", str(tag or "").strip())
        if not tag:
            continue
        if not tag.startswith("#"):
            tag = "#" + tag
        if tag not in hashtags:
            hashtags.append(tag)
    if not hashtags:
        hashtags = ["#MovieRecap", "#ရုပ်ရှင်အကျဉ်းချုပ်"] \
            if settings["language"] == "my" else ["#MovieRecap"]
    return {
        "title": title,
        "description": description,
        "hashtags": hashtags[:12],
        "language": settings["language"],
        "voice": settings["voice"],
        "target_seconds": settings["target_seconds"],
        "segments": deduped,
    }


def save_script(pid, script):
    """Save script.json in the project dir; return its Path."""
    pd = Path(pdir(pid))
    pd.mkdir(parents=True, exist_ok=True)
    return _a_save_json_file(pd / "script.json", _a_jsonable(script))


def load_script(pid):
    """Return the saved script dict, or None if there is none yet."""
    pd = Path(pdir(pid))
    script = _a_load_json_file(pd / "script.json", None)
    return script if isinstance(script, dict) else None


# ---------------------------------------------------------------------------
# AI calls (Anthropic / Gemini) via urllib; keys are never logged
# ---------------------------------------------------------------------------

def _a_log_line(log, message):
    if callable(log):
        log(message)
    else:
        print(str(message), flush=True)


def _a_scrub(text, secrets):
    out = str(text or "")
    for secret in secrets or []:
        if secret and len(str(secret)) >= 8:
            out = out.replace(str(secret), "[redacted]")
    return out


def _a_api_error_message(body):
    try:
        data = json.loads(body)
    except Exception:
        return str(body or "")[:400]
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict):
            return str(error.get("message") or error)[:400]
        if error:
            return str(error)[:400]
        if data.get("message"):
            return str(data["message"])[:400]
    return str(data)[:400]


def _a_http_json(url, payload, headers, log, timeout=180, retries=3):
    """POST JSON, retrying transient 429/5xx/network errors with backoff.

    Auth/model errors (400/401/403/404) fail fast. Header values (API keys)
    are scrubbed from every error message and never logged.
    """
    secrets = list((headers or {}).values())
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    all_headers = {"Content-Type": "application/json",
                   "User-Agent": "BurmeseMovieRecapStudio/1.0"}
    all_headers.update(headers or {})
    last_error = None
    for attempt in range(retries + 1):
        request = urllib.request.Request(url, data=body, headers=all_headers,
                                         method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8", "replace")
            try:
                return json.loads(raw) if raw.strip() else {}
            except Exception:
                raise RuntimeError("AI server မှ JSON မဟုတ်သော အဖြေ ရပါသည်။")
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8", "replace")
            except Exception:
                detail = ""
            message = _a_scrub(_a_api_error_message(detail), secrets)
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                delay = min(30.0, 2.0 * (2 ** attempt)) + random.uniform(0, 0.5)
                _a_log_line(log, "AI server အလုပ်များနေပါသည် (HTTP %s)။ "
                                 "%.0f စက္ကန့်အကြာတွင် ပြန်စမ်းပါမည်…" % (exc.code, delay))
                time.sleep(delay)
                continue
            if exc.code in (401, 403):
                raise RuntimeError(
                    "API key မှားနေပါသည် သို့မဟုတ် ခွင့်ပြုချက် မရှိပါ (HTTP %s): %s"
                    % (exc.code, message))
            if exc.code == 404:
                raise RuntimeError(
                    "Model မတွေ့ပါ (HTTP 404)။ Model အမည် စစ်ပါ: %s" % message)
            if exc.code == 429:
                raise RuntimeError(
                    "API quota / rate limit ပြည့်နေပါသည် (HTTP 429): %s" % message)
            raise RuntimeError("AI API error (HTTP %s): %s" % (exc.code, message))
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = exc
            if attempt < retries:
                delay = min(30.0, 2.0 * (2 ** attempt)) + random.uniform(0, 0.5)
                _a_log_line(log, "ကွန်ရက် အမှား (%s)။ %.0f စက္ကန့်အကြာတွင် "
                                 "ပြန်စမ်းပါမည်…" % (type(exc).__name__, delay))
                time.sleep(delay)
                continue
            raise RuntimeError(
                "AI server သို့ ဆက်သွယ်၍ မရပါ: %s" % _a_scrub(exc, secrets))
    raise RuntimeError("AI API call မအောင်မြင်ပါ: %s" % _a_scrub(last_error, secrets))


def _a_pick_sheets(sheets_paths, limit=12):
    paths = [Path(p) for p in (sheets_paths or []) if p and Path(p).is_file()]
    if len(paths) <= limit:
        return paths
    step = (len(paths) - 1) / float(limit - 1)
    return [paths[int(round(i * step))] for i in range(limit)]


def _a_image_data(path):
    import base64
    path = Path(path)
    if path.stat().st_size > 4_500_000:
        return None, None
    mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".png": "image/png", ".webp": "image/webp"}.get(
                path.suffix.lower(), "image/jpeg")
    return mime, base64.b64encode(path.read_bytes()).decode("ascii")


def call_anthropic(prompt, sheets_paths, api_key, model, log):
    """Call Anthropic Messages API with contact-sheet images; return text."""
    if not api_key:
        raise RuntimeError("Anthropic API key မရှိပါ။")
    model = str(model or MODEL or "").strip()
    if not model:
        raise RuntimeError("Anthropic model အမည် မရှိပါ။ RECAP_MODEL သတ်မှတ်ပါ။")
    content = []
    for sheet in _a_pick_sheets(sheets_paths, 12):
        mime, data = _a_image_data(sheet)
        if data:
            content.append({"type": "image", "source": {
                "type": "base64", "media_type": mime, "data": data}})
    content.append({"type": "text", "text": str(prompt)})
    _a_log_line(log, "Claude (%s) ထံ sheet %d ခုဖြင့် script တောင်းနေပါသည်…" % (
        model, len(content) - 1))
    result = _a_http_json(
        "https://api.anthropic.com/v1/messages",
        {"model": model, "max_tokens": 8192, "temperature": 0.7,
         "messages": [{"role": "user", "content": content}]},
        {"x-api-key": api_key, "anthropic-version": "2023-06-01"},
        log, timeout=240, retries=3)
    texts = []
    for block in result.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            texts.append(str(block.get("text") or ""))
    text = "\n".join(t for t in texts if t.strip()).strip()
    if not text:
        raise RuntimeError(
            "Claude မှ စာသား အဖြေ မရပါ (stop_reason: %s)။"
            % result.get("stop_reason", "unknown"))
    return text


def call_gemini(prompt, sheets_paths, api_key, model, log):
    """Call Gemini generateContent with contact-sheet images; return text."""
    if not api_key:
        raise RuntimeError("Gemini API key မရှိပါ။")
    model = str(model or os.environ.get("GEMINI_MODEL")
                or "gemini-flash-latest").strip()
    parts = []
    for sheet in _a_pick_sheets(sheets_paths, 12):
        mime, data = _a_image_data(sheet)
        if data:
            parts.append({"inline_data": {"mime_type": mime, "data": data}})
    parts.append({"text": str(prompt)})
    _a_log_line(log, "Gemini (%s) ထံ sheet %d ခုဖြင့် script တောင်းနေပါသည်…" % (
        model, len(parts) - 1))
    result = _a_http_json(
        "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent"
        % urllib.request.quote(model, safe=""),
        {"contents": [{"role": "user", "parts": parts}],
         "generationConfig": {"temperature": 0.7, "maxOutputTokens": 8192,
                              "responseMimeType": "application/json"}},
        {"x-goog-api-key": api_key},
        log, timeout=240, retries=3)
    candidates = result.get("candidates") or []
    if not candidates:
        feedback = result.get("promptFeedback") or {}
        raise RuntimeError(
            "Gemini မှ အဖြေ မရပါ (block reason: %s)။"
            % feedback.get("blockReason", "unknown"))
    texts = []
    for part in ((candidates[0].get("content") or {}).get("parts") or []):
        if isinstance(part, dict) and part.get("text"):
            texts.append(str(part["text"]))
    text = "\n".join(texts).strip()
    if not text:
        raise RuntimeError(
            "Gemini မှ စာသား အဖြေ မရပါ (finishReason: %s)။"
            % candidates[0].get("finishReason", "unknown"))
    return text


def _a_api_key(api_keys, *names):
    if isinstance(api_keys, str):
        return api_keys.strip()
    if isinstance(api_keys, dict):
        for name in names:
            value = api_keys.get(name)
            if value and str(value).strip():
                return str(value).strip()
    return ""


def generate_script(pid, settings, api_keys, log):
    """Generate + save script.json via Anthropic, else Gemini.

    With no key, the prompt is saved to prompt.txt and NeedScriptInput is
    raised so the UI can offer manual paste-back.
    """
    settings = get_settings(pid, settings)
    if not callable(log):
        log = make_logger(pid)
    check_cancel(pid)
    pd = Path(pdir(pid))
    pd.mkdir(parents=True, exist_ok=True)
    prompt = build_script_prompt(pid, settings)
    prompt_path = pd / "prompt.txt"
    prompt_path.write_text(prompt, encoding="utf-8")

    analysis = _a_load_analysis(pid) or {}
    sheets = [pd / "sheets" / str(name) for name in analysis.get("sheets") or []]
    sheets = [s for s in sheets if s.is_file()]
    if not sheets:
        sheets = sorted((pd / "sheets").glob("sheet_*.jpg"))

    anthropic_key = _a_api_key(api_keys, "anthropic", "claude", "ANTHROPIC_API_KEY")
    gemini_key = _a_api_key(api_keys, "gemini", "google", "GEMINI_API_KEY")
    provider = settings.get("ai_provider") or "auto"
    order = ["anthropic", "gemini"]
    if provider in ("gemini", "google"):
        order = ["gemini", "anthropic"]
    elif provider in ("anthropic", "claude"):
        order = ["anthropic", "gemini"]

    reply = None
    used = ""
    for name in order:
        check_cancel(pid)
        if name == "anthropic" and anthropic_key:
            prog(log, 20, "Claude ဖြင့် script ရေးနေပါသည်…")
            reply = call_anthropic(
                prompt, sheets, anthropic_key,
                settings.get("model") or MODEL, log)
            used = "anthropic"
            break
        if name == "gemini" and gemini_key:
            prog(log, 20, "Gemini ဖြင့် script ရေးနေပါသည်…")
            reply = call_gemini(
                prompt, sheets, gemini_key,
                settings.get("gemini_model")
                or os.environ.get("GEMINI_MODEL") or "gemini-flash-latest", log)
            used = "gemini"
            break
    if reply is None:
        raise NeedScriptInput(prompt, prompt_path)

    check_cancel(pid)
    prog(log, 80, "Script ကို စစ်ဆေး/ပြင်ဆင်နေပါသည်…")
    script = parse_script_reply(reply, analysis, settings)
    script["provider"] = used
    save_script(pid, script)
    prog(log, 100, "Script ပြီးပါပြီ: segment %d ခု။" % len(script["segments"]))
    return script


# ---------------------------------------------------------------------------
# Text-to-speech (edge-tts preferred for Burmese; Gemini TTS optional)
# ---------------------------------------------------------------------------

_EMOTION_TWEAKS = {
    # emotion: (rate %, pitch Hz, volume %)
    "neutral": (0, 0, 0), "excited": (10, 8, 5), "happy": (5, 5, 0),
    "tense": (6, -3, 3), "fearful": (8, 6, 0), "sad": (-10, -6, -5),
    "calm": (-6, -2, -3), "mysterious": (-5, -5, -2), "angry": (8, -2, 8),
    "dramatic": (-3, -3, 3), "romantic": (-5, 2, -3), "funny": (6, 6, 0),
}

_GEMINI_VOICES = {
    "Zephyr", "Puck", "Charon", "Kore", "Fenrir", "Leda", "Orus", "Aoede",
    "Callirrhoe", "Autonoe", "Enceladus", "Iapetus", "Umbriel", "Algieba",
    "Despina", "Erinome", "Algenib", "Rasalgethi", "Laomedeia", "Achernar",
    "Alnilam", "Schedar", "Gacrux", "Pulcherrima", "Achird", "Zubenelgenubi",
    "Vindemiatrix", "Sadachbia", "Sadaltager", "Sulafat",
}


def _a_voice_value(value):
    """Extract an edge voice name from a str/dict voice definition."""
    if isinstance(value, dict):
        for key in ("edge", "edge_voice", "voice", "name", "id"):
            if value.get(key):
                return str(value[key])
        return ""
    return str(value or "")


def _a_voice_info(voice_id, settings):
    """Resolve voice_id via the prefix resolve_voice()/VOICES, defensively."""
    settings = settings if isinstance(settings, dict) else {}
    language = str(settings.get("language") or "my")
    voice_id = str(voice_id or settings.get("voice") or "m_narrator")
    info = {}
    try:
        names = _a_varnames(resolve_voice)
        if len(names) >= 2:
            first, second = names[0].lower(), names[1].lower()
            if "lang" in first and "lang" not in second:
                resolved = resolve_voice(language, voice_id)
            else:
                resolved = resolve_voice(voice_id, language)
        elif len(names) == 1:
            resolved = resolve_voice(
                dict(settings, voice=voice_id) if "setting" in names[0].lower()
                else voice_id)
        else:
            resolved = resolve_voice()
        if isinstance(resolved, dict):
            info.update(resolved)
        elif resolved:
            info["edge_voice"] = str(resolved)
    except Exception:
        pass
    try:
        if isinstance(VOICES, dict) and isinstance(VOICES.get(voice_id), dict):
            for key, value in VOICES[voice_id].items():
                info.setdefault(key, value)
    except Exception:
        pass

    edge_voice = _a_voice_value(
        info.get("edge_voice") or info.get("edge") or info.get("voice"))
    if not edge_voice:
        if "Neural" in voice_id or re.match(r"^[a-z]{2}-[A-Z]{2}-", voice_id):
            edge_voice = voice_id
        elif voice_id.startswith(("f_", "female")) or "nilar" in voice_id.lower():
            edge_voice = _a_voice_value(NILAR) or "my-MM-NilarNeural"
        elif language == "my":
            edge_voice = _a_voice_value(THIHA) or "my-MM-ThihaNeural"
        else:
            edge_voice = "en-US-AriaNeural"
    gemini_voice = str(info.get("gemini_voice") or info.get("gemini") or "")
    if gemini_voice not in _GEMINI_VOICES:
        if voice_id in _GEMINI_VOICES:
            gemini_voice = voice_id
        elif voice_id.startswith(("f_", "female")) or "nilar" in voice_id.lower():
            gemini_voice = "Kore"
        else:
            gemini_voice = "Charon"
    return {
        "id": voice_id, "edge_voice": edge_voice, "gemini_voice": gemini_voice,
        "rate": info.get("rate"), "pitch": info.get("pitch"),
        "volume": info.get("volume"),
    }


def _a_percent(value, default=0):
    if value is None or value == "":
        return default
    if isinstance(value, (int, float)):
        number = float(value)
        if -1.0 < number < 1.0 and number != 0:
            number *= 100.0
        return int(round(number))
    match = re.search(r"[+-]?\d+(?:\.\d+)?", str(value))
    return int(round(float(match.group(0)))) if match else default


def _a_clean_tts_text(text):
    text = re.sub(r"[*_`#>]+", " ", str(text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text


async def edge_tts_generate(text, voice_id, out_path, emotion):
    """Synthesize one segment with edge-tts; return the output Path."""
    import edge_tts
    text = _a_clean_tts_text(text)
    if not text:
        raise ValueError("TTS အတွက် စာသား မရှိပါ။ (Empty TTS text.)")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    info = _a_voice_info(voice_id, {})
    tweak = _EMOTION_TWEAKS.get(str(emotion or "neutral").lower(), (0, 0, 0))
    rate = max(-50, min(80, _a_percent(info.get("rate")) + tweak[0]))
    pitch = max(-30, min(30, _a_percent(info.get("pitch")) + tweak[1]))
    volume = max(-50, min(50, _a_percent(info.get("volume")) + tweak[2]))
    communicate = edge_tts.Communicate(
        text, info["edge_voice"],
        rate="%+d%%" % rate, pitch="%+dHz" % pitch, volume="%+d%%" % volume)
    await communicate.save(str(out_path))
    if not out_path.is_file() or out_path.stat().st_size == 0:
        raise RuntimeError("edge-tts မှ အသံ file မရပါ။ (edge-tts produced no audio.)")
    return out_path


def gemini_tts_generate(text, voice_id, out_wav, api_key, log):
    """Synthesize one segment with Gemini TTS; decode PCM into a WAV file.

    Honest failure: if the model/account does not return audio, this raises
    with the API's reason instead of writing a silent/empty file.
    """
    import base64
    import wave
    if not api_key:
        raise RuntimeError("Gemini TTS အတွက် Gemini API key မရှိပါ။")
    text = _a_clean_tts_text(text)
    if not text:
        raise ValueError("TTS အတွက် စာသား မရှိပါ။ (Empty TTS text.)")
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    model = str(os.environ.get("GEMINI_TTS_MODEL")
                or "gemini-2.5-flash-preview-tts").strip()
    voice = _a_voice_info(voice_id, {})["gemini_voice"]
    prompt = ("Read the following text aloud exactly as written, in a natural "
              "spoken narration voice. Do not add, skip or translate any words:\n\n"
              + text)
    _a_log_line(log, "Gemini TTS (%s, %s) ဖြင့် အသံထုတ်နေပါသည်…" % (model, voice))
    result = _a_http_json(
        "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent"
        % urllib.request.quote(model, safe=""),
        {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
         "generationConfig": {
             "responseModalities": ["AUDIO"],
             "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {
                 "voiceName": voice}}}}},
        {"x-goog-api-key": api_key},
        log, timeout=180, retries=2)
    candidates = result.get("candidates") or []
    inline = None
    spoken_text = ""
    if candidates:
        for part in ((candidates[0].get("content") or {}).get("parts") or []):
            if not isinstance(part, dict):
                continue
            inline = part.get("inlineData") or part.get("inline_data") or inline
            if part.get("text"):
                spoken_text += str(part["text"])
    if not inline or not inline.get("data"):
        reason = ""
        if candidates:
            reason = str(candidates[0].get("finishReason") or "")
        detail = (" finishReason=%s" % reason) if reason else ""
        if spoken_text.strip():
            detail += " model replied with text instead of audio: %s" % spoken_text[:160]
        raise RuntimeError(
            "Gemini TTS မှ အသံ မရပါ။ Model/account က audio output ကို "
            "မပံ့ပိုးနိုင်ပါ။%s" % detail)
    try:
        audio_bytes = base64.b64decode(inline["data"])
    except Exception:
        raise RuntimeError("Gemini TTS အသံ data ကို decode လုပ်၍ မရပါ။")
    mime = str(inline.get("mimeType") or inline.get("mime_type") or "")
    if audio_bytes[:4] == b"RIFF":
        out_wav.write_bytes(audio_bytes)
        return out_wav
    rate_match = re.search(r"rate=(\d+)", mime)
    sample_rate = int(rate_match.group(1)) if rate_match else 24000
    if len(audio_bytes) % 2:
        audio_bytes = audio_bytes[:-1]
    if not audio_bytes:
        raise RuntimeError("Gemini TTS မှ အသံ data အလွတ် ရပါသည်။")
    with wave.open(str(out_wav), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)  # 16-bit PCM
        wav.setframerate(sample_rate)
        wav.writeframes(audio_bytes)
    return out_wav


def _a_run_coro(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    # Already inside an event loop: run the coroutine on its own thread.
    outcome = {}

    def _runner():
        try:
            outcome["value"] = asyncio.run(coro)
        except BaseException as exc:  # re-raised on the calling thread
            outcome["error"] = exc

    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()
    thread.join()
    if "error" in outcome:
        raise outcome["error"]
    return outcome.get("value")


def _a_measure_duration(path):
    for arg in (path, str(path)):
        try:
            value = float(duration(arg) or 0)
        except Exception:
            continue
        if value > 0:
            return value
    return 0.0


def synthesize_segment(pid, seg, settings, api_keys, log, force=False):
    """Synthesize (or reuse cached) narration audio for one segment.

    Cache: pd/tts/<hash>.<ext>, hash over text+voice+emotion+language+engine.
    Edge TTS is preferred for Burmese; Gemini is used only when
    settings["tts_engine"] == "gemini" and a Gemini key is present.
    Stores seg["audio"] (filename), seg["audio_path"] and seg["duration"].
    """
    settings = get_settings(pid, settings)
    if not callable(log):
        log = make_logger(pid)
    check_cancel(pid)
    if not isinstance(seg, dict):
        raise ValueError("Segment ပုံစံ မှားနေပါသည်။")
    text = _a_clean_tts_text(seg.get("text"))
    if not text:
        raise ValueError("Segment %s တွင် စာသား မရှိပါ။" % seg.get("id", ""))
    voice_id = str(seg.get("voice") or settings["voice"])
    emotion = str(seg.get("emotion") or "neutral").lower()
    gemini_key = _a_api_key(api_keys, "gemini", "google", "GEMINI_API_KEY")
    engine = "edge"
    if settings.get("tts_engine") == "gemini":
        if gemini_key:
            engine = "gemini"
        else:
            _a_log_line(log, "Gemini key မရှိသဖြင့် edge-tts ကို သုံးပါသည်။")

    pd = Path(pdir(pid))
    tts_dir = pd / "tts"
    tts_dir.mkdir(parents=True, exist_ok=True)

    def _cache_path(for_engine):
        digest = hashlib.sha256("\x1f".join([
            text, voice_id, emotion, settings["language"], for_engine,
        ]).encode("utf-8")).hexdigest()[:24]
        ext = ".wav" if for_engine == "gemini" else ".mp3"
        return tts_dir / (digest + ext), digest

    out_path, digest = _cache_path(engine)
    cached_duration = 0.0
    if not force and out_path.is_file() and out_path.stat().st_size > 0:
        cached_duration = _a_measure_duration(out_path)
    if cached_duration <= 0:
        tmp_path = tts_dir / (".%s.tmp%s" % (out_path.stem, out_path.suffix))
        try:
            if engine == "gemini":
                gemini_tts_generate(text, voice_id, tmp_path, gemini_key, log)
            else:
                _a_run_coro(edge_tts_generate(text, voice_id, tmp_path, emotion))
        except JobCancelled:
            raise
        except Exception as exc:
            try:
                tmp_path.unlink()
            except OSError:
                pass
            # Explicit, logged fallback only when the other engine can work.
            if engine == "edge" and gemini_key:
                _a_log_line(log, "edge-tts မအောင်မြင်ပါ (%s)။ Gemini TTS ဖြင့် "
                                 "ပြန်စမ်းပါသည်။" % exc)
                engine = "gemini"
                out_path, digest = _cache_path(engine)
                tmp_path = tts_dir / (".%s.tmp%s" % (out_path.stem, out_path.suffix))
                if not (out_path.is_file() and _a_measure_duration(out_path) > 0):
                    gemini_tts_generate(text, voice_id, tmp_path, gemini_key, log)
                    tmp_path.replace(out_path)
            elif engine == "gemini":
                _a_log_line(log, "Gemini TTS မအောင်မြင်ပါ (%s)။ edge-tts ဖြင့် "
                                 "ပြန်စမ်းပါသည်။" % exc)
                engine = "edge"
                out_path, digest = _cache_path(engine)
                tmp_path = tts_dir / (".%s.tmp%s" % (out_path.stem, out_path.suffix))
                if not (out_path.is_file() and _a_measure_duration(out_path) > 0):
                    _a_run_coro(edge_tts_generate(text, voice_id, tmp_path, emotion))
                    tmp_path.replace(out_path)
            else:
                raise
        else:
            tmp_path.replace(out_path)
    measured = _a_measure_duration(out_path)
    if measured <= 0:
        raise RuntimeError(
            "TTS အသံ၏ ကြာချိန်ကို တိုင်း၍ မရပါ: %s" % out_path.name)
    seg["voice"] = voice_id
    seg["emotion"] = emotion
    seg["audio"] = out_path.name
    seg["audio_path"] = str(out_path)
    seg["duration"] = round(measured, 3)
    seg["tts_engine"] = engine
    seg["tts_hash"] = digest
    return seg


def synthesize_all(pid, script, settings, api_keys, log, force=False):
    """Synthesize every segment of a script dict (or a bare segment list).

    script=None loads the saved script.json. A script dict is re-saved with
    audio/duration filled in (including partial progress on cancellation).
    """
    settings = get_settings(pid, settings)
    if not callable(log):
        log = make_logger(pid)
    if script is None:
        script = load_script(pid)
    if isinstance(script, dict):
        segments = script.get("segments") or []
    elif isinstance(script, list):
        segments = script
    else:
        raise ValueError("Script မရှိပါ။ အရင် script ထုတ်ပါ။ (No script to synthesize.)")
    if not segments:
        raise ValueError("Script ထဲတွင် segments မပါပါ။")
    total = len(segments)
    try:
        for index, seg in enumerate(segments, 1):
            check_cancel(pid)
            prog(log, (index - 1) * 100.0 / total,
                 "အသံထုတ်နေပါသည် %d/%d (%s)…" % (index, total, seg.get("id", "")))
            synthesize_segment(pid, seg, settings, api_keys, log, force=force)
    except BaseException:
        if isinstance(script, dict):
            try:
                save_script(pid, script)
            except Exception:
                pass
        raise
    if isinstance(script, dict):
        save_script(pid, script)
    prog(log, 100, "အသံထုတ်ပြီး segment %d ခု။" % total)
    return script


# ---------------------------------------------------------------------------
# Subtitle cards
# ---------------------------------------------------------------------------

def _a_split_text_balanced(text, count):
    """Split text into `count` roughly equal chunks at natural boundaries."""
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if count <= 1 or len(text) <= count:
        return [text] if text else []
    # Myanmar combining marks must not start a chunk.
    combining = set(range(0x102B, 0x103F)) | {0x1058, 0x1059, 0x1060, 0x1061,
                                               0x1062, 0x1063, 0x1064}
    chunks = []
    rest = text
    for remaining in range(count, 1, -1):
        target = len(rest) / float(remaining)
        window = max(8, int(target * 0.45))
        best, best_score = None, None
        low = max(1, int(target) - window)
        high = min(len(rest) - (remaining - 1), int(target) + window + 1)
        for pos in range(low, high + 1):
            if pos < len(rest) and ord(rest[pos]) in combining:
                continue
            score = abs(pos - target)
            before = rest[pos - 1] if pos > 0 else ""
            after = rest[pos] if pos < len(rest) else ""
            if before in "။.!?":
                score -= window * 0.9
            elif before in "၊,;:—-":
                score -= window * 0.55
            elif before == " " or after == " ":
                score -= window * 0.35
            if best_score is None or score < best_score:
                best, best_score = pos, score
        if best is None:
            best = max(1, min(len(rest) - (remaining - 1), int(round(target))))
            while best < len(rest) and ord(rest[best]) in combining:
                best += 1
        chunks.append(rest[:best].strip())
        rest = rest[best:].strip()
        if not rest:
            break
    if rest:
        chunks.append(rest)
    return [c for c in chunks if c]


def split_subtitle_cards(text, start, dur, lang):
    """Split narration into subtitle cards of at most 4 seconds each.

    Returns [{index, start, end, duration, text}, ...] with contiguous,
    equal-length timings covering [start, start+dur].
    """
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if not text:
        return []
    try:
        start = max(0.0, float(start or 0))
    except (TypeError, ValueError):
        start = 0.0
    try:
        dur = float(dur or 0)
    except (TypeError, ValueError):
        dur = 0.0
    if dur <= 0:
        dur = max(1.0, len(text) / _a_chars_per_second(lang))
    language = str(lang or "my").lower()
    if language == "my":
        max_chars = 44
    else:
        try:
            max_chars = 36 if language in NOSPACE_LANGS else 84
        except Exception:
            max_chars = 84
    by_time = int(-(-dur // 4.0))  # ceil(dur / 4)
    by_text = int(-(-len(text) // max_chars))
    count = max(1, by_time, by_text)
    chunks = _a_split_text_balanced(text, count)
    if not chunks:
        return []
    card_dur = dur / len(chunks)
    cards = []
    for index, chunk in enumerate(chunks):
        card_start = start + index * card_dur
        card_end = start + dur if index == len(chunks) - 1 else card_start + card_dur
        cards.append({
            "index": index + 1,
            "start": round(card_start, 3),
            "end": round(card_end, 3),
            "duration": round(card_end - card_start, 3),
            "text": chunk,
        })
    return cards
# ---------------------------------------------------------------------------
# Part B: rendering, thumbnail/metadata, jobs, web UI, HTTP server, CLI.
# Appended after the prefix and Part A in the single-file application.
# API keys are accepted only in job payloads / environment variables.  They
# are never written to settings, project files, metadata, or logs.
# ---------------------------------------------------------------------------

import argparse
import copy
import html as _html
import inspect
import json
import math
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

try:
    JobCancelled
except NameError:  # pragma: no cover - Part A normally defines this
    class JobCancelled(Exception):
        pass

try:
    JOBS
except NameError:  # pragma: no cover - Part A normally defines this
    JOBS = {}

try:
    DEFAULT_SETTINGS
except NameError:  # pragma: no cover
    DEFAULT_SETTINGS = {}

_PAD_SECONDS = 0.25
_CANVAS = {
    "16:9": (1920, 1080, "16x9"),
    "16x9": (1920, 1080, "16x9"),
    "landscape": (1920, 1080, "16x9"),
    "9:16": (1080, 1920, "9x16"),
    "9x16": (1080, 1920, "9x16"),
    "vertical": (1080, 1920, "9x16"),
    "portrait": (1080, 1920, "9x16"),
    "1:1": (1080, 1080, "1x1"),
    "1x1": (1080, 1080, "1x1"),
    "square": (1080, 1080, "1x1"),
}
_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
_AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
_SYNONYMS = {
    "pid": ("pid", "project_id", "project", "id"),
    "settings": ("settings", "config", "options"),
    "log": ("log", "logger", "log_fn", "callback"),
    "script": ("script", "data", "payload"),
    "analysis": ("analysis", "analysis_data", "data"),
    "text": ("text", "reply", "response", "raw", "content"),
    "movie_ref": ("movie_ref", "movie", "path", "source", "video", "file", "filename"),
    "api_keys": ("api_keys", "keys", "api_key"),
}


def _log(log, message):
    if callable(log):
        try:
            log(str(message))
            return
        except TypeError:
            try:
                log("%s", str(message))
                return
            except Exception:
                pass
        except Exception:
            pass
    print(message, flush=True)


def _prog(pid, percent, message=""):
    fn = globals().get("prog")
    if callable(fn):
        values = {"pid": pid, "project_id": pid, "percent": percent,
                  "pct": percent, "progress": percent, "message": message,
                  "msg": message, "status": message}
        try:
            _call_mapped(fn, values, (pid, percent, message))
            return
        except Exception:
            pass
    job = JOBS.get(pid) if isinstance(JOBS, dict) else None
    if isinstance(job, dict):
        job["progress"] = max(0, min(100, float(percent)))
        if message:
            job["message"] = message


def _check_cancel(pid):
    if pid is None:
        return
    fn = globals().get("check_cancel")
    if callable(fn):
        _call_mapped(fn, {"pid": pid, "project_id": pid}, (pid,))
        return
    job = JOBS.get(pid) if isinstance(JOBS, dict) else None
    if isinstance(job, dict) and (job.get("cancel") or job.get("cancelled")):
        raise JobCancelled("Job cancelled")


def _call_mapped(fn, values, positional=()):
    """Call a Part A/prefix helper despite small signature differences.

    Parameter names are matched first (including common synonyms); otherwise
    as many positional values as the function accepts are supplied.  This is
    deliberately only used for integration helpers whose exact signatures
    are owned by the prefix/Part A.
    """
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return fn(*positional)
    params = [p for p in sig.parameters.values()
              if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD,
                            p.KEYWORD_ONLY)]
    if any(p.kind == p.VAR_POSITIONAL for p in sig.parameters.values()):
        return fn(*positional)
    kwargs = {}
    used = set()
    for param in params:
        found = False
        for key, aliases in _SYNONYMS.items():
            if param.name in aliases and key in values:
                kwargs[param.name] = values[key]
                used.add(key)
                found = True
                break
        if not found and param.name in values:
            kwargs[param.name] = values[param.name]
            used.add(param.name)
    required = [p for p in params if p.default is inspect.Parameter.empty
                and p.name not in kwargs]
    if required:
        # Fall back to the documented positional order, trimmed to arity.
        return fn(*positional[:len(params)])
    return fn(**kwargs)


def _base_dir():
    for name in ("APP_DIR", "BASE_DIR", "ROOT_DIR", "DATA_DIR", "ROOT"):
        value = globals().get(name)
        if value:
            return Path(value).expanduser()
    return Path.cwd()


def _projects_root():
    for name in ("PROJECTS_DIR", "PROJECT_DIR", "PROJECTS_ROOT", "PROJ_DIR"):
        value = globals().get(name)
        if value:
            return Path(value).expanduser()
    data = globals().get("DATA_DIR")
    if data:
        return Path(data).expanduser() / "projects"
    return _base_dir() / "projects"


def _proj_dir(pid, create=False):
    if pid is None:
        raise ValueError("Missing project id")
    pid = str(pid)
    fn = globals().get("project_dir") or globals().get("proj_dir") or globals().get("get_project_dir")
    if callable(fn):
        try:
            result = _call_mapped(fn, {"pid": pid}, (pid,))
            if result:
                path = Path(result).expanduser()
                if create:
                    path.mkdir(parents=True, exist_ok=True)
                return path
        except Exception:
            pass
    candidates = [_projects_root() / pid,
                  _base_dir() / "projects" / pid,
                  _base_dir() / "data" / "projects" / pid,
                  Path.cwd() / "projects" / pid]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    path = candidates[0]
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def _read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def _write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(_jsonable(data), fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path


def _jsonable(value):
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()
                if k not in ("api_keys", "api_key", "keys")}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _load_project(pid):
    fn = globals().get("load_project") or globals().get("get_project")
    if callable(fn):
        try:
            result = _call_mapped(fn, {"pid": str(pid)}, (str(pid),))
            if isinstance(result, dict):
                return result
        except Exception:
            pass
    data = _read_json(_proj_dir(pid) / "project.json", {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("id", str(pid))
    data.setdefault("pid", str(pid))
    return data


def _save_project(pid, data):
    fn = globals().get("save_project")
    if callable(fn):
        try:
            _call_mapped(fn, {"pid": str(pid), "script": data, "data": data},
                         (str(pid), data))
            return
        except Exception:
            pass
    _write_json(_proj_dir(pid, create=True) / "project.json", data)


def _project_name(pid, project=None, script=None):
    project = project or {}
    script = script or {}
    for value in (project.get("name"), project.get("title"),
                  script.get("title"), project.get("movie_name")):
        if value:
            return str(value)
    source = _source_video(pid, project, required=False)
    if source:
        return Path(source).stem
    return str(pid)


def _safe_name(name, fallback="project"):
    name = re.sub(r"[\\/:*?\"<>|]+", " ", str(name or "")).strip()
    name = re.sub(r"\s+", " ", name).strip(" .")
    return (name[:90].strip() or fallback)


def _source_video(pid, project=None, required=True):
    project = project if project is not None else _load_project(pid)
    pdir = _proj_dir(pid)
    values = []
    for key in ("source", "source_path", "movie", "movie_ref", "video",
                "video_path", "path", "original", "input", "file"):
        if project.get(key):
            values.append(project[key])
    for value in values:
        path = Path(str(value)).expanduser()
        for candidate in (path, pdir / path, pdir / path.name):
            if candidate.is_file():
                return candidate
    preferred = []
    others = []
    if pdir.is_dir():
        for path in pdir.iterdir():
            if path.is_file() and path.suffix.lower() in _VIDEO_EXTS:
                if path.stem.lower() in ("source", "original", "input", "movie"):
                    preferred.append(path)
                else:
                    others.append(path)
    found = sorted(preferred or others)
    if found:
        return found[0]
    if required:
        raise FileNotFoundError("Source video not found for project %s" % pid)
    return None


def _out_dir(pid, create=True):
    project = _load_project(pid)
    for key in ("output_dir", "out_dir", "outputs_dir"):
        if project.get(key):
            path = Path(str(project[key])).expanduser()
            if not path.is_absolute():
                path = _proj_dir(pid) / path
            break
    else:
        path = _proj_dir(pid) / "out"
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def _library_dir():
    value = globals().get("LIB") or globals().get("LIBRARY_DIR") or globals().get("LIB_DIR")
    if isinstance(value, dict):
        for item in value.values():
            if item:
                path = Path(str(item)).expanduser()
                return path if path.is_dir() else path.parent
    if value:
        return Path(str(value)).expanduser()
    return _base_dir() / "library"


def _resolve_library_file(value, kind, pid=None):
    if not value or value is True:
        if value is True:
            folder = _library_dir() / kind
            if folder.is_dir():
                files = sorted(p for p in folder.iterdir() if p.is_file())
                return files[0] if files else None
        return None
    raw = Path(str(value)).expanduser()
    candidates = [raw]
    if pid:
        candidates += [_proj_dir(pid) / raw, _proj_dir(pid) / raw.name]
    candidates += [_library_dir() / kind / raw.name,
                   _library_dir() / raw,
                   _library_dir() / raw.name,
                   _base_dir() / raw]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _ffmpeg():
    value = globals().get("FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"
    return str(value)


def _ffprobe():
    value = globals().get("FFPROBE") or shutil.which("ffprobe") or "ffprobe"
    return str(value)


def _probe_duration(path):
    if not path or not Path(path).is_file():
        return 0.0
    try:
        out = subprocess.run(
            [_ffprobe(), "-v", "error", "-show_entries", "format=duration",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=60)
        data = json.loads(out.stdout or "{}")
        return float((data.get("format") or {}).get("duration") or 0)
    except Exception:
        return 0.0


def _run_ffmpeg(cmd, log=None, cancel_pid=None, total_duration=0,
                progress_base=None, progress_span=0, cwd=None):
    """Run ffmpeg, surfacing progress and honouring cancellation."""
    cmd = [str(c) for c in cmd]
    if "-progress" not in cmd:
        # Insert before the output path (last argument).
        cmd = cmd[:-1] + ["-nostats", "-progress", "pipe:2"] + cmd[-1:]
    _log(log, "ffmpeg: " + " ".join(cmd[1:4]) + " ...")
    proc = subprocess.Popen(cmd, cwd=str(cwd) if cwd else None,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace")
    tail = []
    try:
        for line in proc.stderr:
            line = line.strip()
            if line:
                tail.append(line)
                tail = tail[-40:]
            if cancel_pid is not None:
                try:
                    _check_cancel(cancel_pid)
                except BaseException:
                    proc.kill()
                    raise
            if progress_base is not None and total_duration:
                match = re.search(r"out_time_ms=(\d+)", line)
                if match:
                    done = int(match.group(1)) / 1000000.0
                    frac = max(0.0, min(1.0, done / float(total_duration)))
                    _prog(cancel_pid, progress_base + progress_span * frac,
                          "Rendering %.0f%%" % (frac * 100))
        code = proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
    if code != 0:
        raise RuntimeError("ffmpeg failed (%s): %s" %
                           (code, " | ".join(tail[-8:])))
    return True


def _settings_for(pid, settings=None):
    merged = dict(DEFAULT_SETTINGS or {})
    fn = globals().get("get_settings")
    if callable(fn):
        try:
            loaded = _call_mapped(fn, {"pid": str(pid)}, (str(pid),))
            if isinstance(loaded, dict):
                merged.update(loaded)
        except Exception:
            pass
    saved = _read_json(_proj_dir(pid) / "settings.json", None)
    if isinstance(saved, dict):
        merged.update(saved)
    project = _load_project(pid)
    if isinstance(project.get("settings"), dict):
        merged.update(project["settings"])
    if isinstance(settings, dict):
        merged.update({k: v for k, v in settings.items()
                       if k not in ("api_keys", "api_key")})
    return merged


def _save_settings(pid, settings):
    clean = {k: v for k, v in dict(settings or {}).items()
             if k not in ("api_keys", "api_key", "keys")}
    fn = globals().get("save_settings")
    if callable(fn):
        try:
            _call_mapped(fn, {"pid": str(pid), "settings": clean},
                         (str(pid), clean))
        except Exception:
            pass
    _write_json(_proj_dir(pid, create=True) / "settings.json", clean)
    return clean


def _load_script(pid):
    fn = globals().get("load_script")
    if callable(fn):
        try:
            result = _call_mapped(fn, {"pid": str(pid)}, (str(pid),))
            if isinstance(result, dict) and result.get("segments") is not None:
                return result
        except Exception:
            pass
    for name in ("script.json", "recap_script.json"):
        data = _read_json(_proj_dir(pid) / name, None)
        if isinstance(data, dict):
            return data
    return None


def _save_script(pid, script):
    fn = globals().get("save_script")
    if callable(fn):
        try:
            _call_mapped(fn, {"pid": str(pid), "script": script},
                         (str(pid), script))
            # Keep a plain copy too if Part A stores elsewhere; harmless and
            # makes the web editor / metadata resilient.
            if not (_proj_dir(pid) / "script.json").is_file():
                _write_json(_proj_dir(pid, create=True) / "script.json", script)
            return script
        except Exception:
            pass
    _write_json(_proj_dir(pid, create=True) / "script.json", script)
    return script


def _load_analysis(pid):
    for name in ("analysis.json", "analyze.json"):
        data = _read_json(_proj_dir(pid) / name, None)
        if isinstance(data, dict):
            return data
    project = _load_project(pid)
    if isinstance(project.get("analysis"), dict):
        return project["analysis"]
    return None


def _segment_duration(segment):
    for key in ("audio_duration", "duration", "tts_duration"):
        try:
            value = float(segment.get(key) or 0)
            if value > 0:
                return value
        except Exception:
            pass
    text = str(segment.get("text") or "")
    # Rough Burmese narration pace; only a fallback before TTS exists.
    return max(1.2, len(text) / 13.0)


def _narration_total(script):
    return sum(_segment_duration(s) + _PAD_SECONDS
               for s in (script.get("segments") or []))


def find_font(lang_or_kind=None):
    """Return a usable Myanmar/Noto/DejaVu font path, or None.

    ``lang_or_kind`` may be a language ('my', 'burmese', 'en') or a kind
    ('bold', 'regular').  Bold Myanmar faces are preferred for thumbnails.
    """
    wanted = str(lang_or_kind or "").lower()
    bold = "bold" in wanted
    myanmar = wanted in ("my", "mm", "burmese", "myanmar", "") or "myanmar" in wanted
    names = []
    if myanmar:
        names += (["NotoSansMyanmar-Bold", "NotoSansMyanmarUI-Bold",
                   "Padauk-Bold", "MyanmarText-Bold", "Pyidaungsu-Bold"]
                  if bold else
                  ["NotoSansMyanmar-Regular", "NotoSansMyanmar",
                   "NotoSansMyanmarUI-Regular", "Padauk", "MyanmarText",
                   "Pyidaungsu", "mmrtext", "zawgyi"])
    names += (["DejaVuSans-Bold", "NotoSans-Bold", "Arial Bold", "Arial-Bold"]
              if bold else
              ["DejaVuSans", "NotoSans-Regular", "NotoSans", "Arial"])
    roots = [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"),
             Path.home() / ".fonts", Path.home() / ".local/share/fonts",
             Path("/Library/Fonts"), Path("/System/Library/Fonts"),
             Path.home() / "Library/Fonts",
             Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"]
    # Direct common locations first (fast, no directory walk).
    for root in roots:
        for name in names:
            for ext in (".ttf", ".otf", ".ttc"):
                for candidate in (root / (name + ext),
                                  root / "truetype" / (name + ext),
                                  root / "opentype" / (name + ext)):
                    if candidate.is_file():
                        return str(candidate)
    # fontconfig, when present, knows the real installed Myanmar face.
    fc = shutil.which("fc-list")
    if fc:
        try:
            out = subprocess.run([fc, ":lang=my", "file", "family", "style"],
                                 capture_output=True, text=True, timeout=20)
            lines = [ln for ln in out.stdout.splitlines() if ln.strip()]
            if bold:
                lines.sort(key=lambda ln: 0 if "bold" in ln.lower() else 1)
            for line in lines:
                path = line.split(":")[0].strip()
                if path and Path(path).is_file():
                    return path
        except Exception:
            pass
    # Last resort: bounded walk of the usual font roots.
    needles = [n.lower().replace("-", "").replace(" ", "") for n in names]
    for root in roots:
        if not root.is_dir():
            continue
        try:
            for path in root.rglob("*"):
                if path.suffix.lower() not in (".ttf", ".otf", ".ttc"):
                    continue
                compact = path.stem.lower().replace("-", "").replace(" ", "")
                if any(n in compact for n in needles):
                    if bold and "bold" not in compact:
                        continue
                    return str(path)
        except Exception:
            continue
    return None


def _srt_time(seconds):
    seconds = max(0.0, float(seconds))
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def _subtitle_cards(text, start, duration, lang):
    """Normalise split_subtitle_cards output to [(start, end, text)]."""
    fn = globals().get("split_subtitle_cards")
    cards = None
    if callable(fn):
        try:
            cards = fn(text, start, duration, lang)
        except Exception:
            cards = None
    result = []
    if isinstance(cards, (list, tuple)) and cards:
        for card in cards:
            if isinstance(card, dict):
                c_start = float(card.get("start", start))
                c_end = float(card.get("end", c_start + duration))
                c_text = str(card.get("text") or "")
            elif isinstance(card, (list, tuple)) and len(card) >= 3:
                c_start, c_end, c_text = float(card[0]), float(card[1]), str(card[2])
            elif isinstance(card, str):
                c_start, c_end, c_text = start, start + duration, card
            else:
                continue
            if c_text.strip():
                result.append((c_start, max(c_end, c_start + 0.4), c_text.strip()))
        if result:
            # If cards came back relative to the segment, shift them.
            if result[0][0] < start - 0.01:
                result = [(s + start, e + start, t) for s, e, t in result]
            return result
    # Fallback splitter: short cards, timed by character share.
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean:
        return []
    pieces = [p.strip() for p in re.split(r"(?<=[။.!?])\s+", clean) if p.strip()]
    chunks = []
    for piece in pieces or [clean]:
        while len(piece) > 42:
            cut = piece.rfind(" ", 0, 42)
            if cut < 14:
                cut = 42
            chunks.append(piece[:cut].strip())
            piece = piece[cut:].strip()
        if piece:
            chunks.append(piece)
    total_chars = sum(len(c) for c in chunks) or 1
    cursor = start
    for chunk in chunks:
        span = duration * len(chunk) / total_chars
        result.append((cursor, cursor + span, chunk))
        cursor += span
    return result


def write_srt(script, out_path, lang=None):
    """Write subtitles timed by cumulative narration duration + 0.25s pad."""
    lang = lang or script.get("language") or "my"
    lines = []
    index = 1
    cursor = 0.0
    for segment in script.get("segments") or []:
        duration = _segment_duration(segment)
        for c_start, c_end, c_text in _subtitle_cards(
                segment.get("text") or "", cursor, duration, lang):
            lines.append(str(index))
            lines.append("%s --> %s" % (_srt_time(c_start), _srt_time(c_end)))
            lines.append(c_text)
            lines.append("")
            index += 1
        cursor += duration + _PAD_SECONDS
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return str(out_path)


def allocate_clips(script, analysis, total=None):
    """Allocate source footage to narration, monotonically and proportionally.

    Returns ``(segments, validator)``.  Each segment gains clip_start,
    clip_end, playback_rate and visual ``beats`` (each <= ~2.8s of screen
    time, so no frozen-feeling holds).  Footage screen time covers the
    narration plus pad; playback rate is clamped to 0.75-1.35.  When the
    source runs out, adjacent/earlier footage is looped with ``zoom`` set so
    the renderer adds a slow push-in instead of a still frame.
    """
    analysis = analysis or {}
    segments = copy.deepcopy(script.get("segments") or [])
    source_total = float(total or analysis.get("total") or
                         analysis.get("duration") or 0)
    needs = [_segment_duration(s) + _PAD_SECONDS for s in segments]
    narration_total = sum(needs) or 1.0
    if source_total <= 0:
        source_total = narration_total
    cursor = 0.0
    remaining_narration = narration_total
    max_hold = 0.0
    worst_coverage = 0.0
    for i, segment in enumerate(segments):
        need = needs[i]
        # Respect a scripted source hint when it moves us forward, without
        # ever going backwards (monotonic story order).
        hint = segment.get("start")
        try:
            hint = float(hint) if hint is not None else None
        except Exception:
            hint = None
        if hint is not None and 0 <= hint < source_total:
            # Blend: jump to the hint only if it is ahead but not so far
            # that the rest of the film cannot cover the rest of narration.
            latest = max(cursor, source_total - remaining_narration * 0.75)
            if hint > cursor:
                cursor = min(hint, max(cursor, latest))
        remaining_source = max(0.0, source_total - cursor)
        if remaining_narration > 0 and remaining_source > 0:
            ideal_rate = remaining_source / remaining_narration
        else:
            ideal_rate = 1.0
        rate = max(0.75, min(1.35, ideal_rate))
        source_len = need * rate
        clip_start = cursor
        clip_end = clip_start + source_len
        looped = False
        if clip_end > source_total:
            # Not enough footage left: take what remains, then loop beats
            # from just before the end (adjacent footage) with zoom.
            looped = True
            clip_start = max(0.0, min(clip_start, source_total - min(source_len, source_total)))
            clip_end = min(source_total, clip_start + source_len)
            if clip_end - clip_start < 0.5:  # degenerate tiny source
                clip_start, clip_end = 0.0, source_total
            effective = max(0.1, clip_end - clip_start)
            rate = max(0.75, min(1.35, effective / need)) if need else 1.0
        # Split into short visual beats.
        beat_count = max(1, int(math.ceil(need / 2.8)))
        beats = []
        available = max(0.1, clip_end - clip_start)
        for b in range(beat_count):
            b_need = need / beat_count
            b_source = b_need * rate
            if looped or b_source > available:
                # Cycle through the available window; zoom hides repetition.
                offset = (b * b_source) % available
                b_start = clip_start + offset
                b_end = min(clip_end, b_start + b_source)
                if b_end - b_start < b_source * 0.6:
                    b_start = max(clip_start, clip_end - b_source)
                    b_end = clip_end
                zoom = True
            else:
                b_start = clip_start + b * b_source
                b_end = min(clip_end, b_start + b_source)
                zoom = False
            beats.append({
                "start": round(sum(needs[:i]) + b * b_need, 3),
                "duration": round(b_need, 3),
                "clip_start": round(max(0.0, b_start), 3),
                "clip_end": round(max(b_start + 0.05, b_end), 3),
                "playback_rate": round(rate, 4),
                "zoom": bool(zoom),
                "loop": bool(looped),
            })
            max_hold = max(max_hold, b_need)
        covered = sum(b["duration"] for b in beats)
        worst_coverage = max(worst_coverage, abs(covered - need))
        segment["clip_start"] = round(clip_start, 3)
        segment["clip_end"] = round(clip_end, 3)
        segment["playback_rate"] = round(rate, 4)
        segment["visual_duration"] = round(need, 3)
        segment["beats"] = beats
        segment["loop"] = bool(looped)
        cursor = min(source_total, clip_end)
        remaining_narration -= need
    validator = {
        "max_hold": round(max_hold, 3),
        "coverage_error": round(worst_coverage, 3),
        "narration_total": round(narration_total, 3),
        "source_total": round(source_total, 3),
        "ok": bool(worst_coverage <= 0.6 and max_hold <= 3.2),
    }
    return segments, validator


def _ass_time(seconds):
    seconds = max(0.0, float(seconds))
    cs = int(round(seconds * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return "%d:%02d:%02d.%02d" % (h, m, s, cs)


def _wrap_text(text, width):
    words = str(text or "").split()
    if not words:
        return ""
    lines, current = [], ""
    for word in words:
        while len(word) > width:  # long unspaced Burmese runs
            if current:
                lines.append(current)
                current = ""
            lines.append(word[:width])
            word = word[width:]
        trial = (current + " " + word).strip()
        if len(trial) <= width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return "\n".join(lines[:3])


def _write_ass(script, out_path, width, height, settings):
    """Generate an ASS subtitle file.

    Burmese shaping is left to libass/HarfBuzz (the text is stored in
    logical order and never manually reordered); the fontsdir option in
    render_ratio points libass at the Myanmar face found by find_font().
    """
    style_name = str(settings.get("subtitle_style") or "classic").lower()
    lang = script.get("language") or settings.get("language") or "my"
    font_path = find_font(lang)
    font_name = "Noto Sans Myanmar" if str(lang).lower().startswith(("my", "mm")) \
        else "DejaVu Sans"
    if font_path:
        stem = Path(font_path).stem
        if "myanmar" in stem.lower():
            font_name = "Noto Sans Myanmar"
        elif "padauk" in stem.lower():
            font_name = "Padauk"
        elif "dejavu" in stem.lower():
            font_name = "DejaVu Sans"
    scale = height / 1080.0
    if style_name == "box":
        font_size, border_style, outline, shadow = int(46 * scale), 3, int(10 * scale), 0
        back = "&H90000000"
    elif style_name == "minimal":
        font_size, border_style, outline, shadow = int(40 * scale), 1, int(2 * scale), 1
        back = "&H00000000"
    else:  # classic
        font_size, border_style, outline, shadow = int(50 * scale), 1, int(3 * scale), 2
        back = "&H64000000"
    margin_v = int(height * 0.055)
    wrap_width = 26 if width < height else (34 if width == height else 44)
    header = [
        "[Script Info]",
        "Title: Burmese Movie Recap subtitles",
        "ScriptType: v4.00+",
        "PlayResX: %d" % width,
        "PlayResY: %d" % height,
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        ("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
         "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
         "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
         "Alignment, MarginL, MarginR, MarginV, Encoding"),
        ("Style: Recap,%s,%d,&H00FFFFFF,&H0000FFFF,&H00000000,%s,-1,0,0,0,"
         "100,100,0,0,%d,%d,%d,2,%d,%d,%d,1" %
         (font_name, font_size, back, border_style, outline, shadow,
          int(width * 0.05), int(width * 0.05), margin_v)),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    events = []
    cursor = 0.0
    for segment in script.get("segments") or []:
        duration = _segment_duration(segment)
        for c_start, c_end, c_text in _subtitle_cards(
                segment.get("text") or "", cursor, duration, lang):
            text = _wrap_text(c_text, wrap_width)
            text = text.replace("\\", "\\\\").replace("{", "(").replace("}", ")")
            text = text.replace("\n", "\\N")
            events.append("Dialogue: 0,%s,%s,Recap,,0,0,0,,%s" %
                          (_ass_time(c_start), _ass_time(c_end), text))
        cursor += duration + _PAD_SECONDS
    Path(out_path).write_text("\n".join(header + events) + "\n", encoding="utf-8")
    return font_path


def _filter_escape(value):
    return (str(value).replace("\\", "/").replace(":", "\\:")
            .replace("'", "\\'").replace("%", "\\%")
            .replace("[", "\\[").replace("]", "\\]")
            .replace(",", "\\,").replace(";", "\\;"))


def _concat_list(paths, list_path):
    lines = []
    for path in paths:
        escaped = str(Path(path).resolve()).replace("'", "'\\''")
        lines.append("file '%s'" % escaped)
    Path(list_path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return list_path


def _segment_audio_path(pid, segment):
    value = segment.get("audio_path") or segment.get("audio")
    if value:
        raw = Path(str(value)).expanduser()
        for candidate in (raw, _proj_dir(pid) / raw,
                          _proj_dir(pid) / "audio" / raw.name,
                          _proj_dir(pid) / "tts" / raw.name,
                          _proj_dir(pid) / raw.name):
            if candidate.is_file():
                return candidate
    seg_id = segment.get("id")
    audio_dir = _proj_dir(pid) / "audio"
    if audio_dir.is_dir() and seg_id is not None:
        for path in sorted(audio_dir.iterdir()):
            if path.is_file() and path.suffix.lower() in _AUDIO_EXTS \
                    and str(seg_id) in path.stem:
                return path
    return None


def _build_narration(pid, script, work_dir, log, cancel_pid):
    """Concatenate segment narration with a 0.25s pad after each segment."""
    silence = work_dir / "pad.wav"
    _run_ffmpeg([_ffmpeg(), "-y", "-f", "lavfi",
                 "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                 "-t", str(_PAD_SECONDS), "-c:a", "pcm_s16le", str(silence)],
                log=log, cancel_pid=cancel_pid)
    pieces = []
    for i, segment in enumerate(script.get("segments") or []):
        audio = _segment_audio_path(pid, segment)
        piece = work_dir / ("narr_%04d.wav" % i)
        if audio:
            _run_ffmpeg([_ffmpeg(), "-y", "-i", str(audio),
                         "-af", "aresample=48000", "-ac", "2",
                         "-c:a", "pcm_s16le", str(piece)],
                        log=log, cancel_pid=cancel_pid)
        else:
            _log(log, "Segment %s has no audio; using silence." %
                 segment.get("id", i + 1))
            _run_ffmpeg([_ffmpeg(), "-y", "-f", "lavfi",
                         "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                         "-t", str(_segment_duration(segment)),
                         "-c:a", "pcm_s16le", str(piece)],
                        log=log, cancel_pid=cancel_pid)
        pieces += [piece, silence]
    if not pieces:
        raise RuntimeError("Script has no segments to render")
    narration = work_dir / "narration.wav"
    _run_ffmpeg([_ffmpeg(), "-y", "-f", "concat", "-safe", "0",
                 "-i", str(_concat_list(pieces, work_dir / "narr_list.txt")),
                 "-c:a", "pcm_s16le", str(narration)],
                log=log, cancel_pid=cancel_pid)
    return narration


def render_ratio(pid, script, settings, ratio, log=None, cancel_pid=None):
    """Render one aspect ratio; returns the output mp4 path (str)."""
    cancel_pid = cancel_pid if cancel_pid is not None else pid
    settings = _settings_for(pid, settings)
    key = str(ratio or "9:16").strip().lower()
    width, height, label = _CANVAS.get(key, _CANVAS["9:16"])
    out_dir = _out_dir(pid)
    work_dir = _proj_dir(pid) / "work" / label
    work_dir.mkdir(parents=True, exist_ok=True)
    source = _source_video(pid)
    segments = script.get("segments") or []
    if not segments:
        raise RuntimeError("Script has no segments to render")
    if not all(s.get("beats") for s in segments):
        analysis = _load_analysis(pid) or {}
        total = analysis.get("total") or _probe_duration(source)
        segments, validator = allocate_clips(script, analysis, total)
        script = dict(script, segments=segments, validator=validator)
    narration_total = _narration_total(script)
    _log(log, "Rendering %s (%dx%d), narration %.2fs" %
         (label, width, height, narration_total))
    _prog(pid, 5, "Preparing narration")
    narration = _build_narration(pid, script, work_dir, log, cancel_pid)

    # --- Visual beats -----------------------------------------------------
    beat_files = []
    original_pieces = []
    mode = str(settings.get("original_audio") or "mute").lower()
    beats = [b for s in segments for b in (s.get("beats") or [])]
    if not beats:
        raise RuntimeError("No visual beats allocated")
    for i, beat in enumerate(beats):
        _check_cancel(cancel_pid)
        clip_start = float(beat.get("clip_start") or 0)
        clip_end = float(beat.get("clip_end") or clip_start + 1)
        rate = max(0.75, min(1.35, float(beat.get("playback_rate") or 1.0)))
        need = float(beat.get("duration") or (clip_end - clip_start) / rate)
        source_len = max(0.1, (clip_end - clip_start))
        vf = ("fps=30,scale=%d:%d:force_original_aspect_ratio=increase,"
              "crop=%d:%d,setpts=(PTS-STARTPTS)/%.4f,"
              "tpad=stop_mode=clone:stop_duration=2,"
              "trim=duration=%.3f,setpts=PTS-STARTPTS" %
              (width, height, width, height, rate, need))
        if beat.get("zoom") or beat.get("loop"):
            vf += (",zoompan=z='min(1+0.0009*on,1.12)'"
                   ":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                   ":d=1:s=%dx%d:fps=30" % (width, height))
        vf += ",format=yuv420p"
        beat_path = work_dir / ("beat_%04d.mp4" % i)
        _run_ffmpeg([_ffmpeg(), "-y", "-ss", "%.3f" % clip_start,
                     "-t", "%.3f" % source_len, "-i", str(source),
                     "-an", "-vf", vf, "-t", "%.3f" % need, "-r", "30",
                     "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                     "-video_track_timescale", "30000", str(beat_path)],
                    log=log, cancel_pid=cancel_pid)
        beat_files.append(beat_path)
        if mode in ("duck", "keep"):
            piece = work_dir / ("orig_%04d.wav" % i)
            af = ("atrim=duration=%.3f,asetpts=PTS-STARTPTS,atempo=%.4f,"
                  "apad,atrim=duration=%.3f,aresample=48000" % (source_len, rate, need))
            try:
                _run_ffmpeg([_ffmpeg(), "-y", "-ss", "%.3f" % clip_start,
                             "-t", "%.3f" % source_len, "-i", str(source),
                             "-vn", "-af", af, "-ac", "2", "-c:a", "pcm_s16le", str(piece)],
                            log=log, cancel_pid=cancel_pid)
            except RuntimeError:
                # Source may have no audio stream at all: use silence.
                _run_ffmpeg([_ffmpeg(), "-y", "-f", "lavfi",
                             "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                             "-t", "%.3f" % need, "-c:a", "pcm_s16le", str(piece)],
                            log=log, cancel_pid=cancel_pid)
            original_pieces.append(piece)
        _prog(pid, 10 + 45 * (i + 1) / len(beats),
              "Visual beats %d/%d" % (i + 1, len(beats)))

    visual_list = _concat_list(beat_files, work_dir / "visual_list.txt")
    ass_path = work_dir / "subs.ass"
    font_path = _write_ass(script, ass_path, width, height, settings)

    # --- Final assembly ---------------------------------------------------
    inputs = [_ffmpeg(), "-y", "-f", "concat", "-safe", "0", "-i", str(visual_list),
              "-i", str(narration)]
    next_index = 2
    original_index = music_index = logo_index = None
    if original_pieces:
        original_track = work_dir / "original.wav"
        _run_ffmpeg([_ffmpeg(), "-y", "-f", "concat", "-safe", "0",
                     "-i", str(_concat_list(original_pieces,
                                             work_dir / "orig_list.txt")),
                     "-c:a", "pcm_s16le", str(original_track)],
                    log=log, cancel_pid=cancel_pid)
        inputs += ["-i", str(original_track)]
        original_index = next_index
        next_index += 1
    music_path = _resolve_library_file(settings.get("music"), "music", pid)
    if music_path:
        inputs += ["-stream_loop", "-1", "-i", str(music_path)]
        music_index = next_index
        next_index += 1
    logo_path = _resolve_library_file(settings.get("logo"), "logo", pid)
    if logo_path:
        inputs += ["-i", str(logo_path)]
        logo_index = next_index
        next_index += 1

    sub_filter = "subtitles=subs.ass"
    if font_path:
        sub_filter += ":fontsdir='%s'" % _filter_escape(Path(font_path).parent)
    video_chain = "[0:v]%s" % sub_filter
    watermark = settings.get("watermark")
    if watermark is True:
        watermark = "မင်္ဂလာပါ Studio"
    if isinstance(watermark, str) and watermark.strip() \
            and watermark.strip().lower() not in ("false", "none", "off"):
        font = find_font(settings.get("language") or "my")
        if font:
            video_chain += (",drawtext=fontfile='%s':text='%s':fontsize=%d:"
                            "fontcolor=white@0.75:box=1:boxcolor=black@0.35:"
                            "boxborderw=8:x=w-tw-24:y=h-th-24" %
                            (_filter_escape(font),
                             _filter_escape(watermark.strip()),
                             max(24, int(height * 0.028))))
        else:
            _log(log, "Watermark skipped: no suitable font found.")
    if logo_index is not None:
        video_chain += "[vsub];[%d:v]scale=%d:-1[logo];" \
                       "[vsub][logo]overlay=W-w-24:24" % \
                       (logo_index, max(120, int(width * 0.12)))
    video_chain += "[vout]"

    audio_labels = ["[1:a]volume=1.0[narr]"]
    mix_labels = ["[narr]"]
    if original_index is not None:
        if mode == "duck":
            volume = float(settings.get("duck_volume") or 0.06)
        else:
            volume = float(settings.get("duck_volume") or 0.35)
        audio_labels.append("[%d:a]volume=%.3f[orig]" % (original_index, volume))
        mix_labels.append("[orig]")
    if music_index is not None:
        volume = float(settings.get("music_volume")
                       if settings.get("music_volume") is not None else 0.08)
        audio_labels.append("[%d:a]volume=%.3f[music]" % (music_index, volume))
        mix_labels.append("[music]")
    if len(mix_labels) > 1:
        audio_chain = ";".join(audio_labels) + ";" + "".join(mix_labels) + \
            "amix=inputs=%d:duration=first:dropout_transition=0," \
            "loudnorm=I=-14:TP=-1.5:LRA=11[aout]" % len(mix_labels)
    else:
        audio_chain = audio_labels[0].replace("[narr]", ",loudnorm=I=-14:TP=-1.5:LRA=11[aout]")
    filtergraph = video_chain + ";" + audio_chain

    output = out_dir / ("recap_%s.mp4" % label)
    cmd = inputs + ["-filter_complex", filtergraph,
                    "-map", "[vout]", "-map", "[aout]",
                    "-t", "%.3f" % narration_total,
                    "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                    "-pix_fmt", "yuv420p", "-r", "30",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                    "-movflags", "+faststart", str(output)]
    _prog(pid, 60, "Final render %s" % label)
    _run_ffmpeg(cmd, log=log, cancel_pid=cancel_pid,
                total_duration=narration_total,
                progress_base=60, progress_span=38, cwd=work_dir)
    duration = _probe_duration(output)
    diff = abs(duration - narration_total)
    _log(log, "Rendered %s: %.2fs (narration %.2fs, diff %.2fs)" %
         (output.name, duration, narration_total, diff))
    if duration <= 0 or diff > 0.35:
        raise RuntimeError(
            "Duration mismatch for %s: output %.2fs vs narration %.2fs "
            "(diff %.2fs > 0.35s)" % (label, duration, narration_total, diff))
    _prog(pid, 98, "Rendered %s" % label)
    return str(output)


def make_thumbnail(pid, script, settings, log=None):
    """1280x720 thumbnail: a strong source frame plus the script title."""
    settings = _settings_for(pid, settings)
    out_dir = _out_dir(pid)
    source = _source_video(pid)
    analysis = _load_analysis(pid) or {}
    at = None
    spans = analysis.get("spans") or []
    scored = [s for s in spans if isinstance(s, dict)]
    if scored:
        best = max(scored, key=lambda s: float(
            s.get("score") or s.get("energy") or s.get("motion") or 0))
        at = float(best.get("start") or 0) + 0.5
    if at is None:
        segments = script.get("segments") or []
        if segments:
            at = float(segments[0].get("clip_start") or
                       segments[0].get("start") or 1.0)
        else:
            at = 1.0
    raw = out_dir / "thumbnail_raw.jpg"
    _run_ffmpeg([_ffmpeg(), "-y", "-ss", "%.3f" % max(0.0, at),
                 "-i", str(source), "-frames:v", "1",
                 "-vf", "scale=1280:720:force_original_aspect_ratio=increase,"
                        "crop=1280:720", "-q:v", "3", str(raw)],
                log=log, cancel_pid=pid)
    output = out_dir / "thumbnail.jpg"
    title = str(script.get("title") or _project_name(pid, script=script))
    try:
        from PIL import Image, ImageDraw, ImageFont
        image = Image.open(raw).convert("RGB").resize((1280, 720))
        overlay = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        for y in range(430, 720):  # bottom gradient for legibility
            alpha = int(210 * (y - 430) / 290)
            draw.line([(0, y), (1280, y)], fill=(0, 0, 0, alpha))
        image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
        draw = ImageDraw.Draw(image)
        font_path = find_font("bold") or find_font(settings.get("language") or "my")
        size = 64
        while size > 30:
            font = ImageFont.truetype(font_path, size) if font_path \
                else ImageFont.load_default()
            lines = _wrap_text(title, max(12, int(1150 / (size * 0.62)))).split("\n")
            widths = [draw.textlength(ln, font=font) for ln in lines]
            if max(widths or [0]) <= 1160 and len(lines) <= 3:
                break
            size -= 6
        y = 720 - 36 - len(lines) * int(size * 1.25)
        for line in lines:
            draw.text((60, y), line, font=font, fill=(255, 255, 255),
                      stroke_width=3, stroke_fill=(0, 0, 0))
            y += int(size * 1.25)
        image.save(output, "JPEG", quality=90)
    except Exception as exc:
        _log(log, "PIL thumbnail text failed (%s); using plain frame." % exc)
        shutil.copyfile(raw, output)
    _log(log, "Thumbnail: %s" % output)
    return str(output)


def _outputs_map(outputs):
    if isinstance(outputs, dict):
        videos = outputs.get("videos") or {}
        if isinstance(videos, dict):
            return {str(k): str(v) for k, v in videos.items()}
        result = {}
        for key, value in outputs.items():
            if isinstance(value, (str, Path)) and str(value).lower().endswith(".mp4"):
                result[str(key)] = str(value)
        return result
    if isinstance(outputs, (list, tuple)):
        return {Path(str(p)).stem: str(p) for p in outputs}
    return {}


def write_metadata(pid, script, settings, outputs):
    """Write metadata.json/.txt, rights.json and sync_report.json."""
    settings = _settings_for(pid, settings)
    out_dir = _out_dir(pid)
    videos = _outputs_map(outputs)
    hashtags = script.get("hashtags") or []
    if isinstance(hashtags, str):
        hashtags = [h for h in re.split(r"[\s,]+", hashtags) if h]
    metadata = {
        "project_id": str(pid),
        "title": script.get("title") or "",
        "description": script.get("description") or "",
        "hashtags": hashtags,
        "language": script.get("language") or settings.get("language"),
        "voice": script.get("voice") or settings.get("voice"),
        "videos": videos,
        "thumbnail": (outputs or {}).get("thumbnail") if isinstance(outputs, dict) else None,
        "subtitles": (outputs or {}).get("srt") if isinstance(outputs, dict) else None,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    rights = {
        "project_id": str(pid),
        "rights_owner": settings.get("rights_owner") or "",
        "rights_license": settings.get("rights_license") or "",
        "rights_notes": settings.get("rights_notes") or "",
        "source": str(_source_video(pid, required=False) or ""),
        "recorded_at": metadata["created_at"],
        "note": "Rights information as supplied by the user; not a legal determination.",
    }
    segments = script.get("segments") or []
    validator = script.get("validator") or {}
    max_hold = validator.get("max_hold")
    if max_hold is None:
        holds = [float(b.get("duration") or 0)
                 for s in segments for b in (s.get("beats") or [])]
        max_hold = max(holds) if holds else None
    sync = {
        "project_id": str(pid),
        "narration_total": round(_narration_total(script), 3),
        "pad_seconds": _PAD_SECONDS,
        "max_hold": max_hold,
        "validator": validator,
        "outputs": {label: {"path": path,
                             "duration": round(_probe_duration(path), 3),
                             "duration_diff": round(
                                 abs(_probe_duration(path) -
                                     _narration_total(script)), 3)}
                    for label, path in videos.items()},
        "segments": [{
            "id": s.get("id"), "start": s.get("start"),
            "text": s.get("text"), "emotion": s.get("emotion"),
            "voice": s.get("voice"),
            "audio_duration": s.get("audio_duration"),
            "clip_start": s.get("clip_start"), "clip_end": s.get("clip_end"),
            "playback_rate": s.get("playback_rate"),
            "beats": s.get("beats") or [],
        } for s in segments],
    }
    paths = {
        "metadata_json": str(_write_json(out_dir / "metadata.json", metadata)),
        "rights": str(_write_json(out_dir / "rights.json", rights)),
        "sync_report": str(_write_json(out_dir / "sync_report.json", sync)),
    }
    txt = "\n".join([
        str(metadata["title"]), "",
        str(metadata["description"]), "",
        " ".join(h if str(h).startswith("#") else "#" + str(h) for h in hashtags),
        "", "Videos:",
        *["%s: %s" % (k, v) for k, v in videos.items()],
    ]) + "\n"
    (out_dir / "metadata.txt").write_text(txt, encoding="utf-8")
    paths["metadata_txt"] = str(out_dir / "metadata.txt")
    return paths


def split_tiktok_parts(video, part_seconds, out_dir, log=None):
    """Split a finished video into TikTok parts; returns a list of paths."""
    try:
        part_seconds = float(part_seconds or 0)
    except Exception:
        part_seconds = 0
    if part_seconds <= 0 or not video or not Path(video).is_file():
        return []
    duration = _probe_duration(video)
    if duration <= part_seconds + 0.5:
        return []
    parts_dir = Path(out_dir) / "tiktok_parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    count = int(math.ceil(duration / part_seconds))
    results = []
    for i in range(count):
        start = i * part_seconds
        length = min(part_seconds, duration - start)
        target = parts_dir / ("part_%02d.mp4" % (i + 1))
        try:
            _run_ffmpeg([_ffmpeg(), "-y", "-ss", "%.3f" % start,
                         "-i", str(video), "-t", "%.3f" % length,
                         "-c", "copy", "-movflags", "+faststart", str(target)],
                        log=log)
            if abs(_probe_duration(target) - length) > 2.0:
                raise RuntimeError("stream-copy split drifted")
        except Exception:
            _log(log, "Part %d: re-encoding split." % (i + 1))
            _run_ffmpeg([_ffmpeg(), "-y", "-ss", "%.3f" % start,
                         "-i", str(video), "-t", "%.3f" % length,
                         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                         "-c:a", "aac", "-b:a", "192k",
                         "-movflags", "+faststart", str(target)], log=log)
        results.append(str(target))
        _log(log, "TikTok part %d/%d: %s" % (i + 1, count, target.name))
    return results


def render_project(pid, settings=None, api_keys=None, log=None):
    """Full render: TTS, allocation, ratios, thumbnail, metadata, copies."""
    _check_cancel(pid)
    settings = _settings_for(pid, settings)
    script = _load_script(pid)
    if not script or not script.get("segments"):
        raise RuntimeError("No script yet. Generate or paste a script first.")
    _prog(pid, 2, "Synthesising narration")
    synth = globals().get("synthesize_all")
    if callable(synth):
        result = synth(pid, script, settings, api_keys, log)
        if isinstance(result, dict) and result.get("segments"):
            script = result
        else:
            script = _load_script(pid) or script
    _check_cancel(pid)
    analysis = _load_analysis(pid)
    if not analysis:
        analyze = globals().get("analyze_project")
        if callable(analyze):
            _log(log, "No analysis found; analysing first.")
            result = _call_mapped(analyze,
                                  {"pid": pid, "settings": settings, "log": log},
                                  (pid, settings, log))
            analysis = result if isinstance(result, dict) else _load_analysis(pid)
    analysis = analysis or {}
    source = _source_video(pid)
    total = analysis.get("total") or _probe_duration(source)
    segments, validator = allocate_clips(script, analysis, total)
    script = dict(script, segments=segments, validator=validator)
    _save_script(pid, script)
    _log(log, "Allocation: max_hold %.2fs, coverage error %.2fs" %
         (validator["max_hold"], validator["coverage_error"]))

    ratios = settings.get("ratios") or ["9:16"]
    if isinstance(ratios, str):
        ratios = [r.strip() for r in re.split(r"[, ]+", ratios) if r.strip()]
    videos = {}
    for ratio in ratios:
        _check_cancel(pid)
        path = render_ratio(pid, script, settings, ratio, log, cancel_pid=pid)
        label = _CANVAS.get(str(ratio).lower(), (0, 0, str(ratio)))[2]
        videos[label] = path
    out_dir = _out_dir(pid)
    srt = write_srt(script, out_dir / "subtitles.srt",
                    script.get("language") or settings.get("language"))
    thumbnail = make_thumbnail(pid, script, settings, log)
    outputs = {"videos": videos, "thumbnail": thumbnail, "srt": srt,
               "validator": validator}
    # TikTok parts from the vertical render when available.
    primary = videos.get("9x16") or next(iter(videos.values()), None)
    parts = split_tiktok_parts(primary, settings.get("tiktok_part_seconds"),
                               out_dir, log)
    if parts:
        outputs["tiktok_parts"] = parts
    outputs.update(write_metadata(pid, script, settings, outputs))

    # Copy finals to OUT_DIR/<project name>/ for easy finding/sharing.
    final_root = globals().get("OUT_DIR") or globals().get("OUTPUT_DIR")
    final_dir = Path(final_root).expanduser() if final_root else _base_dir() / "output"
    final_dir = final_dir / _safe_name(_project_name(pid, script=script))
    final_dir.mkdir(parents=True, exist_ok=True)
    copied = {}
    for key in ("thumbnail", "srt", "metadata_json", "metadata_txt",
                "rights", "sync_report"):
        src = outputs.get(key)
        if src and Path(src).is_file():
            dst = final_dir / Path(src).name
            shutil.copyfile(src, dst)
            copied[key] = str(dst)
    copied_videos = {}
    for label, src in videos.items():
        dst = final_dir / Path(src).name
        shutil.copyfile(src, dst)
        copied_videos[label] = str(dst)
    if parts:
        parts_dir = final_dir / "tiktok_parts"
        parts_dir.mkdir(exist_ok=True)
        copied["tiktok_parts"] = []
        for src in parts:
            dst = parts_dir / Path(src).name
            shutil.copyfile(src, dst)
            copied["tiktok_parts"].append(str(dst))
    outputs["final_dir"] = str(final_dir)
    outputs["finals"] = dict(copied, videos=copied_videos)
    _prog(pid, 100, "Done")
    _log(log, "Finished. Finals in %s" % final_dir)
    return outputs


def _has_keys(api_keys):
    if not api_keys:
        return False
    if isinstance(api_keys, dict):
        return any(bool(v) for v in api_keys.values())
    if isinstance(api_keys, (list, tuple)):
        return any(bool(v) for v in api_keys)
    return bool(api_keys)


def _prompt_for(pid, settings, log=None):
    """Build/write the paste-into-an-AI prompt; returns (path, text)."""
    text = ""
    fn = globals().get("build_script_prompt")
    if callable(fn):
        analysis = _load_analysis(pid) or {}
        try:
            result = _call_mapped(
                fn, {"pid": pid, "settings": settings, "analysis": analysis,
                     "log": log}, (pid, settings))
            if isinstance(result, str):
                text = result
            elif isinstance(result, dict):
                text = str(result.get("prompt") or result.get("text") or "")
        except Exception as exc:
            _log(log, "Could not build prompt automatically: %s" % exc)
    path = _proj_dir(pid, create=True) / "prompt.txt"
    if text:
        path.write_text(text, encoding="utf-8")
    elif path.is_file():
        text = path.read_text(encoding="utf-8", errors="replace")
    return str(path), text


def _ensure_script(pid, settings, api_keys, log, payload):
    """Return a script, or None when the user must paste an AI reply."""
    if isinstance(payload.get("script"), dict) and payload["script"].get("segments"):
        return _save_script(pid, payload["script"])
    paste = payload.get("paste_text") or payload.get("reply")
    if paste:
        parse = globals().get("parse_script_reply")
        if not callable(parse):
            raise RuntimeError("parse_script_reply is unavailable")
        script = _call_mapped(parse, {"text": paste, "pid": pid,
                                      "settings": settings}, (paste,))
        if not isinstance(script, dict) or not script.get("segments"):
            raise RuntimeError("Could not parse the pasted script reply")
        return _save_script(pid, script)
    existing = _load_script(pid)
    if existing and existing.get("segments") and not payload.get("regenerate"):
        return existing
    if not _has_keys(api_keys):
        return None
    generate = globals().get("generate_script")
    if not callable(generate):
        raise RuntimeError("generate_script is unavailable")
    result = generate(pid, settings, api_keys, log)
    if isinstance(result, dict) and result.get("segments"):
        return _save_script(pid, result)
    return _load_script(pid)


def run_job(pid, kind, payload=None):
    """Thread worker for analyze / script / render / full jobs.

    Updates JOBS[pid] with status, progress, logs, result and error.
    Statuses: queued, analyzing, scripting, need_script, rendering, done,
    error, cancelled.  API keys live only in this call's payload.
    """
    payload = dict(payload or {})
    api_keys = payload.pop("api_keys", None)
    pid = str(pid)
    job = JOBS.get(pid) if isinstance(JOBS, dict) else None
    if not isinstance(job, dict):
        job = {}
        JOBS[pid] = job
    job.update({"pid": pid, "kind": kind, "status": "queued", "progress": 0,
                "result": None, "error": None, "started_at": time.time()})
    job.setdefault("logs", [])
    job["cancel"] = False
    make_logger = globals().get("make_logger")
    log = None
    if callable(make_logger):
        try:
            log = _call_mapped(make_logger, {"pid": pid}, (pid,))
        except Exception:
            log = None
    if not callable(log):
        def log(message, _job=job):
            _job.setdefault("logs", []).append(str(message))
            _job["logs"] = _job["logs"][-500:]
    try:
        settings = _settings_for(pid, payload.get("settings"))
        if isinstance(payload.get("settings"), dict):
            _save_settings(pid, settings)
        result = None
        if kind in ("analyze", "full"):
            if kind == "analyze" or payload.get("force_analyze") \
                    or not _load_analysis(pid):
                job["status"] = "analyzing"
                _prog(pid, 5, "Analysing video")
                analyze = globals().get("analyze_project")
                if not callable(analyze):
                    raise RuntimeError("analyze_project is unavailable")
                result = _call_mapped(
                    analyze, {"pid": pid, "settings": settings, "log": log},
                    (pid, settings, log))
                if not isinstance(result, dict):
                    result = _load_analysis(pid) or {"ok": True}
                _prog(pid, 100 if kind == "analyze" else 30, "Analysis done")
            _check_cancel(pid)
        if kind in ("script", "full"):
            job["status"] = "scripting"
            _prog(pid, 35 if kind == "full" else 10, "Writing script")
            script = _ensure_script(pid, settings, api_keys, log, payload)
            if not script:
                prompt_path, prompt_text = _prompt_for(pid, settings, log)
                job["status"] = "need_script"
                job["result"] = {"prompt_path": prompt_path,
                                 "prompt_text": prompt_text,
                                 "message": "API key မရှိသေးပါ။ Prompt ကို copy "
                                            "လုပ်ပြီး AI မှာ paste လုပ်ကာ "
                                            "အဖြေကို ပြန်ထည့်ပေးပါ။"}
                _log(log, "Waiting for a pasted script reply. Prompt: %s"
                     % prompt_path)
                return job
            result = {"script": script}
            _prog(pid, 100 if kind == "script" else 45, "Script ready")
            _check_cancel(pid)
        if kind in ("render", "full"):
            if isinstance(payload.get("script"), dict) \
                    and payload["script"].get("segments"):
                _save_script(pid, payload["script"])
            job["status"] = "rendering"
            result = render_project(pid, settings, api_keys, log)
        if kind not in ("analyze", "script", "render", "full"):
            raise ValueError("Unknown job kind: %s" % kind)
        job["status"] = "done"
        job["progress"] = 100
        job["result"] = _jsonable(result)
        _log(log, "Job %s finished." % kind)
    except JobCancelled:
        job["status"] = "cancelled"
        job["error"] = "Cancelled"
        _log(log, "Job cancelled.")
    except Exception as exc:
        job["status"] = "error"
        job["error"] = str(exc)
        _log(log, "Error: %s" % exc)
        _log(log, traceback.format_exc(limit=5))
    finally:
        job["finished_at"] = time.time()
        api_keys = None
        payload.pop("api_keys", None)
    return job


INDEX_HTML = r'''<!DOCTYPE html>
<html lang="my">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>မင်္ဂလာပါ Movie Recap Studio</title>
<style>
:root{--bg:#10131a;--card:#1a1f2b;--card2:#222939;--text:#f2f4f8;--muted:#a7b0c0;
--accent:#ffb020;--accent2:#2dd4bf;--danger:#f87171;--border:#313a4f}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);
font-family:"Noto Sans Myanmar","Pyidaungsu",system-ui,sans-serif;line-height:1.55}
header{padding:18px 22px;background:linear-gradient(90deg,#1a1f2b,#2a2113);
border-bottom:1px solid var(--border);position:sticky;top:0;z-index:5}
h1{margin:0;font-size:24px}header p{margin:2px 0 0;color:var(--muted)}
main{max-width:1280px;margin:auto;padding:18px;display:grid;gap:16px}
.card{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:16px}
h2{margin:0 0 12px;font-size:18px;color:var(--accent)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}
label{display:block;font-size:13px;color:var(--muted);margin-bottom:4px}
input,select,textarea{width:100%;background:var(--card2);color:var(--text);
border:1px solid var(--border);border-radius:9px;padding:9px;font:inherit}
textarea{min-height:90px}button{background:var(--accent);color:#201600;border:0;
border-radius:9px;padding:10px 16px;font:inherit;font-weight:700;cursor:pointer}
button.secondary{background:var(--card2);color:var(--text);border:1px solid var(--border)}
button.teal{background:var(--accent2);color:#04211c}button.danger{background:var(--danger);color:#2b0505}
button:disabled{opacity:.45;cursor:not-allowed}.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.project{padding:9px 12px;border:1px solid var(--border);border-radius:9px;cursor:pointer;background:var(--card2)}
.project.active{border-color:var(--accent);color:var(--accent)}
table{width:100%;border-collapse:collapse}th,td{border-bottom:1px solid var(--border);
padding:7px;vertical-align:top;text-align:left}td textarea{min-height:64px;min-width:220px}
td input{min-width:76px}.frame{width:128px;height:72px;object-fit:cover;border-radius:8px;background:#000}
progress{width:100%;height:20px}pre{background:#0b0e14;border:1px solid var(--border);
border-radius:10px;padding:12px;max-height:300px;overflow:auto;white-space:pre-wrap}
a{color:var(--accent2)}.muted{color:var(--muted)}.checks label{display:inline-flex;gap:6px;
align-items:center;color:var(--text);margin-right:14px}.checks input{width:auto}
@media(max-width:760px){table,thead,tbody,tr,td{display:block}thead{display:none}
td{border:0;padding:5px}.frame{width:100%;height:auto}}
</style>
</head>
<body>
<header><h1>🎬 မင်္ဂလာပါ Movie Recap Studio</h1>
<p>ရုပ်ရှင် video တင်ပါ → ခွဲခြမ်းစိတ်ဖြာပါ → မြန်မာ script ရေးပါ → အသံနှင့် video ထုတ်ပါ</p></header>
<main>
<section class="card"><h2>၁။ Video တင်ရန်</h2>
<div class="row"><input id="videoFile" type="file" accept="video/*" style="flex:1;min-width:240px">
<button id="uploadBtn">Upload တင်မယ်</button>
<button class="secondary" id="refreshBtn">Project များ ပြန်ကြည့်မယ်</button></div>
<p class="muted" id="currentProject">Project မရွေးရသေးပါ</p>
<div id="projects" class="row"></div></section>

<section class="card"><h2>၂။ Settings</h2><div class="grid">
<div><label>ဘာသာစကား Language</label><select id="language">
<option value="my">မြန်မာ</option><option value="en">English</option></select></div>
<div><label>အသံ Voice</label><select id="voice">
<option value="my-MM-ThihaNeural">မြန်မာ အမျိုးသား (Thiha)</option>
<option value="my-MM-NilarNeural">မြန်မာ အမျိုးသမီး (Nilar)</option>
<option value="default">Default</option></select></div>
<div><label>ပစ်မှတ်ကြာချိန် (စက္ကန့်)</label><input id="target_seconds" type="number" value="95" min="20"></div>
<div><label>စာတန်းထိုး ပုံစံ</label><select id="subtitle_style">
<option value="classic">Classic</option><option value="box">Box</option>
<option value="minimal">Minimal</option></select></div>
<div><label>မူရင်းအသံ Original audio</label><select id="original_audio">
<option value="mute">ပိတ်ထားမယ် (Mute)</option><option value="duck">တိုးတိုးထားမယ် (Duck)</option>
<option value="keep">ထားမယ် (Keep)</option></select></div>
<div><label>Duck volume</label><input id="duck_volume" type="number" step="0.01" value="0.06"></div>
<div><label>Music volume</label><input id="music_volume" type="number" step="0.01" value="0.08"></div>
<div><label>နောက်ခံတေး Music (library ဖိုင်အမည်)</label><input id="music" placeholder="music.mp3">
<input id="musicFile" type="file" accept="audio/*"></div>
<div><label>Logo (library ဖိုင်အမည်)</label><input id="logo" placeholder="logo.png">
<input id="logoFile" type="file" accept="image/*"></div>
<div><label>Watermark စာသား</label><input id="watermark" placeholder="မင်္ဂလာပါ Studio"></div>
<div><label>TikTok အပိုင်း (စက္ကန့်၊ 0 = မခွဲပါ)</label>
<input id="tiktok_part_seconds" type="number" value="0" min="0"></div>
<div><label>Whisper model</label><select id="whisper_size">
<option>tiny</option><option>base</option><option selected>small</option>
<option>medium</option><option>large-v3</option></select></div>
<div><label>TTS engine</label><select id="tts_engine">
<option value="gemini">Gemini</option><option value="edge">Edge TTS</option>
<option value="auto">Auto</option></select></div>
<div><label>မူပိုင်ခွင့် ပိုင်ရှင် Rights owner</label><input id="rights_owner"></div>
<div><label>License</label><input id="rights_license"></div>
<div><label>Rights မှတ်ချက်</label><input id="rights_notes"></div>
</div>
<p class="checks"><label><input type="checkbox" class="ratio" value="9:16" checked>9:16</label>
<label><input type="checkbox" class="ratio" value="16:9">16:9</label>
<label><input type="checkbox" class="ratio" value="1:1">1:1</label></p>
<div class="grid">
<div><label>Gemini API key</label><input id="geminiKey" type="password" autocomplete="off"></div>
<div><label>Claude API key</label><input id="claudeKey" type="password" autocomplete="off"></div>
<div><label>OpenAI API key</label><input id="openaiKey" type="password" autocomplete="off"></div>
</div><p class="muted">API key များကို မသိမ်းဆည်းပါ။ လုပ်ဆောင်ချိန်အတွင်းသာ အသုံးပြုပါသည်။</p>
<div class="row"><button class="secondary" id="saveSettingsBtn">Settings သိမ်းမယ်</button>
<button class="danger" id="deleteBtn">Project ဖျက်မယ်</button></div></section>

<section class="card"><h2>၃။ လုပ်ဆောင်ရန်</h2>
<div class="row"><button id="analyzeBtn">🔍 Analyze ခွဲခြမ်းမယ်</button>
<button id="scriptBtn">✍️ Script ရေးမယ်</button>
<button class="teal" id="renderBtn">🎞️ Render video ထုတ်မယ်</button>
<button class="secondary" id="fullBtn">အစအဆုံး လုပ်မယ်</button>
<button class="danger" id="cancelBtn">⏹ ရပ်မယ် Cancel</button></div>
<p><span id="jobStatus">အဆင်သင့်</span></p><progress id="jobProgress" max="100" value="0"></progress>
<pre id="jobLog"></pre></section>

<section class="card"><h2>၄။ Prompt / AI အဖြေ ပြန်ထည့်ရန်</h2>
<label>Prompt (API key မရှိရင် copy လုပ်ပြီး AI မှာ paste လုပ်ပါ)</label>
<textarea id="promptText" readonly></textarea>
<div class="row"><button class="secondary" id="copyPromptBtn">Prompt copy</button>
<button class="secondary" id="downloadPromptBtn">Prompt download</button></div>
<label style="margin-top:12px">AI အဖြေ paste လုပ်ရန်</label>
<textarea id="pasteText" placeholder="AI ပြန်ပေးတဲ့ script အဖြေကို ဒီမှာ paste လုပ်ပါ"></textarea>
<button id="pasteBtn">အဖြေကို script အဖြစ် သိမ်းမယ်</button></section>

<section class="card"><h2>၅။ Script ပြင်ရန်</h2>
<div class="grid"><div><label>ခေါင်းစဉ် Title</label><input id="scriptTitle"></div>
<div><label>Hashtags</label><input id="scriptHashtags"></div></div>
<label>ဖော်ပြချက် Description</label><textarea id="scriptDescription"></textarea>
<div style="overflow:auto"><table><thead><tr><th>Frame</th><th>အစအချိန်</th>
<th>စာသား</th><th>Emotion</th><th>Voice</th><th>အစီအစဉ်</th></tr></thead>
<tbody id="segmentRows"></tbody></table></div>
<div class="row"><button class="secondary" id="addSegmentBtn">+ Segment ထည့်မယ်</button>
<button id="saveScriptBtn">Script သိမ်းမယ်</button></div></section>

<section class="card"><h2>၆။ ရလဒ်များ Outputs</h2><div id="outputs" class="muted">
Render ပြီးရင် download link များ ဒီမှာ ပေါ်ပါမယ်။</div></section>
</main>
<script>
let pid = localStorage.getItem('recapPid') || '';
let pollTimer = null, lastStatus = '';
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(path, options) {
  const res = await fetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || ('HTTP ' + res.status));
  return data;
}
function needProject(){ if(!pid){ alert('အရင် video တင်ပြီး project ရွေးပါ'); throw new Error('no project'); } }
function collectSettings(){
  const s = {ratios:[...document.querySelectorAll('.ratio:checked')].map(x=>x.value)};
  ['language','voice','subtitle_style','original_audio','music','logo','watermark',
   'whisper_size','tts_engine','rights_owner','rights_license','rights_notes']
   .forEach(id => s[id] = $(id).value.trim());
  ['target_seconds','tiktok_part_seconds'].forEach(id => s[id] = Number($(id).value)||0);
  ['duck_volume','music_volume'].forEach(id => s[id] = Number($(id).value)||0);
  return s;
}
function fillSettings(s){
  if(!s) return;
  Object.keys(s).forEach(k => { const el=$(k); if(el && typeof s[k]!=='object') el.value=s[k]; });
  if(Array.isArray(s.ratios)) document.querySelectorAll('.ratio')
    .forEach(x => x.checked = s.ratios.includes(x.value));
}
function collectKeys(){
  const keys = {};
  if($('geminiKey').value.trim()) keys.gemini = [$('geminiKey').value.trim()];
  if($('claudeKey').value.trim()) keys.Muse = [$('claudeKey').value.trim()];
  if($('openaiKey').value.trim()) keys.openai = [$('openaiKey').value.trim()];
  return keys;
}
async function loadProjects(){
  const data = await api('/api/projects');
  $('projects').innerHTML = (data.projects||[]).map(p =>
    `<div class="project ${p.id===pid?'active':''}" data-pid="${esc(p.id)}">
     ${esc(p.name||p.id)}<br><small>${esc(p.id)}</small></div>`).join('')
     || '<span class="muted">Project မရှိသေးပါ</span>';
  document.querySelectorAll('.project').forEach(el =>
    el.onclick = () => selectProject(el.dataset.pid));
}
async function selectProject(id){
  pid = id; localStorage.setItem('recapPid', pid);
  await loadProjects(); await loadProject(); pollJob();
}
async function loadProject(){
  if(!pid) return;
  const d = await api('/api/project?pid=' + encodeURIComponent(pid));
  $('currentProject').textContent = 'လက်ရှိ project: ' + (d.project.name||pid) + ' ('+pid+')';
  fillSettings(d.settings);
  if(d.prompt_text) $('promptText').value = d.prompt_text;
  renderScript(d.script || {segments:[]});
  renderOutputs(d.outputs || []);
  if(d.job) showJob(d.job);
}
function renderOutputs(outputs){
  $('outputs').innerHTML = outputs.length ? outputs.map(o =>
    `<p>⬇ <a href="${esc(o.url)}" download>${esc(o.name)}</a>
     <span class="muted">${esc(o.size||'')}</span></p>`).join('')
    : 'Render ပြီးရင် download link များ ဒီမှာ ပေါ်ပါမယ်။';
}
function renderScript(script){
  $('scriptTitle').value = script.title || '';
  $('scriptDescription').value = script.description || '';
  $('scriptHashtags').value = Array.isArray(script.hashtags)
    ? script.hashtags.join(' ') : (script.hashtags || '');
  $('segmentRows').innerHTML = (script.segments||[]).map((s,i) => `<tr data-i="${i}">
    <td><img class="frame" alt="" src="/api/frame?pid=${encodeURIComponent(pid)}&t=${Number(s.clip_start ?? s.start ?? 0)}"
      onerror="this.style.display='none'"></td>
    <td><input class="seg-start" type="number" step="0.1" value="${esc(s.start ?? 0)}"></td>
    <td><textarea class="seg-text">${esc(s.text||'')}</textarea></td>
    <td><input class="seg-emotion" value="${esc(s.emotion||'')}"></td>
    <td><input class="seg-voice" value="${esc(s.voice||'')}"></td>
    <td><div class="row">
      <button class="secondary seg-up">↑</button><button class="secondary seg-down">↓</button>
      <button class="secondary seg-preview">🔊 အသံ</button>
      <button class="danger seg-del">ဖျက်</button></div></td></tr>`).join('');
  document.querySelectorAll('#segmentRows tr').forEach(row => {
    const i = Number(row.dataset.i);
    row.querySelector('.seg-up').onclick = () => moveSegment(i,-1);
    row.querySelector('.seg-down').onclick = () => moveSegment(i,1);
    row.querySelector('.seg-del').onclick = () => {
      const s=collectScript(); s.segments.splice(i,1); renderScript(s); };
    row.querySelector('.seg-preview').onclick = () => previewVoice(i);
  });
}
function collectScript(){
  const segments = [...document.querySelectorAll('#segmentRows tr')].map((row,i) => ({
    id:i+1, start:Number(row.querySelector('.seg-start').value)||0,
    text:row.querySelector('.seg-text').value,
    emotion:row.querySelector('.seg-emotion').value,
    voice:row.querySelector('.seg-voice').value }));
  return {title:$('scriptTitle').value, description:$('scriptDescription').value,
    hashtags:$('scriptHashtags').value.split(/[\s,]+/).filter(Boolean),
    language:$('language').value, voice:$('voice').value, segments};
}
function moveSegment(i, delta){
  const s=collectScript(), j=i+delta;
  if(j<0||j>=s.segments.length) return;
  [s.segments[i],s.segments[j]]=[s.segments[j],s.segments[i]];
  s.segments.forEach((x,n)=>x.id=n+1); renderScript(s);
}
async function previewVoice(i){
  needProject(); const s=collectScript().segments[i];
  const d=await api('/api/voice-preview',{method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({pid, segment:s, settings:collectSettings(), api_keys:collectKeys()})});
  new Audio(d.url).play();
}
function showJob(job){
  $('jobStatus').textContent = 'အခြေအနေ: ' + (job.status||'idle') +
    (job.message ? ' — '+job.message : '') + (job.error ? ' — '+job.error : '');
  $('jobProgress').value = Number(job.progress||0);
  $('jobLog').textContent = (job.logs||[]).join('\n');
  $('jobLog').scrollTop = $('jobLog').scrollHeight;
  if(job.result && job.result.prompt_text) $('promptText').value = job.result.prompt_text;
  const terminal = ['done','error','cancelled','need_script'].includes(job.status);
  if(terminal && lastStatus !== job.status){ lastStatus=job.status; loadProject(); }
  if(!terminal) lastStatus = job.status;
  return terminal;
}
async function pollJob(){
  if(!pid) return;
  clearTimeout(pollTimer);
  try{
    const job = await api('/api/job?pid=' + encodeURIComponent(pid));
    if(!showJob(job)) pollTimer=setTimeout(pollJob,1500);
  }catch(e){ pollTimer=setTimeout(pollJob,3000); }
}
async function startJob(path, extra){
  needProject();
  await api('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({pid, settings:collectSettings()})});
  const body = Object.assign({pid, settings:collectSettings(), api_keys:collectKeys()}, extra||{});
  if(path==='/api/render' && document.querySelectorAll('#segmentRows tr').length)
    body.script = collectScript();
  await api(path,{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(body)});
  lastStatus=''; pollJob();
}
async function uploadRaw(file, kind){
  const res = await fetch('/api/upload' + (kind ? '?kind='+kind : ''), {
    method:'POST', headers:{'X-Filename':encodeURIComponent(file.name),
    'Content-Type':file.type||'application/octet-stream'}, body:file});
  const data = await res.json().catch(()=>({}));
  if(!res.ok) throw new Error(data.error||('HTTP '+res.status));
  return data;
}
$('uploadBtn').onclick = async () => {
  const f=$('videoFile').files[0]; if(!f) return alert('Video ဖိုင် ရွေးပါ');
  $('uploadBtn').disabled=true;
  try{ const d=await uploadRaw(f); await selectProject(d.pid||d.id); }
  catch(e){ alert(e.message); } finally{ $('uploadBtn').disabled=false; }
};
$('refreshBtn').onclick = loadProjects;
$('musicFile').onchange = async e => { if(e.target.files[0]){
  const d=await uploadRaw(e.target.files[0],'music'); $('music').value=d.name; } };
$('logoFile').onchange = async e => { if(e.target.files[0]){
  const d=await uploadRaw(e.target.files[0],'logo'); $('logo').value=d.name; } };
$('saveSettingsBtn').onclick = async () => { needProject();
  await api('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({pid,settings:collectSettings()})}); alert('Settings သိမ်းပြီးပါပြီ'); };
$('deleteBtn').onclick = async () => { needProject();
  if(!confirm('ဒီ project ကို ဖျက်မှာ သေချာပါသလား?')) return;
  await api('/api/delete',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({pid})}); pid=''; localStorage.removeItem('recapPid'); loadProjects(); };
$('analyzeBtn').onclick = () => startJob('/api/analyze').catch(e=>alert(e.message));
$('scriptBtn').onclick = () => startJob('/api/script',{regenerate:true}).catch(e=>alert(e.message));
$('renderBtn').onclick = () => startJob('/api/render').catch(e=>alert(e.message));
$('fullBtn').onclick = () => startJob('/api/render',{full:true}).catch(e=>alert(e.message));
$('cancelBtn').onclick = async () => { needProject();
  await api('/api/cancel',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({pid})}); pollJob(); };
$('copyPromptBtn').onclick = async () => {
  try{ await navigator.clipboard.writeText($('promptText').value); }
  catch(e){ $('promptText').select(); document.execCommand('copy'); } };
$('downloadPromptBtn').onclick = () => {
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([$('promptText').value],{type:'text/plain'}));
  a.download='prompt.txt'; a.click(); URL.revokeObjectURL(a.href); };
$('pasteBtn').onclick = async () => { needProject();
  const d=await api('/api/script/paste',{method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({pid,text:$('pasteText').value,settings:collectSettings()})});
  renderScript(d.script); alert('Script သိမ်းပြီးပါပြီ'); };
$('addSegmentBtn').onclick = () => { const s=collectScript();
  s.segments.push({id:s.segments.length+1,start:0,text:'',emotion:'',voice:$('voice').value});
  renderScript(s); };
$('saveScriptBtn').onclick = async () => { needProject();
  await api('/api/script/save',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({pid,script:collectScript()})}); alert('Script သိမ်းပြီးပါပြီ'); };
loadProjects().then(() => { if(pid) selectProject(pid); }).catch(()=>{});
</script>
</body>
</html>
'''


def _is_within(path, root):
    try:
        return Path(path).resolve().is_relative_to(Path(root).resolve())
    except AttributeError:
        return os.path.commonpath([str(Path(path).resolve()),
                                   str(Path(root).resolve())]) == str(Path(root).resolve())


def _list_projects():
    fn = globals().get("list_projects")
    items = None
    if callable(fn):
        try:
            items = fn()
        except Exception:
            items = None
    projects = []
    if isinstance(items, (list, tuple)):
        for item in items:
            if isinstance(item, dict):
                pid = str(item.get("id") or item.get("pid") or "")
                if pid:
                    projects.append(dict(item, id=pid, pid=pid,
                                         name=item.get("name") or _project_name(pid, item)))
            elif item:
                pid = str(item)
                projects.append({"id": pid, "pid": pid, "name": _project_name(pid)})
    if not projects:
        root = _projects_root()
        if root.is_dir():
            for path in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime,
                               reverse=True):
                if path.is_dir():
                    project = _read_json(path / "project.json", {}) or {}
                    projects.append({
                        "id": path.name, "pid": path.name,
                        "name": project.get("name") or project.get("title") or path.name,
                        "has_script": bool(_load_script(path.name)),
                        "has_analysis": bool(_load_analysis(path.name)),
                    })
    return projects


def _project_payload(pid):
    project = _load_project(pid)
    script = _load_script(pid)
    analysis = _load_analysis(pid) or {}
    outputs = []
    out_dir = _out_dir(pid, create=False)
    if out_dir.is_dir():
        for path in sorted(out_dir.rglob("*")):
            if path.is_file():
                rel = path.relative_to(_proj_dir(pid)).as_posix()
                outputs.append({
                    "name": path.relative_to(out_dir).as_posix(),
                    "url": "/files/%s/%s" % (quote(str(pid)), quote(rel)),
                    "size": "%.1f MB" % (path.stat().st_size / 1048576.0),
                })
    prompt_path = _proj_dir(pid) / "prompt.txt"
    prompt_text = prompt_path.read_text(encoding="utf-8", errors="replace") \
        if prompt_path.is_file() else ""
    if not prompt_text and analysis:
        try:
            _path, prompt_text = _prompt_for(pid, _settings_for(pid))
        except Exception:
            prompt_text = ""
    summary = {k: analysis.get(k) for k in
               ("total", "language", "shots") if k in analysis}
    summary["span_count"] = len(analysis.get("spans") or [])
    summary["sheets"] = analysis.get("sheets") or []
    job = JOBS.get(str(pid)) if isinstance(JOBS, dict) else None
    return {
        "project": dict(project, id=str(pid), pid=str(pid),
                        name=_project_name(pid, project, script)),
        "settings": _settings_for(pid),
        "script": script,
        "analysis": summary,
        "outputs": outputs,
        "prompt_text": prompt_text,
        "job": _jsonable(job) if isinstance(job, dict) else None,
    }


def _start_job(pid, kind, payload):
    pid = str(pid)
    existing = JOBS.get(pid) if isinstance(JOBS, dict) else None
    if isinstance(existing, dict) and existing.get("status") in (
            "queued", "analyzing", "scripting", "rendering"):
        return existing, False
    JOBS[pid] = {"pid": pid, "kind": kind, "status": "queued",
                  "progress": 0, "logs": [], "result": None, "error": None,
                  "cancel": False}
    thread = threading.Thread(target=run_job, args=(pid, kind, payload),
                              daemon=True, name="recap-job-%s" % pid)
    thread.start()
    return JOBS[pid], True


def _create_project_from_upload(temp_path, filename):
    fn = globals().get("new_project")
    if callable(fn):
        result = _call_mapped(fn, {"movie_ref": str(temp_path)}, (str(temp_path),))
        if isinstance(result, dict):
            pid = result.get("id") or result.get("pid")
            if pid:
                return str(pid)
        elif result:
            return str(result)
    # Fallback project creation when the prefix helper is absent/returns None.
    stamp = time.strftime("%Y%m%d-%H%M%S")
    pid = "%s-%s" % (stamp, uuid.uuid4().hex[:6])
    pdir = _proj_dir(pid, create=True)
    suffix = Path(filename).suffix.lower() or ".mp4"
    source = pdir / ("source" + suffix)
    shutil.move(str(temp_path), str(source))
    _write_json(pdir / "project.json", {
        "id": pid, "pid": pid, "name": Path(filename).stem,
        "source": str(source), "created_at": time.time(),
    })
    return pid


class Handler(BaseHTTPRequestHandler):
    server_version = "MingalarparRecapStudio/1.0"

    def log_message(self, fmt, *args):  # keep the console readable
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    # -- helpers -----------------------------------------------------------
    def _send_json(self, data, status=200):
        body = json.dumps(_jsonable(data), ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, text):
        body = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > 20 * 1024 * 1024:
            raise ValueError("Request body too large")
        raw = self.rfile.read(length) if length else b"{}"
        data = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(data, dict):
            raise ValueError("JSON object expected")
        return data

    def _serve_file(self, path):
        path = Path(path)
        if not path.is_file():
            self._send_json({"error": "Not found"}, 404)
            return
        size = path.stat().st_size
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        start, end, status = 0, size - 1, 200
        range_header = self.headers.get("Range") or ""
        match = re.match(r"bytes=(\d*)-(\d*)", range_header)
        if match and size:
            if match.group(1):
                start = int(match.group(1))
            if match.group(2):
                end = min(end, int(match.group(2)))
            if start > end:
                self.send_response(416)
                self.end_headers()
                return
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if status == 206:
            self.send_header("Content-Range",
                             "bytes %d-%d/%d" % (start, end, size))
        self.end_headers()
        with open(path, "rb") as fh:
            fh.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = fh.read(min(1024 * 256, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    # -- GET ---------------------------------------------------------------
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        try:
            if path == "/":
                self._send_html(INDEX_HTML)
            elif path == "/api/projects":
                self._send_json({"projects": _list_projects()})
            elif path == "/api/project":
                pid = query.get("pid") or ""
                if not _proj_dir(pid).is_dir():
                    self._send_json({"error": "Project not found"}, 404)
                else:
                    self._send_json(_project_payload(pid))
            elif path == "/api/job":
                pid = query.get("pid") or ""
                job = JOBS.get(pid) if isinstance(JOBS, dict) else None
                self._send_json(_jsonable(job) if isinstance(job, dict)
                                else {"pid": pid, "status": "idle",
                                      "progress": 0, "logs": []})
            elif path == "/api/frame":
                self._frame(query)
            elif path.startswith("/files/"):
                parts = path.split("/", 3)
                if len(parts) < 4:
                    raise ValueError("Bad file path")
                pid, rel = unquote(parts[2]), unquote(parts[3])
                root = _proj_dir(pid)
                target = (root / rel).resolve()
                if not _is_within(target, root):
                    self._send_json({"error": "Forbidden"}, 403)
                else:
                    self._serve_file(target)
            elif path.startswith("/library/"):
                parts = path.split("/", 3)
                if len(parts) < 4:
                    raise ValueError("Bad library path")
                kind, name = unquote(parts[2]), unquote(parts[3])
                root = _library_dir()
                target = (root / kind / name).resolve()
                if not _is_within(target, root):
                    self._send_json({"error": "Forbidden"}, 403)
                else:
                    self._serve_file(target)
            else:
                self._send_json({"error": "Not found"}, 404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, 500)

    def _frame(self, query):
        pid = query.get("pid") or ""
        try:
            at = max(0.0, float(query.get("t") or 0))
        except Exception:
            at = 0.0
        frames = _proj_dir(pid, create=True) / "frames"
        frames.mkdir(exist_ok=True)
        target = frames / ("frame_%08d.jpg" % int(at * 10))
        if not target.is_file():
            source = _source_video(pid)
            _run_ffmpeg([_ffmpeg(), "-y", "-ss", "%.3f" % at,
                         "-i", str(source), "-frames:v", "1",
                         "-vf", "scale=320:-2", "-q:v", "5", str(target)])
        self._serve_file(target)

    # -- POST --------------------------------------------------------------
    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        try:
            if path == "/api/upload":
                self._upload(query)
                return
            body = self._read_json()
            pid = str(body.get("pid") or body.get("id") or "")
            if path in ("/api/analyze", "/api/script", "/api/render", "/api/full"):
                if not _proj_dir(pid).is_dir():
                    self._send_json({"error": "Project not found"}, 404)
                    return
                kind = {"/api/analyze": "analyze", "/api/script": "script",
                        "/api/render": "render", "/api/full": "full"}[path]
                if body.get("full"):
                    kind = "full"
                job, started = _start_job(pid, kind, body)
                self._send_json({"job": _jsonable(job), "started": started},
                                202 if started else 200)
            elif path == "/api/script/save":
                script = body.get("script") or {}
                if not isinstance(script, dict):
                    raise ValueError("script object expected")
                _save_script(pid, script)
                self._send_json({"ok": True, "script": script})
            elif path == "/api/script/paste":
                settings = _settings_for(pid, body.get("settings"))
                script = _ensure_script(pid, settings, None, None,
                                        {"paste_text": body.get("text") or ""})
                self._send_json({"ok": True, "script": script})
            elif path == "/api/voice-preview":
                self._voice_preview(pid, body)
            elif path == "/api/cancel":
                job = JOBS.get(pid) if isinstance(JOBS, dict) else None
                if isinstance(job, dict):
                    job["cancel"] = True
                    job["cancelled"] = True
                    if job.get("status") in ("queued", "analyzing",
                                             "scripting", "rendering"):
                        job["status"] = "cancelling"
                self._send_json({"ok": True, "job": _jsonable(job)})
            elif path == "/api/settings":
                settings = _save_settings(pid, _settings_for(
                    pid, body.get("settings") or {}))
                self._send_json({"ok": True, "settings": settings})
            elif path == "/api/delete":
                self._delete(pid)
            else:
                self._send_json({"error": "Not found"}, 404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, 500)

    def _upload(self, query):
        filename = unquote(self.headers.get("X-Filename") or "video.mp4")
        filename = Path(filename).name or "video.mp4"
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            self._send_json({"error": "Empty upload"}, 400)
            return
        if length > 8 * 1024 * 1024 * 1024:
            self._send_json({"error": "File too large"}, 413)
            return
        kind = (query.get("kind") or "").lower()
        if kind in ("music", "logo"):
            folder = _library_dir() / kind
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / _safe_name(Path(filename).stem, kind)
            target = target.with_suffix(Path(filename).suffix.lower())
            self._stream_to(target, length)
            self._send_json({"ok": True, "kind": kind, "name": target.name,
                             "url": "/library/%s/%s" % (kind, quote(target.name))})
            return
        staging = _base_dir() / "uploads"
        staging.mkdir(parents=True, exist_ok=True)
        temp = staging / ("%s-%s" % (uuid.uuid4().hex[:8], filename))
        self._stream_to(temp, length)
        try:
            pid = _create_project_from_upload(temp, filename)
        finally:
            if temp.is_file():
                try:
                    temp.unlink()
                except Exception:
                    pass
        self._send_json({"ok": True, "pid": pid, "id": pid,
                         "name": Path(filename).stem}, 201)

    def _stream_to(self, target, length):
        remaining = length
        with open(target, "wb") as fh:
            while remaining > 0:
                chunk = self.rfile.read(min(1024 * 256, remaining))
                if not chunk:
                    break
                fh.write(chunk)
                remaining -= len(chunk)
        if remaining:
            raise IOError("Upload ended early")

    def _voice_preview(self, pid, body):
        segment = dict(body.get("segment") or {})
        if not segment.get("text"):
            raise ValueError("Segment text is required")
        settings = _settings_for(pid, body.get("settings"))
        original = _load_script(pid)
        preview_script = {
            "title": "preview", "language": settings.get("language") or "my",
            "voice": segment.get("voice") or settings.get("voice"),
            "segments": [dict(segment, id=segment.get("id") or 1)],
        }
        synth = globals().get("synthesize_all")
        if not callable(synth):
            raise RuntimeError("synthesize_all is unavailable")
        try:
            result = synth(pid, preview_script, settings,
                           body.get("api_keys"), None)
            script = result if isinstance(result, dict) else preview_script
            audio = _segment_audio_path(pid, (script.get("segments") or [segment])[0])
        finally:
            if original:
                _save_script(pid, original)  # preview must not clobber script
        if not audio:
            raise RuntimeError("Voice preview produced no audio")
        rel = audio.resolve().relative_to(_proj_dir(pid).resolve()).as_posix() \
            if _is_within(audio, _proj_dir(pid)) else audio.name
        self._send_json({"ok": True,
                         "url": "/files/%s/%s" % (quote(pid), quote(rel))})

    def _delete(self, pid):
        job = JOBS.get(pid) if isinstance(JOBS, dict) else None
        if isinstance(job, dict) and job.get("status") in (
                "queued", "analyzing", "scripting", "rendering"):
            self._send_json({"error": "Job is running; cancel it first"}, 409)
            return
        fn = globals().get("delete_project")
        if callable(fn):
            _call_mapped(fn, {"pid": pid}, (pid,))
            self._send_json({"ok": True})
            return
        root = _projects_root().resolve()
        target = _proj_dir(pid).resolve()
        if target == root or not _is_within(target, root):
            self._send_json({"error": "Forbidden"}, 403)
            return
        if target.is_dir():
            shutil.rmtree(target)
        if isinstance(JOBS, dict):
            JOBS.pop(pid, None)
        self._send_json({"ok": True})


def serve(port=8765, open_browser=True):
    """Serve the local web UI on localhost only."""
    server = ThreadingHTTPServer(("127.0.0.1", int(port)), Handler)
    url = "http://127.0.0.1:%d/" % int(port)
    print("မင်္ဂလာပါ Movie Recap Studio: %s" % url, flush=True)
    print("ရပ်ရန် Ctrl+C နှိပ်ပါ။", flush=True)
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


def _env_api_keys():
    def split_env(*names):
        for name in names:
            value = os.environ.get(name)
            if value:
                return [v.strip() for v in value.split(",") if v.strip()]
        return []
    keys = {
        "gemini": split_env("GEMINI_API_KEYS", "GEMINI_API_KEY", "GOOGLE_API_KEY"),
        "Muse": split_env("CLAUDE_API_KEYS", "CLAUDE_API_KEY",
                            "ANTHROPIC_API_KEY"),
        "openai": split_env("OPENAI_API_KEYS", "OPENAI_API_KEY"),
    }
    return {k: v for k, v in keys.items() if v}


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="မင်္ဂလာပါ Burmese Movie Recap Studio")
    parser.add_argument("movie", nargs="?", help="Movie video file (optional)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--no-install", action="store_true",
                        help="Do not prompt to install missing packages")
    parser.add_argument("--target", type=int, help="Target seconds")
    parser.add_argument("--voice")
    parser.add_argument("--language")
    parser.add_argument("--ratios", help="Comma list, e.g. 9:16,16:9")
    parser.add_argument("--whisper", dest="whisper_size")
    parser.add_argument("--music")
    parser.add_argument("--logo")
    parser.add_argument("--watermark")
    parser.add_argument("--original-audio", choices=("mute", "duck", "keep"))
    parser.add_argument("--tiktok-part", type=int, dest="tiktok_part_seconds")
    parser.add_argument("--rights-owner")
    parser.add_argument("--rights-license")
    parser.add_argument("--rights-notes")
    args = parser.parse_args(argv)

    ensure = globals().get("ensure_packages")
    if callable(ensure):
        # Part A owns package policy; pass the install preference only if
        # its signature accepts an argument.
        try:
            params = [p for p in inspect.signature(ensure).parameters.values()
                      if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
        except (TypeError, ValueError):
            params = []
        if params:
            ensure(not args.no_install)
        else:
            ensure()

    if not args.movie:
        serve(port=args.port, open_browser=not args.no_browser)
        return 0

    movie = Path(args.movie).expanduser()
    if not movie.is_file():
        parser.error("Movie file not found: %s" % movie)
    new_project = globals().get("new_project")
    if callable(new_project):
        result = _call_mapped(new_project, {"movie_ref": str(movie)},
                              (str(movie),))
        pid = str(result.get("id") or result.get("pid")) \
            if isinstance(result, dict) else str(result or "")
    else:
        pid = _create_project_from_upload(movie, movie.name)
    if not pid:
        raise RuntimeError("new_project did not return a project id")
    overrides = {}
    for key in ("voice", "language", "whisper_size", "music", "logo",
                "watermark", "original_audio", "tiktok_part_seconds",
                "rights_owner", "rights_license", "rights_notes"):
        value = getattr(args, key, None)
        if value is not None:
            overrides[key] = value
    if args.target is not None:
        overrides["target_seconds"] = args.target
    if args.ratios:
        overrides["ratios"] = [r.strip() for r in args.ratios.split(",") if r.strip()]
    settings = _settings_for(pid, overrides)
    _save_settings(pid, settings)

    def log(message):
        print(message, flush=True)

    analyze = globals().get("analyze_project")
    if callable(analyze) and not _load_analysis(pid):
        print("Analysing %s ..." % movie.name)
        _call_mapped(analyze, {"pid": pid, "settings": settings, "log": log},
                     (pid, settings, log))
    api_keys = _env_api_keys()
    script = _ensure_script(pid, settings, api_keys, log, {})
    if not script:
        prompt_path, _text = _prompt_for(pid, settings, log)
        print("\nAPI key မရှိသေးသောကြောင့် ရပ်ထားပါသည်။")
        print("Prompt ဖိုင်: %s" % prompt_path)
        print("Prompt ကို AI မှာ paste လုပ်ပြီး အဖြေကို web UI မှာ ပြန်ထည့်ပါ၊")
        print("သို့မဟုတ် GEMINI_API_KEY / CLAUDE_API_KEY / OPENAI_API_KEY "
              "environment variable ထည့်ပြီး ပြန်လည်ပတ်ပါ။")
        raise SystemExit(2)
    outputs = render_project(pid, settings, api_keys, log)
    print("\nOutputs:")
    print(json.dumps(_jsonable(outputs), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    main()
