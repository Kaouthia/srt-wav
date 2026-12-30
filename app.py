import os
import io
import json
import math
import zipfile
import tempfile
import re
import time
import wave
import uuid
import threading
import traceback
import subprocess
from pathlib import Path
from functools import lru_cache
from html import unescape
import numpy as np
from flask import Flask, request, jsonify, render_template, send_file, send_from_directory
import pronunciations

ROOT = Path(__file__).resolve().parent
VERSION = os.environ.get("APP_VERSION", "dev")
VERSION_LABEL = "dev" if VERSION == "dev" else f"v{VERSION}"
OUT = Path(os.environ.get("OUTPUT_DIR", "/output"))
SR = 24000
VOICES = [
    "bf_emma", "bf_alice", "bf_isabella", "bf_lily",
    "bm_daniel", "bm_fable", "bm_george", "bm_lewis",
    "af_heart", "af_alloy", "af_aoede", "af_bella", "af_jessica",
    "af_kore", "af_nicole", "af_nova", "af_river", "af_sarah", "af_sky",
    "am_adam", "am_echo", "am_eric", "am_fenrir", "am_liam",
    "am_michael", "am_onyx", "am_puck", "am_santa"
]
PRESETS = OUT / "presets"
preset_lock = threading.Lock()
MAX_PRESETS = 500
app = Flask(__name__, template_folder=str(ROOT))
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024 * 1024
app.config["PRONUNCIATIONS_FILE"] = OUT / "pronunciations.json"
app.register_blueprint(pronunciations.bp)
lock = threading.Lock()
jobs = {}
pipelines = {}
active = None

def stamp(s):
    h, m, sec, ms = map(int, re.split(r"[:,.]", s))
    return ((h * 60 + m) * 60 + sec) * SR + ms * SR // 1000

def parse_srt(raw):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            text = raw.decode("utf-16")
        else:
            text = raw.decode("cp1252")
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    ts = r"\d{1,3}:\d{2}:\d{2}[,.]\d{3}"
    patt = re.compile(r"^(?:\s*\d+\s*\n)?(" + ts + r")\s*-->\s*(" + ts + r")[^\n]*\n", re.M)
    matches = list(patt.finditer(text))
    if not matches:
        raise ValueError("No valid SRT timestamps found.")
    cues = []
    for i, m in enumerate(matches):
        start, end = stamp(m[1]), stamp(m[2])
        if end <= start:
            raise ValueError(f"Cue {i+1} has an invalid duration.")
        body = text[m.end():matches[i+1].start() if i+1 < len(matches) else len(text)]
        body = unescape(re.sub(r"<[^>]*>", "", body))
        body = re.sub(r"\s+", " ", body).strip()
        cues.append((start, end, body))
    if max(c[1] for c in cues) > SR * 6 * 3600:
        raise ValueError("Maximum timeline length is six hours.")
    return sorted(cues, key=lambda c: c[0])

def tempo_filter(rate):
    parts = []
    while rate > 2:
        parts.append("atempo=2")
        rate /= 2
    parts.append(f"atempo={rate:.8f}")
    return ",".join(parts)

def fit_clip(audio, target):
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if not len(audio):
        raise ValueError("The engine returned empty speech.")
    if len(audio) <= target:
        return audio, 1.0
    ratio = len(audio) / target
    for safety in (1.02, 1.06, 1.15, 1.3):
        rate = ratio * safety
        proc = subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error",
             "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "pipe:0",
             "-af", tempo_filter(rate), "-f", "f32le", "pipe:1"],
            input=audio.tobytes(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            check=True, timeout=120)
        sped = np.frombuffer(proc.stdout, dtype=np.float32)
        if 0 < len(sped) <= target:
            return sped, rate
    raise ValueError("Speech could not fit this very short subtitle slot.")

def render(cues, synth, report, cancelled):
    timeline = np.zeros(max(c[1] for c in cues), dtype=np.float32)
    sped_count = 0
    max_rate = 1.0
    t0 = time.monotonic()
    for i, (start, end, text) in enumerate(cues):
        if cancelled():
            raise InterruptedError("Cancelled")
        report(i, len(cues), None, f"Generating cue {i+1} of {len(cues)}")
        if text:
            clip, rate = fit_clip(synth(text), end-start)
            if cancelled():
                raise InterruptedError("Cancelled")
            timeline[start:start+len(clip)] += clip
            sped_count += rate > 1
            max_rate = max(max_rate, rate)
        elapsed = time.monotonic() - t0
        report(i+1, len(cues), elapsed/(i+1)*(len(cues)-i-1), f"Completed cue {i+1} of {len(cues)}")
    peak = float(np.max(np.abs(timeline)))
    if peak > 0.98:
        timeline *= 0.98 / peak
    return timeline, sped_count, max_rate

