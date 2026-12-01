from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone

import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="Rilis Pers Backend")

origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "https://15srocates-cmd.github.io").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
DEEPSEEK_URL = "https://api.deepseek.com/v1/chat/completions"

RAW_URLS = {
    "dpp-pks": "https://raw.githubusercontent.com/15srocates-cmd/berita-dpp-pks/main/docs/data.json",
    "sukabumi": "https://raw.githubusercontent.com/15srocates-cmd/news-agent/main/docs/data.json",
}

NADA_DESC = {
    "mendukung": "mendukung dan positif terhadap isu yang dibahas",
    "netral": "informatif dan tidak memihak, menyajikan fakta",
    "kontra": "menolak atau mengkritik isu yang dibahas",
    "kritis": "analitis dan kritis, menyoroti kelemahan atau risiko",
    "apresiatif": "mengapresiasi dan berterima kasih atas hal positif",
}


class GenRequest(BaseModel):
    topik: str = ""
    nada: str = "netral"
    sumber: str = "semua"
    hari: int = 7
    artikel: list[str] = []


def muat_artikel(sumber: str, hari: int, links: list[str]) -> list[dict]:
    keys = ["dpp-pks", "sukabumi"] if sumber == "semua" else [sumber]
    batas = datetime.now(timezone.utc) - timedelta(days=hari)
    hasil = []
    seen = set()
    for k in keys:
        try:
            r = requests.get(RAW_URLS[k], timeout=30)
            r.raise_for_status()
            data = r.json()
        except Exception:  # noqa: BLE001
            continue
        for a in data:
            if not isinstance(a, dict):
                continue
            sent = a.get("sent")
            if sent:
                try:
                    dt = datetime.fromisoformat(sent.replace("Z", "+00:00"))
                except ValueError:
                    dt = None
                if dt is not None and dt < batas:
                    continue
            key = a.get("link") or a.get("title")
            if key in seen:
                continue
            seen.add(key)
            hasil.append(a)

    if links:
        linkset = set(links)
        hasil = [a for a in hasil if a.get("link") in linkset]

    if not links and (topik := ""):
        pass

    return hasil


def filter_topik(artikel: list[dict], topik: str) -> list[dict]:
    if not topik.strip():
        return artikel
    kata = [w for w in topik.lower().split() if len(w) > 2]
    if not kata:
        return artikel
    cocok = [a for a in artikel if any(k in f"{a.get('title','')} {a.get('summary','')}".lower() for k in kata)]
    return cocok if cocok else artikel


def buat_prompt(topik: str, nada: str, artikel: list[dict]) -> tuple[str, str]:
    nada_desc = NADA_DESC.get(nada, nada)
    tanggal = datetime.now(timezone.utc).astimezone().strftime("%d %B %Y")
    daftar = []
    for i, a in enumerate(artikel[:12], 1):
        daftar.append(f"{i}. {a.get('title','')} ({a.get('source','')})\n   {(a.get('summary') or '')[:180]}")
    berita = "\n".join(daftar) if daftar else "(tidak ada berita acuan)"

    sistem = (
        "Kamu adalah juru bicara resmi DPD PKS Kota Sukabumi (Partai Keadilan Sejahtera). "
        "Tugasmu menulis rilis pers resmi dalam Bahasa Indonesia yang formal, sopan, dan terstruktur. "
        f"Nada rilis: {nada_desc}. "
        "Jangan mengarang fakta di luar berita acuan yang diberikan. "
        "Format keluaran HARUS Markdown dengan struktur:\n"
        "# [Judul rilis pers]\n\n"
        f"**DPD PKS Kota Sukabumi** — {tanggal}\n\n"
        "## Pernyataan\n[2-3 paragraf]\n\n"
        "## Poin-poin\n- ...\n\n"
        "## Penutup\n[1 paragraf]\n\n"
        "**Kontak:** DPD PKS Kota Sukabumi"
    )
    pengguna = (
        f"Topik rilis: {topik or 'Perkembangan terkini PKS'}\n"
        f"Nada: {nada}\n\n"
        f"Berita acuan:\n{berita}\n\n"
        "Tulis rilis pers sesuai format. Pastikan nada konsisten."
    )
    return sistem, pengguna


def panggil_deepseek(sistem: str, pengguna: str) -> str:
    if not DEEPSEEK_API_KEY:
        raise HTTPException(status_code=500, detail="DEEPSEEK_API_KEY belum diset")
    payload = {
        "model": DEEPSEEK_MODEL,
        "messages": [
            {"role": "system", "content": sistem},
            {"role": "user", "content": pengguna},
        ],
        "temperature": 0.4,
        "max_tokens": 1200,
    }
    r = requests.post(
        DEEPSEEK_URL,
        headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}", "Content-Type": "application/json"},
        json=payload,
        timeout=90,
    )
    r.raise_for_status()
    data = r.json()
    return (data.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()


@app.get("/health")
def health():
    return {"status": "ok", "model": DEEPSEEK_MODEL}


@app.post("/generate")
def generate(req: GenRequest):
    nada = req.nada.strip().lower()
    if nada not in NADA_DESC:
        nada = "netral"

    links = [x.strip() for x in req.artikel if x.strip()]
    artikel = muat_artikel(req.sumber, req.hari, links)
    if not links:
        artikel = filter_topik(artikel, req.topik)

    if not artikel:
        raise HTTPException(status_code=400, detail="Tidak ada artikel acuan yang cocok")

    sistem, pengguna = buat_prompt(req.topik, nada, artikel)
    try:
        isi = panggil_deepseek(sistem, pengguna)
    except requests.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"DeepSeek error: {exc}")
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc))

    if not isi:
        raise HTTPException(status_code=502, detail="Model mengembalikan kosong")

    judul = req.topik or "Rilis Pers DPD PKS Kota Sukabumi"
    for baris in isi.splitlines():
        if baris.startswith("# "):
            judul = baris[2:].strip()
            break

    slug = re.sub(r"[^a-zA-Z0-9]+", "-", (req.topik or "rilis")).strip("-").lower()[:40] or "rilis"
    nama_file = f"{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')}_{slug}.md"

    return {
        "title": judul,
        "markdown": isi,
        "filename": nama_file,
        "articles_used": len(artikel),
        "tone": nada,
    }
