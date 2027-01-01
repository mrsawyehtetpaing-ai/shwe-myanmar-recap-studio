# 1-ရွှေမြန်မာ Recap Studio

Single-file Burmese movie recap studio: `movie_recap.py`

## Install

Python 3.10+ လိုပါတယ်။

```bash
pip install faster-whisper edge-tts pillow numpy
```

ffmpeg ကို PATH ထဲမှာ ရှိရင် သုံးပါမယ်။ မရှိရင်:

```bash
pip install imageio-ffmpeg
```

ပထမဆုံး run တဲ့အခါ missing package တွေကို install လုပ်မလား မေးပါမယ်။
မမေးစေချင်ရင် `--no-install` သုံးပါ။

## Studio (browser UI)

```bash
python movie_recap.py
```

Browser မှာ http://127.0.0.1:8765 ဖွင့်ပါမယ်။

1. Video တင်ပြီး **Script ဖန်တီးမယ်** နှိပ်ပါ။ Transcribe + scene analysis + frame sheets ကို project အလိုက် cache လုပ်ထားပါတယ်။
2. Script ကို ပြန်ကြည့်/ပြင်ပါ — စာ၊ ခံစားချက်၊ scene ပုံ၊ အစီအစဉ်၊ အသံစမ်းနားထောင်လို့ ရပါတယ်။
3. Render နှိပ်ပါ — 16:9 / 9:16 / 1:1၊ TikTok Part ခွဲ၊ စာတန်းပုံစံ၊ music၊ logo/watermark၊ loudness၊ thumbnail၊ title/description/hashtag နဲ့ rights မှတ်တမ်း ထွက်ပါမယ်။

## CLI

```bash
python movie_recap.py movie.mp4
python movie_recap.py movie.mp4 --target 95 --voice m_narrator --ratios 9:16,16:9
python movie_recap.py movie.mp4 --tiktok-part 60 --watermark "@YourChannel"
```

## API key (optional)

Key မရှိလည်း Studio သုံးလို့ရပါတယ် — script အဆင့်မှာ frame sheets + prompt ကို download/copy လုပ်ပြီး claude.ai မှာ attach လုပ်ကာ အဖြေကို ပြန်ကူးထည့်ပါ။

Key ရှိရင် environment မှာ ထားပါ (code ထဲ မထည့်ပါနဲ့၊ chat ထဲ မပို့ပါနဲ့):

```bash
# Windows PowerShell
$env:ANTHROPIC_API_KEY="..."
# သို့မဟုတ်
$env:GEMINI_API_KEY="..."
python movie_recap.py movie.mp4
```

Studio page ထဲမှာလည်း key ရိုက်ထည့်လို့ရပါတယ်။ Key ကို file ထဲ သိမ်းမထားပါ။

Model ပြောင်းချင်ရင်: `RECAP_MODEL`, `GEMINI_MODEL`, `GEMINI_TTS_MODEL` environment variables သုံးပါ။

## Output

- `projects/<id>/` — analysis cache, frame sheets, script.json, TTS cache, out/
- `recaps/<title>/` — final videos, thumbnail.jpg, subtitles.srt, metadata, rights.json, sync_report.json
- `logos/`, `music/`, `voices/` — ကိုယ်ပိုင် logo/music/voice file တွေ ထည့်ထားနိုင်ပါတယ်

## မှတ်ချက်

- ကိုယ်ပိုင်တဲ့၊ ဒါမှမဟုတ် ခွင့်ပြုချက်/licence ရှိတဲ့ footage ကိုပဲ သုံးပါ။ Rights အချက်အလက်ကို project မှာ ဖြည့်ထားပါ။
- မူရင်းအသံကို default အနေနဲ့ mute လုပ်ထားပါတယ် (English dialogue မဝင်အောင်)။ Duck/keep ရွေးလို့လည်း ရပါတယ်။
- မြန်မာ edge-tts အသံစစ်က Thiha နဲ့ Nilar ၂ ခုပဲ ရှိပါတယ်။ Preset တွေက အဲဒီ ၂ ခုကို rate/pitch ပြောင်းထားတာပါ။