def write_wav(path, audio):
    with wave.open(str(path) if isinstance(path, (str, Path)) else path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())

def get_pipeline(voice):
    import torch
    from kokoro import KPipeline
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is unavailable. Check Docker Desktop WSL2 GPU support.")
    lang = voice[0]
    if lang not in pipelines:
        pipelines[lang] = KPipeline(lang_code=lang, device="cuda")
    return pipelines[lang]

def voice_settings(data):
    first = data.get("voice", "bf_emma")
    second = data.get("voice2", "bf_isabella")
    if first not in VOICES or second not in VOICES:
        raise ValueError("Choose valid Kokoro voices.")
    try:
        blend = float(data.get("blend", 0))
        speed = float(data.get("speed", 1))
    except (TypeError, ValueError):
        raise ValueError("Invalid blend or speed.")
    if not math.isfinite(blend) or not 0 <= blend <= 100 or not blend.is_integer():
        raise ValueError("Blend must be a whole percentage from 0 to 100.")
    if not math.isfinite(speed) or not 0.5 <= speed <= 1.5:
        raise ValueError("Speed must be between 0.50 and 1.50.")
    return dict(voice=first, voice2=second, blend=int(blend), speed=round(speed, 2))

def get_voice(settings):
    first, second, blend = settings["voice"], settings["voice2"], settings["blend"]
    if blend == 0 or first == second:
        return get_pipeline(first), first
    if blend == 100:
        return get_pipeline(second), second
    pipe = get_pipeline(first)
    a = pipe.load_voice(first).cpu()
    b = pipe.load_voice(second).cpu()
    weight = blend / 100
    return pipe, a * (1 - weight) + b * weight

def encode_m4a(wav, m4a):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-i", str(wav), "-c:a", "aac", "-b:a", "128k",
                    "-movflags", "+faststart", "-f", "mp4", str(m4a)],
                   check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.PIPE, timeout=600)

def worker(jid, items, settings, preview_text, rules):
    global active
    job = jobs[jid]
    def update(**kw):
        with lock:
            job.update(kw)
    def mark(index, **kw):
        with lock:
            job["files"][index].update(kw)
    def cancelled():
        return job["cancel"].is_set()
    try:
        pronounce = pronunciations.make_pronouncer(rules)
        update(status="running", message="Loading Kokoro (first use may download model files)")
        pipe, voice = get_voice(settings)
        if cancelled():
            raise InterruptedError("Cancelled")
        def synth(text):
            chunks = []
            for _, _, audio in pipe(pronounce(text), voice=voice, speed=settings["speed"]):
                if cancelled():
                    raise InterruptedError("Cancelled")
                if audio is not None:
                    chunks.append(audio.detach().cpu().numpy())
            if not chunks:
                raise ValueError("Kokoro returned no audio for: " + text[:80])
            return np.concatenate(chunks)
        update(message="Generating speech")
        if preview_text is not None:
            audio = synth(preview_text)
            if cancelled():
                raise InterruptedError("Cancelled")
            wav = io.BytesIO()
            write_wav(wav, audio)
            update(status="done", audio_bytes=wav.getvalue(), waveform=peaks_from_wave(io.BytesIO(wav.getvalue())), done=1, eta=0, message="Preview ready.")
            return
        folder = OUT / jid
        folder.mkdir(parents=True, exist_ok=True)
        processed = 0
        total = job["total"]
        started = time.monotonic()
        for index, item in enumerate(items):
            if cancelled():
                raise InterruptedError("Cancelled")
            cues = item["cues"]
            if cues is None:
                continue
            stem = item["stem"]
            mark(index, status="running", done=0, total=len(cues))
            update(current=index)
            prefix = f"File {index+1}/{len(items)}: {item['name']}"
            wav = folder / (stem + ".wav")
            m4a = folder / (stem + ".m4a")
            temp_wav = folder / (stem + ".wav.tmp")
            temp_m4a = folder / (stem + ".m4a.tmp")
            def report(done, count, eta, message):
                n = processed + done
                with lock:
                    job["files"][index]["done"] = done
                    job.update(done=n, eta=(time.monotonic()-started)/n*(total-n) if n else None,
                               message=f"{prefix} · {message}")
            try:
                audio, sped, maximum = render(cues, synth, report, cancelled)
                if cancelled():
                    raise InterruptedError("Cancelled")
                write_wav(temp_wav, audio)
                temp_wav.replace(wav)
                mark(index, wav=wav.name, sped=sped, max_rate=maximum)
                mark(index, status="encoding")
                update(message=f"{prefix} · Encoding M4A")
                encode_m4a(wav, temp_m4a)
                temp_m4a.replace(m4a)
                mark(index, m4a=m4a.name, status="done", done=len(cues))
            except InterruptedError:
                mark(index, status="cancelled")
                raise
            except Exception as e:
                traceback.print_exc()
                detail = "M4A encoding failed; WAV retained." if wav.is_file() else str(e)
                mark(index, status="error", error=detail)
            finally:
                temp_wav.unlink(missing_ok=True)
                temp_m4a.unlink(missing_ok=True)
            processed += len(cues)
            update(done=processed)
            if cancelled():
                raise InterruptedError("Cancelled")
        good = sum(f["status"] == "done" for f in job["files"])
        failed = len(items) - good
        update(status="done" if not failed else ("partial" if any(f.get("wav") for f in job["files"]) else "error"),
               eta=0, message=f"Finished. {good}/{len(items)} files generated." + (f" {failed} failed; see details below." if failed else ""))
    except InterruptedError:
        update(status="cancelled", eta=None, message="Cancelled. Completed files have been kept.")
    except Exception as e:
        traceback.print_exc()
        update(status="error", eta=None, message=str(e))
    finally:
        with lock:
            for f in job.get("files", []):
                if f["status"] in ("queued", "running", "encoding"):
                    f["status"] = "cancelled" if cancelled() else "error"
                    f["error"] = "Not processed."
            job["elapsed"] = time.monotonic() - job.pop("started")
            active = None

