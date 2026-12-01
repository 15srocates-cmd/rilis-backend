# Backend Rilis Pers (FastAPI + DeepSeek)

Backend untuk dashboard `berita-dashboard`: menerima request generate rilis pers,
mengambil berita acuan dari data.json kedua bot, memanggil DeepSeek, mengembalikan
Markdown.

## Deploy ke Render
1. Push repo ini ke GitHub.
2. Buka https://render.com → New → Web Service → pilih repo ini.
3. Render akan membaca `render.yaml` otomatis.
4. Isi env var `DEEPSEEK_API_KEY` (dari DeepSeek platform).
5. Deploy. URL akan seperti `https://rilis-backend.onrender.com`.

## Endpoint
- `GET /health` → status
- `POST /generate` body JSON:
  ```json
  {"topik":"infrastruktur","nada":"apresiatif","sumber":"semua","hari":7,"artikel":["https://..."]}
  ```
  Response: `{"title":..., "markdown":..., "filename":..., "articles_used":N, "tone":...}`

## Test lokal
```bash
pip install -r requirements.txt
DEEPSEEK_API_KEY=sk-... uvicorn main:app --reload
curl http://localhost:8000/health
```
