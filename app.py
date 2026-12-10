"""AI Master Content & Growth Planner — Live Trend Researcher + AI Brain + India & Global Schedule + Dark Gold UI + Auto Backup Tunnels."""
import os, gc, re, csv, glob, shutil, traceback, subprocess, datetime, time, xml.etree.ElementTree as ET
import warnings
warnings.filterwarnings("ignore")

os.environ["HF_HUB_DISABLE_XET"] = "1"
os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "0"
os.environ.pop("HF_TOKEN", None)
os.environ.pop("HUGGING_FACE_HUB_TOKEN", None)

_HUB_BASE = "/kaggle/working/AI_Studio_Master_Hub" if os.path.isdir("/kaggle/working") else os.path.abspath("AI_Studio_Master_Hub")
os.environ["HF_HOME"] = os.path.join(_HUB_BASE, "99_model_cache")
os.makedirs(os.environ["HF_HOME"], exist_ok=True)

import requests
import gradio as gr

try:
    import torch
except Exception:
    torch = None

HUB = _HUB_BASE
SUBFOLDERS = {
    "scripts": "01_scripts",
    "captions": "06_captions_hashtags",
    "exports": "07_final_exports",
    "cache": "99_model_cache",
}
for _f in SUBFOLDERS.values():
    os.makedirs(os.path.join(HUB, _f), exist_ok=True)

def _ts():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

def _err():
    return f"❌ Error Details:\n{traceback.format_exc()}"

# ------------------------------------------------------------------ Google Drive Live Sync
DRIVE = {"gauth": None, "drive": None, "root_id": None, "ids": {}}
SECRETS_PATH = "/kaggle/working/client_secrets.json" if os.path.isdir("/kaggle/working") else "client_secrets.json"

def _find_secrets():
    if os.path.exists(SECRETS_PATH):
        return SECRETS_PATH
    for p in glob.glob("/kaggle/input/**/client_secrets*.json", recursive=True):
        shutil.copy(p, SECRETS_PATH)
        return SECRETS_PATH
    return None

def drive_status():
    return "✅ Google Drive Sync: LIVE CONNECTED (AI_Studio_Master_Hub)" if DRIVE["drive"] else "⚪ Google Drive Sync: Optional (Connect to auto-save plans & load cached AI Brain)"

def drive_step1(upload):
    try:
        from pydrive2.auth import GoogleAuth
        if upload is not None:
            shutil.copy(upload if isinstance(upload, str) else upload.name, SECRETS_PATH)
        path = _find_secrets()
        if not path:
            return "❌ Upload client_secrets.json (or attach it as a Kaggle input) first."
        gauth = GoogleAuth(settings={
            "client_config_backend": "file", "client_config_file": path,
            "oauth_scope": ["https://www.googleapis.com/auth/drive"],
            "get_refresh_token": True,
        })
        gauth.GetFlow()
        gauth.flow.redirect_uri = "urn:ietf:wg:oauth:2.0:oob"
        url = gauth.GetAuthUrl()
        DRIVE["gauth"] = gauth
        return f"🔗 [Click here to sign in with Google]({url})\n\nCopy the verification code and paste it in Step 2.\n\n`{url}`"
    except Exception:
        return _err()

def _get_or_create(drive, title, parent=None):
    q = f"title='{title}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
    q += f" and '{parent}' in parents" if parent else " and 'root' in parents"
    found = drive.ListFile({"q": q}).GetList()
    if found:
        return found[0]["id"]
    meta = {"title": title, "mimeType": "application/vnd.google-apps.folder"}
    if parent:
        meta["parents"] = [{"id": parent}]
    f = drive.CreateFile(meta); f.Upload()
    return f["id"]

def drive_step2(code):
    try:
        from pydrive2.drive import GoogleDrive
        if DRIVE["gauth"] is None:
            return "❌ Run Step 1 first.", drive_status()
        DRIVE["gauth"].Auth((code or "").strip())
        drive = GoogleDrive(DRIVE["gauth"])
        root = _get_or_create(drive, "AI_Studio_Master_Hub")
        DRIVE.update(drive=drive, root_id=root, ids={k: _get_or_create(drive, v, root) for k, v in SUBFOLDERS.items()})
        return "✅ Connected! All plans, trend reports & scripts will auto-sync to Drive.", drive_status()
    except Exception:
        return _err(), drive_status()

