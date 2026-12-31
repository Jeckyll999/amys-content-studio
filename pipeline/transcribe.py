"""Schritt 1+2: Audio aus dem Rohvideo ziehen und mit Parakeet transkribieren.

Ergebnis: transcript.json mit Wörtern {i, text, start, end, conf, filler} in Rohvideo-Zeit
und transcript.txt (nummeriert) zum Durchsehen von Versprechern.
"""
from __future__ import annotations

import re
import wave
from pathlib import Path

import numpy as np

from .common import Project, ffmpeg, ffprobe, init_gpu, write_json, read_json

PARAKEET = "nemo-parakeet-tdt-0.6b-v3"  # mehrsprachig (25 europ. Sprachen inkl. Deutsch)
TOKEN_STEP = 0.08                        # Parakeet gibt alle 80 ms einen Zeitstempel aus

# Füllwörter (Deutsch + Englisch). Parakeet lässt viele davon ohnehin weg, sie landen dann in Lücken.
FILLERS = {"äh", "ähm", "äähm", "öhm", "öh", "hm", "hmm", "mhm", "ehm", "em",
           "uh", "um", "uhm", "erm", "er", "ah"}


def norm(word: str) -> str:
    return re.sub(r"[^\wäöüß']", "", word.lower())


def ingest(video: Path, name: str) -> Project:
    """Projektordner anlegen, Rohvideo vermessen, 16-kHz-Mono-WAV erzeugen."""
    video = Path(video).resolve()
    proj = Project(name)
    proj.dir.mkdir(parents=True, exist_ok=True)
    info = ffprobe(video)
    write_json(proj.source, {"path": str(video), **info})
    if info.get("has_audio"):
        ffmpeg("-i", video, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", proj.audio)
    else:  # Video ohne Tonspur: Stille in voller Länge, geschnitten wird im Bilderstreifen
        ffmpeg("-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", f"{info['duration']:.3f}", "-c:a", "pcm_s16le", proj.audio)
    print(f"  Rohvideo: {info['width']}x{info['height']} @ {info['fps']:.2f} fps, {info['duration']:.1f} s")
    return proj


def load_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    return data, sr


def energy_db(audio: np.ndarray, sr: int, hop: float = 0.01) -> np.ndarray:
    """Lautstärkekurve in dBFS, ein Wert pro 10 ms."""
    h = int(sr * hop)
    n = len(audio) // h
    frames = audio[: n * h].reshape(n, h)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    return 20 * np.log10(rms + 1e-9)


def speech_threshold(db: np.ndarray) -> float:
    noise = np.percentile(db, 10)
    loud = np.percentile(db, 95)
    return float(max(noise + 10, loud - 32))


def _tokens_to_words(segments) -> list[dict]:
    words = []
    for seg in segments:
        cur = None
        for k, (tok, ts) in enumerate(zip(seg.tokens, seg.timestamps)):
            t = seg.start + ts
            lp = seg.logprobs[k] if seg.logprobs else None
            is_punct = not re.search(r"\w", tok)
            if tok.startswith(" ") or cur is None:
                if not tok.strip():
                    continue
                if is_punct and cur is not None:  # " ," o.ä. -> an vorheriges Wort hängen
                    cur["text"] += tok.strip()
                    continue
                if cur:
                    words.append(cur)
                cur = {"text": tok.strip(), "start": t, "_last": t, "_lps": [lp], "_seg_end": seg.end}
            else:
                cur["text"] += tok
                if not is_punct:  # Satzzeichen kommen oft erst nach der Pause -> nicht fürs Wortende zählen
                    cur["_last"] = t
                    cur["_lps"].append(lp)
        if cur:
            words.append(cur)
    return words


def _refine(words: list[dict], db: np.ndarray, thr: float, duration: float, hop: float = 0.01) -> None:
    """Wortgrenzen anhand der Lautstärke nachschärfen (Parakeet liefert nur Startzeiten der Wortteile)."""
    loud = db > thr
    n = len(loud)
    for i, w in enumerate(words):
        prev_end = words[i - 1]["end"] if i else 0.0
        nxt = words[i + 1]["start"] if i + 1 < len(words) else duration
        # Ende: ab letztem Wortteil vorwärts, bis 60 ms am Stück leise
        k = int(w["_last"] / hop)
        limit = min(int(nxt / hop), int((w["_last"] + 0.9) / hop), n)
        quiet_run, end_k = 0, None
        while k < limit:
            if loud[k]:
                quiet_run = 0
            else:
                quiet_run += 1
                if quiet_run >= 6:
                    end_k = k - 5
                    break
            k += 1
        end = end_k * hop if end_k is not None else min(nxt, limit * hop)
        w["end"] = round(min(max(end, w["_last"] + 0.06), nxt, duration), 3)
        # Anfang: bis zu 150 ms zurück, solange noch Sprache zu hören ist
        k = int(w["start"] / hop)
        lo = max(int(prev_end / hop), int((w["start"] - 0.15) / hop), 0)
        while k - 1 >= lo and k - 1 < n and loud[k - 1]:
            k -= 1
        w["start"] = round(max(k * hop, prev_end), 3)


_MODELS: dict = {}


def _load_model(model_name: str = PARAKEET):
    if model_name not in _MODELS:
        init_gpu()
        import onnx_asr
        import onnxruntime

        onnxruntime.set_default_logger_severity(3)  # nur Fehler, keine Performance-Hinweise
        _MODELS[model_name] = onnx_asr.load_model(model_name, providers=["CUDAExecutionProvider", "CPUExecutionProvider"])
    return _MODELS[model_name]


def loud_gaps(proj: Project, min_len: float = 0.35, min_share: float = 0.3, hop: float = 0.01) -> list[dict]:
    """Lücken zwischen erkannten Wörtern, in denen trotzdem Ton ist – dort hat die Erkennung vielleicht Wörter
    verschluckt (oder es ist Lachen, Atmen, ein langes „ähm“). after = Index des Worts davor (-1 = Anfang)."""
    words = read_json(proj.transcript)["words"]
    audio, sr = load_wav(proj.audio)
    db = energy_db(audio, sr, hop)
    thr = speech_threshold(db)
    duration = len(audio) / sr
    bounds = [(-1, 0.0, words[0]["start"] if words else duration)]
    bounds += [(a["i"], a["end"], b["start"]) for a, b in zip(words, words[1:])]
    if words:
        bounds.append((words[-1]["i"], words[-1]["end"], duration))
    out = []
    for after, t0, t1 in bounds:
        if t1 - t0 < min_len:
            continue
        seg = db[int(t0 / hop):int(t1 / hop)]
        share = float((seg > thr).mean()) if len(seg) else 0.0
        if share >= min_share:
            out.append({"after": after, "start": round(t0, 2), "end": round(t1, 2), "share": round(share, 2)})
    return out


def listen(proj: Project, t0: float, t1: float) -> list[dict]:
    """Ausschnitt einzeln (ohne Sprachabschnitt-Erkennung) nachhören: Wörter mit Zeiten im Rohvideo."""
    import tempfile
    from types import SimpleNamespace

    audio, sr = load_wav(proj.audio)
    t0, t1 = max(0.0, t0), min(len(audio) / sr, t1)
    seg = (audio[int(t0 * sr):int(t1 * sr)] * 32767).astype(np.int16)
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "ausschnitt.wav"
        with wave.open(str(p), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(seg.tobytes())
        r = _load_model().with_timestamps().recognize(str(p))
    res = SimpleNamespace(start=t0, end=t1, tokens=r.tokens or [], timestamps=r.timestamps or [],
                          logprobs=getattr(r, "logprobs", None))
    words = _tokens_to_words([res])
    for k, w in enumerate(words):
        nxt = words[k + 1]["start"] if k + 1 < len(words) else t1
        w["end"] = round(min(nxt, w["_last"] + 0.35, t1), 3)
        w["start"] = round(w["start"], 3)
        lps = [x for x in w["_lps"] if x is not None]
        w["conf"] = round(float(np.exp(np.mean(lps))), 3) if lps else None
    return [{k: w[k] for k in ("text", "start", "end", "conf")} for w in words]


def transcribe(proj: Project, model_name: str = PARAKEET) -> dict:
    audio, sr = load_wav(proj.audio)
    if len(audio) and float(np.abs(audio).max()) > 1e-3:
        model = _load_model(model_name)
        import onnx_asr

        vad = onnx_asr.load_vad("silero")
        segments = list(model.with_vad(vad, min_silence_duration_ms=300, speech_pad_ms=60)
                        .with_timestamps().recognize(str(proj.audio)))
    else:
        segments = []  # keine Tonspur oder nur Stille
    duration = len(audio) / sr
    db = energy_db(audio, sr)
    thr = speech_threshold(db)

    words = _tokens_to_words(segments)
    _refine(words, db, thr, duration)
    out_words = []
    for i, w in enumerate(words):
        lps = [x for x in w["_lps"] if x is not None]
        out_words.append({
            "i": i,
            "text": w["text"],
            "start": w["start"],
            "end": w["end"],
            "conf": round(float(np.exp(np.mean(lps))), 3) if lps else None,
            "filler": norm(w["text"]) in FILLERS,
        })
    data = {
        "model": model_name,
        "duration": round(duration, 3),
        "speech_threshold_db": round(thr, 1),
        "segments": [{"start": round(s.start, 3), "end": round(s.end, 3), "text": s.text} for s in segments],
        "words": out_words,
    }
    write_json(proj.transcript, data)
    write_transcript_txt(proj, data)
    print(f"  {len(out_words)} Wörter in {len(segments)} Sprachabschnitten erkannt")
    return data


def write_transcript_txt(proj: Project, data: dict) -> None:
    """Satzweise, jedes Wort mit Index: Grundlage, um Versprecher in review.json zu markieren."""
    lines, cur = [], []
    for w in data["words"]:
        cur.append(f"[{w['i']}]{w['text']}")
        if re.search(r"[.!?]$", w["text"]) or len(cur) >= 18:
            lines.append(f"{data['words'][w['i'] - len(cur) + 1]['start']:7.2f}s  " + " ".join(cur))
            cur = []
    if cur:
        lines.append(f"{data['words'][-len(cur)]['start']:7.2f}s  " + " ".join(cur))
    proj.transcript_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")


def auto_review(proj: Project) -> dict:
    """Vorsichtige Heuristik für Neuanfänge ("ich habe – ich habe gestern"): nur direkt wiederholte
    Wortfolgen ab 2 Wörtern. Bewusste Wiederholungen ("vielleicht im Job, vielleicht in der ...")
    bleiben erhalten. Feinere Prüfung macht Claude beim Lesen von transcript.txt."""
    words = read_json(proj.transcript)["words"]
    toks = [norm(w["text"]) for w in words]
    drops, i = [], 0
    while i < len(toks):
        hit = None
        for n in (4, 3, 2):
            for j in range(i + n, min(i + n + 2, len(toks) - n + 1)):
                # Satzzeichen zwischen den Wiederholungen = bewusste Aufzählung, kein Neuanfang
                punct = any(re.search(r"[,.;:!?]$", w["text"]) for w in words[i:j])
                if toks[i:i + n] == toks[j:j + n] and all(toks[i:i + n]) and not punct:
                    hit = (i, j - 1)
                    break
            if hit:
                break
        if hit:
            drops.append({"from": hit[0], "to": hit[1], "reason": "Neuanfang (automatisch erkannt)",
                          "text": " ".join(w["text"] for w in words[hit[0]:hit[1] + 1])})
            i = hit[1] + 1
        else:
            i += 1
    review = {"drop": drops, "source": "auto"}
    # kaum Sprache (stummes Video, Musik, ein paar Zurufe): nichts als „Pause“ wegwerfen, alles bleibt erst einmal drin
    total = read_json(proj.transcript)["duration"]
    if words and sum(w["end"] - w["start"] for w in words) < 0.12 * total:
        review["holds"] = [[0.0, round(total, 3)]]
        print("  Kaum gesprochener Text – das Video bleibt ganz, geschnitten wird nach Zeit")
    write_json(proj.review, review)
    return review