@app.get("/")
def home():
    return render_template("index.html", version=VERSION_LABEL)

@app.get("/assets/<name>")
def asset(name):
    if name not in ("audio-ui.js", "audio-ui.css", "pronunciations.js"):
        return jsonify(error="Not found."), 404
    return send_from_directory(ROOT, name)

def safe_stem(name, used):
    stem = re.sub(r"[^A-Za-z0-9_.-]", "_", Path(name).stem).strip(".")[:100] or "narration"
    if re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", stem.split(".")[0]):
        stem = "_" + stem
    base, n = stem, 2
    while stem.casefold() in used:
        stem = f"{base}_{n}"
        n += 1
    used.add(stem.casefold())
    return stem

@app.post("/jobs")
def submit():
    files = request.files.getlist("srt")
    if not files or len(files) > 200:
        return jsonify(error="Choose between 1 and 200 SRT files."), 400
    try:
        settings = voice_settings(request.form)
    except ValueError as e:
        return jsonify(error=str(e)), 400
    items, used = [], set()
    for f in files:
        name = (f.filename or "narration.srt").replace("\\", "/").rsplit("/", 1)[-1]
        stem = safe_stem(name, used)
        try:
            if not name.lower().endswith(".srt"):
                raise ValueError("Only SRT files are supported.")
            cues = parse_srt(f.read())
            items.append(dict(name=name, stem=stem, cues=cues))
        except (ValueError, UnicodeError) as e:
            items.append(dict(name=name, stem=stem, cues=None, error=str(e)))
    if not any(i["cues"] for i in items):
        return jsonify(error="No valid SRT files. " + items[0].get("error", "")), 400
    return start_job(items, settings)

@app.post("/preview")
def preview():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Invalid preview request."), 400
    try:
        settings = voice_settings(data)
        if "pronunciation" in data:
            rule = pronunciations.validate_rule(data["pronunciation"])
            return start_job([], settings, preview_text=rule["written"], rules=[rule])
    except ValueError as e:
        return jsonify(error=str(e)), 400
    text = data.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > 1500:
        return jsonify(error="Enter between 1 and 1500 characters of preview text."), 400
    return start_job([], settings, preview_text=text.strip())