def save_and_sync(local_path, subfolder_key):
    dest_dir = os.path.join(HUB, SUBFOLDERS[subfolder_key])
    if os.path.dirname(os.path.abspath(local_path)) != os.path.abspath(dest_dir):
        dest = os.path.join(dest_dir, os.path.basename(local_path))
        shutil.copy(local_path, dest); local_path = dest
    note = "💾 Saved locally"
    if DRIVE["drive"]:
        try:
            f = DRIVE["drive"].CreateFile({"title": os.path.basename(local_path), "parents": [{"id": DRIVE["ids"][subfolder_key]}]})
            f.SetContentFile(local_path); f.Upload()
            note += " + ☁️ synced to Drive"
        except Exception as e:
            note += f" (Drive note: {e})"
    return local_path, f"{note}: {local_path}"

# ------------------------------------------------------------------ Optional Local AI Brain (GPU)
_LLM_CACHE = {}

def _run_local_brain(prompt_text, model_id="Qwen/Qwen2.5-7B-Instruct", max_tokens=700):
    if torch is None or not torch.cuda.is_available():
        return None
    try:
        from transformers import AutoTokenizer, AutoModelForCausalLM
        if model_id not in _LLM_CACHE:
            _LLM_CACHE.clear(); gc.collect(); torch.cuda.empty_cache()
            tok = AutoTokenizer.from_pretrained(model_id, token=None)
            mod = AutoModelForCausalLM.from_pretrained(model_id, torch_dtype=torch.float16, device_map="auto", token=None)
            _LLM_CACHE[model_id] = (tok, mod)
        tok, mod = _LLM_CACHE[model_id]
        msgs = [{"role": "user", "content": prompt_text}]
        txt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        inp = tok([txt], return_tensors="pt").to(mod.device)
        with torch.no_grad():
            out = mod.generate(**inp, max_new_tokens=max_tokens, do_sample=True, temperature=0.85, top_p=0.9)
        return tok.decode(out[0][inp.input_ids.shape[1]:], skip_special_tokens=True).strip()
    except Exception:
        return None

