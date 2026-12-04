"""Texterkennung mit der in Windows eingebauten OCR (Windows.Media.Ocr).

Läuft komplett lokal, braucht kein Modell und keinen Download. Liefert Zeilen mit Wörtern und deren
Rahmen in Pixeln des übergebenen Bildes.
"""
from __future__ import annotations

import asyncio

import numpy as np

_ENGINES: dict[str, object] = {}


def available() -> bool:
    try:
        return _engine("de-DE") is not None or _engine("en-US") is not None
    except Exception:  # noqa: BLE001 – fehlende Pakete oder kein Windows
        return False


def _engine(lang: str):
    if lang not in _ENGINES:
        # torch MUSS vor den WinRT-Bibliotheken geladen sein, sonst schlägt sein späterer Import im selben
        # Prozess fehl (WinError 1114 in c10.dll) – z. B. wenn danach transkribiert wird
        from .common import init_gpu

        init_gpu()
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine

        _ENGINES[lang] = OcrEngine.try_create_from_language(Language(lang))
    return _ENGINES[lang]


def _bitmap(bgr: np.ndarray):
    import cv2
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage.streams import DataWriter

    bgra = cv2.cvtColor(bgr, cv2.COLOR_BGR2BGRA)
    w = DataWriter()
    w.write_bytes(bgra.tobytes())
    return SoftwareBitmap.create_copy_from_buffer(w.detach_buffer(), BitmapPixelFormat.BGRA8,
                                                  bgra.shape[1], bgra.shape[0])


async def _read(engine, bgr: np.ndarray) -> list[dict]:
    res = await engine.recognize_async(_bitmap(bgr))
    lines = []
    for line in res.lines:
        words = []
        for wd in line.words:
            r = wd.bounding_rect
            words.append({"text": wd.text, "x": float(r.x), "y": float(r.y), "w": float(r.width), "h": float(r.height)})
        if words:
            x0 = min(w["x"] for w in words)
            y0 = min(w["y"] for w in words)
            x1 = max(w["x"] + w["w"] for w in words)
            y1 = max(w["y"] + w["h"] for w in words)
            lines.append({"text": line.text, "words": words, "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0})
    return lines


def read_many(images: list[np.ndarray], lang: str = "de-DE") -> list[list[dict]]:
    """Mehrere Bilder (BGR) in einem Durchgang lesen; je Bild eine Liste von Zeilen."""
    engine = _engine(lang) or _engine("en-US")
    if engine is None:
        raise RuntimeError("Windows-Texterkennung nicht verfügbar (Sprachpaket Deutsch oder Englisch fehlt).")

    async def run() -> list[list[dict]]:
        return [await _read(engine, img) for img in images]

    return asyncio.run(run())


def read(image: np.ndarray, lang: str = "de-DE") -> list[dict]:
    return read_many([image], lang)[0]