def start_job(items, settings, preview_text=None, rules=None):
    global active
    # Hold a consistent snapshot for all cues in this batch.
    if rules is None:
        try:
            rules = pronunciations.snapshot()
        except (ValueError, OSError):
            return jsonify(error="Could not read the pronunciation dictionary. Check pronunciations.json."), 500
    with lock:
        if active:
            return jsonify(error="A generation job is already running."), 409
        if preview_text is not None:
            for k in [k for k, v in jobs.items() if v.get("preview")]:
                jobs.pop(k)
        jid = uuid.uuid4().hex
        files = [dict(name=i["name"], status="queued" if i["cues"] is not None else "error",
                      error=i.get("error"), wav=None, m4a=None, done=0, total=len(i["cues"] or [])) for i in items]
        jobs[jid] = dict(status="queued", done=0, total=1 if preview_text is not None else sum(len(i["cues"] or []) for i in items),
                         files=files, current=None, eta=None, message="Starting", cancel=threading.Event(),
                         started=time.monotonic(), preview=preview_text is not None)
        active = jid
    threading.Thread(target=worker, args=(jid,items,settings,preview_text,rules), daemon=True).start()
    return jsonify(id=jid)

@app.get("/jobs/<jid>")
def status(jid):
    with lock:
        j = jobs.get(jid)
        if not j:
            return jsonify(error="Unknown job"), 404
        result = {k:v for k,v in j.items() if k not in ("cancel","started","audio_bytes")}
        result["files"] = [dict(f) for f in j["files"]]
        if active == jid and result["status"] in ("done", "partial", "error", "cancelled"):
            result["status"] = "running"
        if "started" in j:
            result["elapsed"] = time.monotonic() - j["started"]
    # A restored batch may have lost some or all of its downloads.
    if result["status"] in ("done", "partial", "error", "cancelled"):
        for item in result["files"]:
            if not (item["wav"] or item["m4a"]):
                continue
            for fmt in ("wav", "m4a"):
                if item[fmt] and output_file(jid, item[fmt]) is None:
                    item[fmt] = None
            if not (item["wav"] or item["m4a"]):
                item["deleted"] = True
    return jsonify(result)

@app.post("/jobs/<jid>/cancel")
def cancel(jid):
    with lock:
        j = jobs.get(jid)
        if not j:
            return jsonify(error="Unknown job"), 404
        j["cancel"].set()
    return jsonify(ok=True)

@app.get("/jobs/<jid>/wav")
def download(jid):
    with lock:
        j = jobs.get(jid)
        audio_bytes = j.get("audio_bytes") if j else None
    if audio_bytes:
        return send_file(io.BytesIO(audio_bytes), mimetype="audio/wav",
                         as_attachment=request.args.get("download") == "1",
                         download_name="voice-preview.wav")
    return jsonify(error="Preview not ready"), 404

# Only generated WAV/M4A files in UUID-named output directories are accessible.
# Presets and arbitrary host files are deliberately excluded.
file_lock = threading.Lock()

def output_file(jid, name):
    if not re.fullmatch(r"[0-9a-f]{32}", jid) or not re.fullmatch(r"[A-Za-z0-9_.-]+\.(?:wav|m4a)", name):
        return None
    folder = OUT / jid
    path = folder / name
    if folder.is_symlink() or path.is_symlink() or not path.is_file():
        return None
    return path

def output_entries(jid=None):
    folders = [OUT / jid] if jid else list(OUT.glob("*"))
    entries = []
    for folder in folders:
        if not re.fullmatch(r"[0-9a-f]{32}", folder.name) or folder.is_symlink() or not folder.is_dir():
            continue
        for path in folder.iterdir():
            p = output_file(folder.name, path.name)
            if p is None:
                continue
            try:
                st = p.stat()
            except FileNotFoundError:
                continue
            entries.append(dict(job=folder.name, name=p.name, size=st.st_size, modified=st.st_mtime))
    return sorted(entries, key=lambda x: (-x["modified"], x["name"].casefold()))

@app.get("/files")
def files_page():
    return render_template("files.html", version=VERSION_LABEL)

@app.get("/api/files")
def list_files():
    with file_lock:
        entries = output_entries()
    with lock:
        running_job = active
    for entry in entries:
        entry["busy"] = entry["job"] == running_job
    return jsonify(entries)

@app.get("/api/files/<jid>/<name>")
def serve_output(jid, name):
    with file_lock:
        path = output_file(jid, name)
        if path is None:
            return jsonify(error="File not found."), 404
        return send_file(path, mimetype="audio/wav" if path.suffix == ".wav" else "audio/mp4",
                         as_attachment=request.args.get("download") == "1", download_name=path.name)

# Real, duration-aligned peaks. WAVs are read in small chunks; M4As are
# decoded at a reduced rate only for analysis. Cache keys include file metadata.
PEAK_COUNT = 128
peak_slots = threading.BoundedSemaphore(3)