# ------------------------------------------------------------------ Live Trending Topic Researcher
def fetch_live_trends(region_code="IN", niche_query="Instagram Reels India trending"):
    results = []
    # 1. Google Trends Daily RSS
    try:
        rss_url = f"https://trends.google.com/trending/rss?geo={region_code}"
        r = requests.get(rss_url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code == 200 and "<item>" in r.text:
            root = ET.fromstring(r.text)
            items = root.findall(".//item")[:10]
            results.append(f"🔥 LIVE GOOGLE TRENDS ({region_code}):")
            for idx, it in enumerate(items, 1):
                title = (it.findtext("title") or "").strip()
                traffic = (it.findtext("{https://trends.google.com/trending/rss}approx_traffic") or "").strip()
                results.append(f"  {idx}. {title} {f'({traffic})' if traffic else ''}")
    except Exception:
        pass

    # 2. Google News RSS for Niche Trends
    try:
        q = requests.utils.quote((niche_query or "trending").strip())
        gl = "IN" if region_code == "IN" else "US"
        ceid = f"{gl}:en"
        news_url = f"https://news.google.com/rss/search?q={q}&hl=en-{gl}&gl={gl}&ceid={ceid}"
        r2 = requests.get(news_url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        if r2.status_code == 200 and "<item>" in r2.text:
            root2 = ET.fromstring(r2.text)
            items2 = root2.findall(".//item")[:8]
            results.append(f"\n📰 LIVE NICHE & TOPIC BUZZ ('{niche_query}'):")
            for idx, it in enumerate(items2, 1):
                title = (it.findtext("title") or "").strip()
                results.append(f"  {idx}. {title}")
    except Exception:
        pass

    if not results:
        return "⚠️ Live feed fetch nahi ho paya (check Kaggle Internet = ON). Niche curated ideas Tab 2 mein ready hain."
    return "\n".join(results)

# ------------------------------------------------------------------ Humanize & Channel Profiles
def humanize_spoken_text(raw_text, add_pauses=True):
    txt = re.sub(r"\s+", " ", (raw_text or "").strip())
    if not txt:
        return ""
    if add_pauses:
        txt = re.sub(r"([.!?])\s+", r"\1 ... ", txt)
        for cue in ["dekho", "suniyega", "asli baat", "honestly", "actually", "sacchai yeh hai", "sabse badi baat", "ek minute", "yaar", "listen"]:
            txt = re.sub(rf"\b({re.escape(cue)})\b", r"\1...", txt, flags=re.I)
        txt = re.sub(r"\.{4,}", "...", txt)
    return txt.strip()

CHANNEL_PROFILES = {
    "YouTube Ch 1: Indian Kids Moral Stories (Hindi/Hinglish)": {
        "audience": "Indian Kids (4–12 yrs) & Parents",
        "best_time_ist": "11:00 AM & 4:30 PM IST",
        "format": "3–6 min 2D Storybook Video + 45s Shorts",
        "ideas": ["Chalak Lomdi aur Digital Gaon", "Gareeb Kisan ka Jadui Beej", "Jhoot Bolne Wala Robot", "Do Doston ki Pariksha"],
        "improvement": "Pehle 5 second mein visual problem dikhayein. Moral ko lecture ki tarah mat bolein—character ke actions se bachon ko khud lesson feel karayein.",
        "voice_tip": "hi-IN-SwaraNeural (Speed: -4%, Pitch: +2Hz) ya Bark hi_speaker_4",
    },
    "YouTube Ch 2: Fun Cartoons & Visual Comedy (India + Global)": {
        "audience": "India + Global (All Ages)",
        "best_time_ist": "4:00 PM IST (India) | 9:30 PM IST (Global)",
        "format": "30–50s Loopable Shorts & 2–3 min Skits",
        "ideas": ["Aloo aur Pyaaz ki Kitchen Ladai", "Lazy Cat vs Morning Alarm Clock", "Exam Hall mein Dost ka Ishara", "Gym ka Pehla Din"],
        "improvement": "Dialogue kam aur visual expressions + Sound Effects (SFX) zyada rakhein taaki bina language barrier ke global audience bhi dekhe.",
        "voice_tip": "hi-IN-MadhurNeural / Bark hi_speaker_6 + Studio 01 SFX",
    },
    "YouTube Ch 3: Short Dramas & Micro-Stories (Hindi + English Dub)": {
        "audience": "India (18–40 yrs) + Global English",
        "best_time_ist": "5:00 PM IST (India) | 9:30 PM IST (Global)",
        "format": "60s–3 min High-Twist Micro-Dramas",
        "ideas": ["Delivery Boy ka Gira Hua Wallet", "Interview mein Boss ka Asli Roop", "Train mein Anjaan Musafir", "Shaadi ke Din Purana Raaz"],
        "improvement": "Har 15 second mein ek micro-twist ya emotional shift rakhein. Soft piano BGM (0.15 vol) aur 3-word yellow subtitles lagayein.",
        "voice_tip": "hi-IN-MadhurNeural (Speed: -3%, Pitch: -2Hz) ya Bark hi_speaker_5",
    },
    "Instagram & Facebook: AI Influencer (Alina Kapoor — Lifestyle/UGC)": {
        "audience": "Indian Youth & Metro/Tier-2 Audience",
        "best_time_ist": "7:00 PM – 8:30 PM IST",
        "format": "9:16 Reels (30–45s) + 4:5 Carousels",
        "ideas": ["Budget vs Luxury Outfit Hack", "3 Skincare Mistakes", "Late-Night Real Talk", "Honest Café / Daily Routine Vlog"],
        "improvement": "Plastic AI look se bachein—candid selfie angles, natural window daylight, aur relatable Hinglish voice use karein.",
        "voice_tip": "Alina Fixed Voice: Bark hi_speaker_4 / hi_speaker_9 ya hi-IN-SwaraNeural (Speed: 0.95)",
    },
    "Global Shorts / TikTok / Pinterest (US, UK, UAE — High RPM)": {
        "audience": "Global English Audience",
        "best_time_ist": "9:30 PM – 11:30 PM IST",
        "format": "30–50s Fast-Paced Storytelling / Facts / Drama",
        "ideas": ["The Quiet Delivery Driver Who Returned $10,000", "3 Psychological Tricks", "Why Old Architecture Lasts 1000 Years"],
        "improvement": "Pehle 2 seconds mein curiosity gap banayein. English narration crisp rakhein, aur Pinterest/TikTok par bhi cross-post karein.",
        "voice_tip": "en-IN-NeerjaNeural / en-US-AriaNeural / en-US-GuyNeural (Speed: -1%)",
    },
}

def research_and_plan_ui(region_code, niche_query, channel_name, use_ai_brain, llm_model_id):
    try:
        trends = fetch_live_trends("IN" if "India" in region_code else "US", niche_query)
        prof = CHANNEL_PROFILES[channel_name]
        ai_notes = ""
        if use_ai_brain:
            prompt = (
                f"You are a viral content strategist. Based on these live trends:\n{trends[:1500]}\n\n"
                f"Suggest 3 specific video ideas for '{channel_name}' with a 3-second hook and a short humanized voiceover script."
            )
            ai_out = _run_local_brain(prompt, model_id=llm_model_id, max_tokens=600)
            ai_notes = ai_out if ai_out else "ℹ️ GPU/Model not loaded — using fast smart blueprint below."
        else:
            ai_notes = (
                f"💡 SMART STRATEGY FOR {channel_name}:\n"
                f"• Top Trending Angle: Combine '{niche_query}' with a relatable human twist.\n"
                f"• Improvement Rule: {prof['improvement']}\n"
                f"• Voice Tip: {prof['voice_tip']}"
            )
        out_txt = os.path.join(HUB, SUBFOLDERS["scripts"], f"trend_research_{_ts()}.txt")
        with open(out_txt, "w", encoding="utf-8") as f:
            f.write(trends + "\n\n" + ai_notes)
        saved_p, note = save_and_sync(out_txt, "scripts")
        return trends, ai_notes, saved_p, f"🔍 Live Trend Research Complete! {note}"
    except Exception:
        return "", "", None, _err()

def generate_master_calendar(days_count, start_date_str, include_global, focus_channels):
    try:
        days = max(7, min(30, int(days_count or 7)))
        try:
            start_dt = datetime.date.fromisoformat((start_date_str or "").strip())
        except Exception:
            start_dt = datetime.date.today()
        channels = focus_channels or list(CHANNEL_PROFILES.keys())
        csv_path = os.path.join(HUB, SUBFOLDERS["captions"], f"master_planner_{days}d_{_ts()}.csv")
        rows_md = ["| Day | Date | India Slot (IST) | Global Slot (IST) | Topic / Action |", "| :--- | :--- | :--- | :--- | :--- |"]
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Day", "Date", "Channel", "India Time (IST)", "Global Time (IST)", "Topic Idea", "Format & Goal"])
            for d in range(days):
                cur_dt = (start_dt + datetime.timedelta(days=d)).isoformat()
                ch = channels[d % len(channels)]
                prof = CHANNEL_PROFILES[ch]
                idea = prof["ideas"][d % len(prof["ideas"])]
                india_t = prof["best_time_ist"].split("|")[0].strip()
                global_t = "9:30 PM IST (US/UK Peak)" if include_global else "—"
                writer.writerow([f"Day {d+1}", cur_dt, ch, india_t, global_t, idea, prof["format"]])
                if d < 14:
                    rows_md.append(f"| Day {d+1} | {cur_dt} | {ch.split(':')[0]} ({india_t}) | {global_t} | {idea} |")
        saved_csv, note = save_and_sync(csv_path, "captions")
        return "\n".join(rows_md), saved_csv, f"📅 {days}-Day Master Schedule Ready! {note}"
    except Exception:
        return "", None, _err()

def generate_channel_blueprint(channel_name, custom_topic, custom_angle, tone_style):
    try:
        prof = CHANNEL_PROFILES[channel_name]
        topic = (custom_topic or "").strip() or prof["ideas"][0]
        angle = (custom_angle or "").strip() or "Emotional, relatable & high-retention storytelling"
        is_english = "Global" in channel_name
        if is_english:
            raw_vo = f"Listen... most people walk right past a moment like this without noticing. In today's story about {topic}, everything looked normal at first. But one small decision changed the entire outcome. What would you have done?"
            hook = f"Wait until you see what happens with {topic}..."
        else:
            raw_vo = f"Dekho... aksar hum chhoti si baat ko nazarandaz kar dete hain. Aaj ki kahani '{topic}' mein bhi shuruat bilkul normal thi... par ek chhote se faisle ne poora khel badal diya. Asli baat yeh hai ki {angle.lower()} hi sabse zyada dil ko chhooti hai. Aapka is par kya kehna hai, comment mein zaroor batana!"
            hook = f"Ruko! '{topic}' ka yeh sach 90% log nahi jaante..."
        vo_script = humanize_spoken_text(raw_vo, add_pauses=True)
        blueprint = f"""🎯 CHANNEL: {channel_name}
👥 AUDIENCE: {prof['audience']} | ⏰ BEST TIME: {prof['best_time_ist']}
🎬 FORMAT: {prof['format']} | 🎭 TONE: {tone_style}
🔥 HOOK: "{hook}"
🔬 IMPROVEMENT: {prof['improvement']}
🎙️ VOICE: {prof['voice_tip']}
🎨 VISUAL PROMPT: {topic}, {angle}, candid real-life natural lighting, 35mm lens"""
        out_txt = os.path.join(HUB, SUBFOLDERS["scripts"], f"plan_{_ts()}.txt")
        with open(out_txt, "w", encoding="utf-8") as f:
            f.write(blueprint + "\n\n[HUMANIZED VOICEOVER SCRIPT]\n" + vo_script)
        saved_p, note = save_and_sync(out_txt, "scripts")
        return blueprint, vo_script, saved_p, f"✅ Blueprint & Humanized Script Ready! {note}"
    except Exception:
        return "", "", None, _err()

def generate_influencer_plan(persona_name, ref_image, outfit_and_loc, content_pillar, hook_idea):
    try:
        name = (persona_name or "").strip() or "Alina Kapoor"
        outfit = (outfit_and_loc or "").strip() or "casual pastel kurti in a sunlit modern Indian café"
        hook = (hook_idea or "").strip() or "Yaar sach bataun toh yeh ek chhoti si habit aapka poora din badal sakti hai..."
        vo_raw = f"{hook} Dekho, jab main {content_pillar.lower()} ke baare mein sochti hoon, toh sabse badi galti log yeh karte hain ki woh bas trends copy karte hain. Apne hisaab se simple aur real rakho... wahi sabse zyada attractive lagta hai."
        vo_script = humanize_spoken_text(vo_raw, add_pauses=True)
        plan = f"""💃 AI INFLUENCER: {name} | 📌 PILLAR: {content_pillar}
🎨 VISUAL PROMPT: {name}, {outfit}, candid smartphone selfie, natural window daylight, authentic skin pores, 35mm lens
🎙️ FIXED VOICE: Bark MIT hi_speaker_4 / hi-IN-SwaraNeural (Speed: 0.95, Pitch: -1Hz)
📱 HASHTAGS: #{"".join(name.split())} #ModernIndianLifestyle #RelatableReels #HindiReels"""
        out_txt = os.path.join(HUB, SUBFOLDERS["scripts"], f"influencer_plan_{_ts()}.txt")
        with open(out_txt, "w", encoding="utf-8") as f:
            f.write(plan + "\n\n[HUMANIZED VOICEOVER SCRIPT]\n" + vo_script)
        saved_p, note = save_and_sync(out_txt, "scripts")
        return plan, vo_script, saved_p, f"💃 Influencer Plan Ready! {note}"
    except Exception:
        return "", "", None, _err()

# ------------------------------------------------------------------ Dark Gold UI & 3-Layer Auto Backup Tunnel
CSS = """
:root, .dark, body, html, gradio-app, .gradio-container, .main, .wrap, .contain {
  --body-background-fill:#090b10 !important; --background-fill-primary:#111622 !important;
  --background-fill-secondary:#111622 !important; --block-background-fill:#111622 !important;
  --block-border-color:#243049 !important; --input-background-fill:#182030 !important;
  --input-border-color:#2d3b59 !important; --body-text-color:#f8fafc !important;
  --block-label-text-color:#fbbf24 !important; --block-title-text-color:#fbbf24 !important;
  --button-primary-background-fill:#f59e0b !important; --button-primary-text-color:#000000 !important;
  --button-secondary-background-fill:#182030 !important; --button-secondary-text-color:#f8fafc !important;
  background-color:#090b10 !important; color:#f8fafc !important;
}
.gradio-container .block, .gradio-container .form, .gradio-container .panel { background:#111622 !important; border-color:#243049 !important; }
.gradio-container input, .gradio-container textarea, .gradio-container select { background:#182030 !important; color:#f8fafc !important; border-color:#2d3b59 !important; }
.gradio-container label span { color:#fbbf24 !important; font-weight:600 !important; }
.gradio-container button.primary { background:#f59e0b !important; color:#000000 !important; font-weight:700 !important; }
.gradio-container .tab-nav button.selected { background:#182030 !important; color:#fbbf24 !important; border-bottom:2px solid #f59e0b !important; }
.gradio-container input[type="checkbox"] { appearance: auto !important; accent-color:#f59e0b !important; width:18px !important; height:18px !important; }
#hdr h1 { color:#fbbf24 !important; margin:0; }
"""

def _studio_theme():
    return gr.themes.Base(primary_hue="amber", neutral_hue="slate").set(
        body_background_fill="#090b10", body_background_fill_dark="#090b10",
        background_fill_primary="#111622", background_fill_primary_dark="#111622",
        block_background_fill="#111622", block_background_fill_dark="#111622",
        input_background_fill="#182030", input_background_fill_dark="#182030",
        body_text_color="#f8fafc", body_text_color_dark="#f8fafc",
        block_label_text_color="#fbbf24", block_label_text_color_dark="#fbbf24",
        button_primary_background_fill="#f59e0b", button_primary_background_fill_dark="#f59e0b",
        button_primary_text_color="#000000", button_primary_text_color_dark="#000000",
    )

def build_ui():
    import inspect
    kw = {"title": "AI Master Content & Growth Planner (Live Trend Brain)"}
    bp = inspect.signature(gr.Blocks.__init__).parameters
    if "theme" in bp: kw["theme"] = _studio_theme()
    if "css" in bp: kw["css"] = CSS
    with gr.Blocks(**kw) as demo:
        gr.HTML(f"<style>{CSS}</style><script>document.documentElement.classList.add('dark');document.body.classList.add('dark');</script>")
        with gr.Row(elem_id="hdr"):
            gr.Markdown("# 🧠📅 AI Master Content & Growth Planner (Live Trend Brain)\nLive Trending Topic Research • Optional Local AI Brain • India + Global Schedule • Humanized Voiceover Scripts.")
        banner = gr.Textbox(value=drive_status(), show_label=False, interactive=False)

        with gr.Accordion("☁️ Google Drive Sync (AI_Studio_Master_Hub)", open=False):
            with gr.Row():
                secrets = gr.File(label="client_secrets.json", file_types=[".json"], height=85)
                with gr.Column():
                    s1 = gr.Button("Step 1: Generate Google Sign-In Link", variant="primary")
                    link = gr.Markdown()
            with gr.Row():
                code = gr.Textbox(label="Step 2: Paste Verification Code", scale=2)
                s2 = gr.Button("Connect Drive Hub", variant="primary", scale=1)
            dmsg = gr.Textbox(label="Drive status", interactive=False)
            s1.click(drive_step1, secrets, link)
            s2.click(drive_step2, code, [dmsg, banner])

        with gr.Tabs():
            with gr.Tab("🔍 1. Live Trend Researcher & AI Brain"):
                with gr.Row():
                    tr_region = gr.Dropdown(["India (IN)", "Global / US (US)"], value="India (IN)", label="Target Market")
                    tr_query = gr.Textbox(label="Niche / Topic to Research", value="Instagram Reels India trending", placeholder="e.g. Indian kids moral stories, AI fashion, short drama...")
                    tr_ch = gr.Dropdown(list(CHANNEL_PROFILES.keys()), value=list(CHANNEL_PROFILES.keys())[0], label="Target Channel")
                with gr.Row():
                    tr_use_llm = gr.Checkbox(value=False, label="🧠 Use Local AI Brain LLM (Requires GPU T4 x2)")
                    tr_llm_id = gr.Dropdown(["Qwen/Qwen2.5-7B-Instruct", "NousResearch/Hermes-3-Llama-3.1-8B"], value="Qwen/Qwen2.5-7B-Instruct", label="AI Brain Model")
                    tr_btn = gr.Button("🔍 Research Live Trends & Build Ideas", variant="primary")
                with gr.Row():
                    tr_out = gr.Textbox(label="Live Google Trends & Niche Buzz", lines=13)
                    tr_ai_out = gr.Textbox(label="AI Brain Strategy & Ideas", lines=13)
                with gr.Row():
                    tr_file = gr.File(label="Saved Trend Report .TXT")
                    tr_msg = gr.Textbox(label="Status", interactive=False)
                tr_btn.click(research_and_plan_ui, [tr_region, tr_query, tr_ch, tr_use_llm, tr_llm_id], [tr_out, tr_ai_out, tr_file, tr_msg])

            with gr.Tab("📅 2. Master Weekly & Global Planner"):
                with gr.Row():
                    cal_days = gr.Slider(7, 30, value=7, step=7, label="Schedule Days")
                    cal_start = gr.Textbox(label="Start Date (YYYY-MM-DD)", value=datetime.date.today().isoformat())
                    cal_global = gr.Checkbox(value=True, label="Include Global Earning Slots (US/UK/UAE)")
                cal_channels = gr.CheckboxGroup(choices=list(CHANNEL_PROFILES.keys()), value=list(CHANNEL_PROFILES.keys()), label="Select Active Channels")
                cal_btn = gr.Button("📅 Generate Master Schedule (.CSV)", variant="primary")
                cal_md = gr.Markdown()
                with gr.Row():
                    cal_csv = gr.File(label="Download Master Schedule (.CSV)")
                    cal_msg = gr.Textbox(label="Status", interactive=False)
                cal_btn.click(generate_master_calendar, [cal_days, cal_start, cal_global, cal_channels], [cal_md, cal_csv, cal_msg])

            with gr.Tab("🎬 3. Channel Script & Blueprint"):
                ch_sel = gr.Dropdown(list(CHANNEL_PROFILES.keys()), value=list(CHANNEL_PROFILES.keys())[0], label="Select Channel")
                with gr.Row():
                    ch_topic = gr.Textbox(label="Topic / Story Idea", placeholder="e.g. Gareeb Delivery Boy ka Wallet...")
                    ch_angle = gr.Textbox(label="Custom Angle / Twist")
                    ch_tone = gr.Dropdown(["Emotional & Relatable", "High-Tension Suspense", "Fun & Energetic", "Bold & Candid"], value="Emotional & Relatable", label="Tone")
                ch_btn = gr.Button("🎬 Generate Plan + Humanized Voiceover Script", variant="primary")
                with gr.Row():
                    ch_plan_out = gr.Textbox(label="Channel Blueprint & Improvement Tips", lines=12)
                    ch_vo_out = gr.Textbox(label="Humanized Voiceover Script", lines=12)
                with gr.Row():
                    ch_file = gr.File(label="Saved Plan .TXT")
                    ch_msg = gr.Textbox(label="Status", interactive=False)
                ch_btn.click(generate_channel_blueprint, [ch_sel, ch_topic, ch_angle, ch_tone], [ch_plan_out, ch_vo_out, ch_file, ch_msg])

            with gr.Tab("💃 4. AI Influencer & Image-to-Plan"):
                with gr.Row():
                    inf_img = gr.Image(label="Upload AI Influencer Image (Optional)", type="filepath")
                    with gr.Column():
                        inf_name = gr.Textbox(label="Influencer Name", value="Alina Kapoor")
                        inf_pillar = gr.Dropdown(["Modern Indian Fashion & Budget Styling", "Skincare & Beauty Tips", "Candid Lifestyle & Relatable Talk", "Honest Product / Café UGC"], value="Modern Indian Fashion & Budget Styling", label="Content Pillar")
                        inf_outfit = gr.Textbox(label="Outfit & Location", placeholder="e.g. Pastel kurti in a sunlit Indore café...")
                        inf_hook = gr.Textbox(label="Custom Opening Hook (Optional)")
                inf_btn = gr.Button("💃 Generate Influencer Plan + Voiceover", variant="primary")
                with gr.Row():
                    inf_plan_out = gr.Textbox(label="Visual Prompt, Fixed Voice Settings & IG/FB Copy", lines=12)
                    inf_vo_out = gr.Textbox(label="Humanized Hinglish Voiceover Script", lines=12)
                with gr.Row():
                    inf_file = gr.File(label="Saved Pack .TXT")
                    inf_msg = gr.Textbox(label="Status", interactive=False)
                inf_btn.click(generate_influencer_plan, [inf_name, inf_img, inf_outfit, inf_pillar, inf_hook], [inf_plan_out, inf_vo_out, inf_file, inf_msg])

    return demo

_ACTIVE_TUNNELS = []

def _show_new_tab_banner(url, label="Backup New-Tab Link"):
    print(f"\n====================================================", flush=True)
    print(f"🚀 MASTER PLANNER LINK ({label}): {url}", flush=True)
    print(f"====================================================\n", flush=True)
    try:
        from IPython.display import display, HTML
        display(HTML(
            f'<div style="margin:12px 0;padding:16px;background:#111622;border:2px solid #f59e0b;border-radius:12px;font-family:sans-serif;">'
            f'<div style="color:#fbbf24;font-size:15px;font-weight:700;margin-bottom:6px;">🚀 AI Master Planner Ready ({label}):</div>'
            f'<a href="{url}" target="_blank" rel="noopener" style="display:inline-block;padding:10px 18px;background:#f59e0b;color:#000000;font-weight:800;font-size:16px;border-radius:8px;text-decoration:none;">👉 Click Here to Open Master Planner</a>'
            f'<div style="margin-top:8px;color:#38bdf8;font-size:13px;word-break:break-all;">{url}</div>'
            f'</div>'
        ))
    except Exception:
        pass

def _read_proc_for_url(proc, pattern, timeout_sec=22):
    import select
    deadline = time.time() + timeout_sec
    buf = ""
    while time.time() < deadline:
        if proc.poll() is not None: break
        rlist, _, _ = select.select([proc.stdout], [], [], 0.3)
        if rlist:
            chunk = os.read(proc.stdout.fileno(), 4096).decode("utf-8", errors="ignore")
            if chunk:
                buf += chunk
                m = re.search(pattern, buf)
                if m: return m.group(0)
    return None

def _start_public_tunnel(port=7860):
    try:
        cf_bin = shutil.which("cloudflared")
        if not cf_bin:
            cf_path = "/kaggle/working/cloudflared" if os.path.isdir("/kaggle/working") else os.path.abspath("cloudflared")
            if not os.path.exists(cf_path) or os.path.getsize(cf_path) < 1000000:
                subprocess.run(["curl", "-sL", "-o", cf_path, "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"], timeout=60, check=False)
            if os.path.exists(cf_path) and os.path.getsize(cf_path) > 1000000:
                os.chmod(cf_path, 0o755); cf_bin = cf_path
        if cf_bin:
            proc = subprocess.Popen([cf_bin, "tunnel", "--protocol", "http2", "--edge-ip-version", "4", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            url = _read_proc_for_url(proc, r"https://[a-zA-Z0-9-]+\.trycloudflare\.com", timeout_sec=25)
            if url: _ACTIVE_TUNNELS.append(proc); _show_new_tab_banner(url, "Cloudflare Tunnel"); return url
            proc.terminate()
    except Exception: pass
    try:
        proc = subprocess.Popen(["ssh", "-o", "StrictHostKeyChecking=no", "-o", "ServerAliveInterval=30", "-R", f"80:127.0.0.1:{port}", "nokey@localhost.run"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        url = _read_proc_for_url(proc, r"https://(?!admin\.)[a-zA-Z0-9-]+\.(?:lhr\.life|localhost\.run)", timeout_sec=20)
        if url: _ACTIVE_TUNNELS.append(proc); _show_new_tab_banner(url, "Localhost.run Tunnel"); return url
        proc.terminate()
    except Exception: pass
    try:
        proc = subprocess.Popen(["ssh", "-p", "443", "-o", "StrictHostKeyChecking=no", "-o", "ServerAliveInterval=30", "-R", f"0:127.0.0.1:{port}", "a.pinggy.io"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        url = _read_proc_for_url(proc, r"https://[a-zA-Z0-9-]+\.a\.free\.pinggy\.link", timeout_sec=20)
        if url: _ACTIVE_TUNNELS.append(proc); _show_new_tab_banner(url, "Pinggy Tunnel"); return url
        proc.terminate()
    except Exception: pass
    return None

def launch_planner(share=True, debug=False, port=7860):
    import inspect
    demo = build_ui()
    lp = inspect.signature(demo.launch).parameters
    kw = {}
    if "theme" in lp: kw["theme"] = _studio_theme()
    if "css" in lp: kw["css"] = CSS
    res = None
    try:
        res = demo.launch(share=share, debug=debug, server_name="0.0.0.0", server_port=port, prevent_thread_lock=True, **kw)
    except Exception:
        res = demo.launch(share=False, debug=debug, server_name="0.0.0.0", server_port=port, prevent_thread_lock=True, **kw)
    share_url = getattr(demo, "share_url", None) or (res[2] if isinstance(res, tuple) and len(res) >= 3 else None)
    if share_url: _show_new_tab_banner(share_url, "Gradio Live")
    else: _start_public_tunnel(port=port)
    return res

if __name__ == "__main__":
    launch_planner(share=True, debug=False, port=7860)
