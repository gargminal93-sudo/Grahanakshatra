# Graha Nakshatra - working project package

## Included
- index.html: existing Graha Nakshatra frontend, with the home screen refreshed.
- main.py: existing FastAPI backend retained from the user's project.
- requirements.txt: Python dependencies.

## Run locally
1. Install Python 3.10+.
2. Open a terminal in this folder.
3. Run: `pip install -r requirements.txt`
4. Set the required environment variables for Gemini, Firebase Admin, and Razorpay using your own credentials.
5. Run: `uvicorn main:app --host 127.0.0.1 --port 8000`
6. Open: http://127.0.0.1:8000

## Important
- Existing Firebase web configuration in index.html is retained.
- Do not share private service-account JSON, Razorpay secret keys, or Gemini API keys.
- The frontend JavaScript syntax and Python syntax were checked.
- Live Firebase login, Razorpay payments, astrology API responses, and every screen have NOT been end-to-end tested in this environment.
- AstroSage reference was used only to inform feature/layout direction; this is not a copy of its private source code.