def peaks_from_wave(source):
    with wave.open(source, "rb") as w:
        count, rate = w.getnframes(), w.getframerate()
        if w.getsampwidth() != 2:
            raise ValueError("Unsupported sample format.")
        peaks = []
        for i in range(PEAK_COUNT):
            target = (i + 1) * count // PEAK_COUNT
            left = target - w.tell()
            peak = 0
            while left > 0:
                raw = w.readframes(min(left, 65536))
                if not raw:
                    break
                samples = np.frombuffer(raw, dtype="<i2").astype(np.int32)
                peak = max(peak, int(np.max(np.abs(samples))))
                left -= len(raw) // (2 * w.getnchannels())
            peaks.append(round(peak / 32768, 4))
        return dict(duration=count / rate, peaks=peaks)

@lru_cache(maxsize=512)
def waveform_cached(path, mtime_ns, size):
    if path.endswith(".wav"):
        return peaks_from_wave(path)
    # Decode to a temporary WAV, avoiding a whole audio file in memory.
    # FFmpeg supplies the actual decoded duration from its WAV header.
    with tempfile.TemporaryDirectory() as temp:
        decoded = Path(temp) / "waveform.wav"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-i", path, "-vn", "-ac", "1", "-ar", "8000",
                        "-c:a", "pcm_s16le", str(decoded)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180)
        return peaks_from_wave(str(decoded))

@app.get("/api/waveform/<jid>/<name>")
def waveform(jid, name):
    path = output_file(jid, name)
    if path is None:
        return jsonify(error="File not found."), 404
    try:
        with peak_slots:
            st = path.stat()
            return jsonify(waveform_cached(str(path), st.st_mtime_ns, st.st_size))
    except (OSError, ValueError, wave.Error, subprocess.SubprocessError):
        return jsonify(error="Waveform unavailable."), 422

@app.post("/api/files/delete")
def delete_outputs():
    data = request.get_json(silent=True)
    selected = data.get("files") if isinstance(data, dict) else None
    if not isinstance(selected, list) or not 1 <= len(selected) <= 5000:
        return jsonify(error="Choose files to delete."), 400
    if any(not isinstance(f, dict) or not isinstance(f.get("job"), str) or not isinstance(f.get("name"), str) for f in selected):
        return jsonify(error="Invalid file selection."), 400
    deleted, skipped = 0, 0
    with file_lock:
        with lock:
            running_job = active
        for f in selected:
            p = output_file(f["job"], f["name"])
            if p is None or f["job"] == running_job:
                skipped += 1
                continue
            try:
                p.unlink()
                deleted += 1
                try:
                    p.parent.rmdir()
                except OSError:
                    pass
            except OSError:
                skipped += 1
    return jsonify(deleted=deleted, skipped=skipped)

@app.get("/jobs/<jid>/zip/<kind>")
def batch_zip(jid, kind):
    if not re.fullmatch(r"[0-9a-f]{32}", jid) or kind not in ("wav", "m4a", "both"):
        return jsonify(error="Invalid batch or format."), 400
    with lock:
        if active == jid:
            return jsonify(error="Wait for the batch to finish."), 409
    with file_lock:
        entries = [f for f in output_entries(jid) if kind == "both" or f["name"].endswith("." + kind)]
        if not entries:
            return jsonify(error="No matching files."), 404
        tmp = tempfile.TemporaryFile(mode="w+b")
        try:
            with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as z:
                for f in entries:
                    path = output_file(jid, f["name"])
                    if path is not None:
                        z.write(path, arcname=f["name"])
            tmp.seek(0)
            response = send_file(tmp, mimetype="application/zip", as_attachment=True,
                                 download_name=f"narration-{kind}-{jid[:8]}.zip")
            return response
        except Exception:
            tmp.close()
            raise

def validate_preset(data):
    if not isinstance(data, dict) or data.get("version", 1) != 1:
        raise ValueError("Unsupported preset format.")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
        raise ValueError("Preset name must be between 1 and 80 characters.")
    if any(k not in data for k in ("voice", "voice2", "blend", "speed")):
        raise ValueError("Preset is missing voice settings.")
    return dict(version=1, name=name.strip(), **voice_settings(data))

def read_presets():
    result = []
    for path in sorted(PRESETS.glob("*.json")):
        try:
            data = validate_preset(json.loads(path.read_text(encoding="utf-8")))
            result.append(dict(id=path.stem, **data))
        except (ValueError, OSError):
            continue
    return sorted(result, key=lambda p: p["name"].casefold())

def save_preset(data, pid):
    PRESETS.mkdir(parents=True, exist_ok=True)
    path = PRESETS / (pid + ".json")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return dict(id=pid, **data)

@app.get("/voices")
def voices():
    return jsonify(VOICES)

@app.get("/presets")
def list_presets():
    with preset_lock:
        return jsonify(read_presets())

@app.post("/presets")
def create_preset():
    try:
        data = validate_preset(request.get_json(silent=True))
        with preset_lock:
            existing = read_presets()
            match = next((p for p in existing if p["name"].casefold() == data["name"].casefold()), None)
            if match:
                return jsonify(error="A preset with that name exists. Use Update or choose another name."), 409
            if len(existing) >= MAX_PRESETS:
                raise ValueError("Preset limit reached.")
            return jsonify(save_preset(data, uuid.uuid4().hex)), 201
    except ValueError as e:
        return jsonify(error=str(e)), 400

@app.put("/presets/<pid>")
def update_preset(pid):
    if not re.fullmatch(r"[0-9a-f]{32}", pid):
        return jsonify(error="Invalid preset ID."), 400
    try:
        data = validate_preset(request.get_json(silent=True))
        with preset_lock:
            existing = read_presets()
            if not any(p["id"] == pid for p in existing):
                return jsonify(error="Preset not found."), 404
            if any(p["id"] != pid and p["name"].casefold() == data["name"].casefold() for p in existing):
                return jsonify(error="Another preset already has that name."), 409
            return jsonify(save_preset(data, pid))
    except ValueError as e:
        return jsonify(error=str(e)), 400

@app.delete("/presets/<pid>")
def delete_preset(pid):
    if not re.fullmatch(r"[0-9a-f]{32}", pid):
        return jsonify(error="Invalid preset ID."), 400
    with preset_lock:
        path = PRESETS / (pid + ".json")
        if not path.is_file():
            return jsonify(error="Preset not found."), 404
        path.unlink()
    return jsonify(ok=True)

@app.get("/presets/export")
def export_presets():
    with preset_lock:
        presets = read_presets()
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as z:
        used = set()
        for p in presets:
            base = re.sub(r"[^A-Za-z0-9_-]", "_", p["name"]).strip("_")[:80] or "preset"
            if re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", base):
                base = "preset_" + base
            filename = base + ".json"
            n = 2
            while filename.casefold() in used:
                filename = f"{base}_{n}.json"
                n += 1
            used.add(filename.casefold())
            z.writestr(filename, json.dumps({k:v for k,v in p.items() if k != "id"}, ensure_ascii=False, indent=2) + "\n")
    output.seek(0)
    return send_file(output, mimetype="application/zip", as_attachment=True, download_name="kokoro-voice-presets.zip")

@app.post("/presets/import")
def import_presets():
    files = request.files.getlist("presets")
    if not files:
        return jsonify(error="Choose a preset ZIP or JSON file."), 400
    incoming = []
    def add(raw):
        if len(raw) > 16384 or len(incoming) >= MAX_PRESETS:
            raise ValueError("Preset import is too large.")
        incoming.append(validate_preset(json.loads(raw.decode("utf-8-sig"))))
    try:
        for f in files:
            raw = f.read()
            if f.filename.lower().endswith(".zip"):
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    entries = [i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith(".json")]
                    if len(entries) > MAX_PRESETS or not entries:
                        raise ValueError("ZIP must contain 1–500 preset JSON files.")
                    for entry in entries:
                        if entry.file_size > 16384:
                            raise ValueError("Preset JSON is too large.")
                        with z.open(entry) as stream:
                            add(stream.read(16385))
            elif f.filename.lower().endswith(".json"):
                add(raw)
            else:
                raise ValueError("Only ZIP and JSON files are supported.")
        with preset_lock:
            existing = read_presets()
            names = {p["name"].casefold() for p in existing}
            added, skipped = 0, 0
            todo = []
            for p in incoming:
                if p["name"].casefold() in names:
                    skipped += 1
                else:
                    names.add(p["name"].casefold())
                    todo.append(p)
            if len(existing) + len(todo) > MAX_PRESETS:
                raise ValueError("Preset limit reached.")
            for p in todo:
                save_preset(p, uuid.uuid4().hex)
                added += 1
        return jsonify(imported=added, skipped=skipped)
    except (ValueError, UnicodeError, OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
        return jsonify(error="Import failed: " + str(e)), 400

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    app.run(host="0.0.0.0", port=7860, threaded=True, debug=False)
