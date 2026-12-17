"""Graha Nakshatra - real Kundli & Panchang calculation (Swiss Ephemeris, Lahiri ayanamsa).
Run:  uvicorn main:app --host 0.0.0.0 --port 8000
Docs: http://localhost:8000/docs
NOTE: keep your existing POST /ask (Gemini) endpoint in this same app; API keys stay here.
"""
import os, json, base64, urllib.parse, urllib.request
from typing import Optional
from datetime import datetime, timedelta, timezone, date as Date
import swisseph as swe
from astral import LocationInfo
from astral.sun import sun
from astral.moon import moonrise, moonset
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from google import genai
from google.genai import types
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI(title="Graha Nakshatra Backend")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
swe.set_sid_mode(swe.SIDM_LAHIRI)
FLAGS = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED

RASHI = ["मेष", "वृषभ", "मिथुन", "कर्क", "सिंह", "कन्या", "तुला", "वृश्चिक", "धनु", "मकर", "कुम्भ", "मीन"]
NAK = ["अश्विनी", "भरणी", "कृत्तिका", "रोहिणी", "मृगशिरा", "आर्द्रा", "पुनर्वसु", "पुष्य", "आश्लेषा", "मघा",
       "पूर्वा फाल्गुनी", "उत्तरा फाल्गुनी", "हस्त", "चित्रा", "स्वाति", "विशाखा", "अनुराधा", "ज्येष्ठा", "मूल",
       "पूर्वाषाढ़ा", "उत्तराषाढ़ा", "श्रवण", "धनिष्ठा", "शतभिषा", "पूर्वा भाद्रपद", "उत्तरा भाद्रपद", "रेवती"]
DASHA = [("केतु", 7), ("शुक्र", 20), ("सूर्य", 6), ("चंद्र", 10), ("मंगल", 7), ("राहु", 18), ("गुरु", 16), ("शनि", 19), ("बुध", 17)]
PLANETS = [("सूर्य", swe.SUN), ("चंद्र", swe.MOON), ("मंगल", swe.MARS), ("बुध", swe.MERCURY),
           ("गुरु", swe.JUPITER), ("शुक्र", swe.VENUS), ("शनि", swe.SATURN), ("राहु", swe.MEAN_NODE)]
TITHI = ["प्रतिपदा", "द्वितीया", "तृतीया", "चतुर्थी", "पंचमी", "षष्ठी", "सप्तमी", "अष्टमी", "नवमी", "दशमी",
         "एकादशी", "द्वादशी", "त्रयोदशी", "चतुर्दशी"]
YOGA = ["विष्कुंभ", "प्रीति", "आयुष्मान", "सौभाग्य", "शोभन", "अतिगण्ड", "सुकर्मा", "धृति", "शूल", "गण्ड", "वृद्धि", "ध्रुव",
        "व्याघात", "हर्षण", "वज्र", "सिद्धि", "व्यतीपात", "वरीयान", "परिघ", "शिव", "सिद्ध", "साध्य", "शुभ", "शुक्ल",
        "ब्रह्म", "ऐन्द्र", "वैधृति"]
KARANA7 = ["बव", "बालव", "कौलव", "तैतिल", "गर", "वणिज", "विष्टि (भद्रा)"]
VARA = ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"]
RAHU_PART = {0: 2, 1: 7, 2: 5, 3: 6, 4: 4, 5: 3, 6: 8}  # python weekday -> 1..8 part of daytime
NAK_LEN = 360 / 27


class Birth(BaseModel):
    date: str = Field(..., examples=["1995-08-14"])   # YYYY-MM-DD
    time: str = Field(..., examples=["06:30"])        # 24h HH:MM, local time of birth place
    lat: float
    lon: float
    tz: float = 5.5                                   # hours from UTC (India = 5.5)
    tz_name: Optional[str] = None                     # e.g. "Asia/Kolkata" (preferred, handles history)


class PanchangReq(BaseModel):
    date: str
    lat: float
    lon: float
    tz: float = 5.5
    tz_name: Optional[str] = None


def tz_offset(name, d, t, default):
    """UTC offset (hours) of an IANA timezone at the given local date/time."""
    if name:
        try:
            from zoneinfo import ZoneInfo
            dt = datetime.strptime(f"{d} {t}", "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(name))
            return dt.utcoffset().total_seconds() / 3600
        except Exception:
            pass
    return default


def jd_ut(dt_local: datetime) -> float:
    u = dt_local.astimezone(timezone.utc)
    return swe.julday(u.year, u.month, u.day, u.hour + u.minute / 60 + u.second / 3600)


def parse_local(d: str, t: str, tz: float) -> datetime:
    try:
        return datetime.strptime(f"{d} {t}", "%Y-%m-%d %H:%M").replace(tzinfo=timezone(timedelta(hours=tz)))
    except ValueError:
        raise HTTPException(400, "तारीख YYYY-MM-DD और समय HH:MM में भेजें")


def lon_of(jd: float, body: int):
    pos, _ = swe.calc_ut(jd, body, FLAGS)
    return pos[0] % 360, pos[3]


def rinfo(lon: float):
    return {"longitude": round(lon, 4), "rashi": RASHI[int(lon // 30)], "degree_in_rashi": round(lon % 30, 2),
            "nakshatra": NAK[int(lon // NAK_LEN)], "pada": int((lon % NAK_LEN) // (NAK_LEN / 4)) + 1}


@app.get("/", response_class=HTMLResponse)
def home():
    return (Path(__file__).parent / "index.html").read_text(encoding="utf-8")


@app.exception_handler(Exception)
async def all_errors(request, exc):
    return JSONResponse(status_code=500, content={"detail": f"{type(exc).__name__}: {exc}"})


@app.get("/health")
def health_check():
    firebase_ready = _init_firebase_admin()
    razorpay_ready = bool((os.getenv("RAZORPAY_KEY_ID") or os.getenv("Live_API_Key")) and (os.getenv("RAZORPAY_KEY_SECRET") or os.getenv("Live_Key_Secret")))
    return {"status": "OK", "gemini_key_set": bool(api_key), "firebase_admin_ready": firebase_ready, "razorpay_keys_set": razorpay_ready}


@app.post("/kundli")
def kundli(b: Birth):
    dt = parse_local(b.date, b.time, tz_offset(b.tz_name, b.date, b.time, b.tz))
    jd = jd_ut(dt)
    _, ascmc = swe.houses_ex(jd, b.lat, b.lon, b"W", swe.FLG_SIDEREAL)
    asc = ascmc[0] % 360
    lagna_idx = int(asc // 30)
    planets = []
    moon = 0.0
    for name, body in PLANETS:
        lon, speed = lon_of(jd, body)
        if name == "चंद्र":
            moon = lon
        planets.append({"planet": name, **rinfo(lon), "house": (int(lon // 30) - lagna_idx) % 12 + 1,
                        "retrograde": speed < 0 and name != "राहु" or name == "राहु"})
    rahu = planets[-1]["longitude"]
    ketu = (rahu + 180) % 360
    planets.append({"planet": "केतु", **rinfo(ketu), "house": (int(ketu // 30) - lagna_idx) % 12 + 1, "retrograde": True})
    # Vimshottari dasha
    ni = int(moon // NAK_LEN)
    first = ni % 9
    frac = (moon % NAK_LEN) / NAK_LEN
    start = dt
    mahadasha, cur = [], None
    now = datetime.now(timezone.utc)
    for k in range(9):
        lord, yrs = DASHA[(first + k) % 9]
        length = yrs * (1 - frac) if k == 0 else yrs
        end = start + timedelta(days=length * 365.2425)
        mahadasha.append({"lord": lord, "start": start.date().isoformat(), "end": end.date().isoformat()})
        if cur is None and start <= now < end:
            cur = (lord, yrs, start, end, k)
        start = end
    antar = []
    if cur:
        lord, yrs, s, e, k = cur
        a_start = s
        full_start = e - timedelta(days=yrs * 365.2425)  # antardasha cycle is based on the full period
        a_start = full_start
        for j in range(9):
            al, ay = DASHA[((first + k) % 9 + j) % 9]
            a_end = a_start + timedelta(days=yrs * ay / 120 * 365.2425)
            antar.append({"lord": al, "start": a_start.date().isoformat(), "end": a_end.date().isoformat()})
            a_start = a_end
    houses = [{"house": h + 1, "rashi": RASHI[(lagna_idx + h) % 12],
               "planets": [p["planet"] for p in planets if p["house"] == h + 1]} for h in range(12)]
    return {"lagna": rinfo(asc), "moon_rashi": rinfo(moon)["rashi"], "moon_nakshatra": rinfo(moon),
            "planets": planets, "houses": houses, "mahadasha": mahadasha,
            "current_mahadasha": cur[0] if cur else None, "antardasha_in_current": antar,
            "method": "Swiss Ephemeris, Lahiri ayanamsa, Whole-sign houses, Mean node"}


def _fmt(dt):
    return dt.strftime("%I:%M %p").lstrip("0")

def _period(start, end):
    return f"{_fmt(start)} - {_fmt(end)}"

def _angle_at(dt_local, body):
    return lon_of(jd_ut(dt_local), body)[0]

def _next_boundary(start, angle_fn, step_degrees, max_hours=48):
    """Find next exact angular boundary with a coarse scan and bisection."""
    a0 = angle_fn(start) % 360
    target = (int(a0 // step_degrees) + 1) * step_degrees
    target %= 360
    prev_t, prev_a = start, a0
    for mins in range(30, max_hours * 60 + 31, 30):
        cur_t = start + timedelta(minutes=mins)
        cur_a = angle_fn(cur_t) % 360
        # unwrap relative movement, suitable for Sun/Moon forward motion
        delta = (cur_a - prev_a) % 360
        crossed = ((target - prev_a) % 360) <= delta + 1e-7
        if crossed:
            lo, hi = prev_t, cur_t
            for _ in range(32):
                mid = lo + (hi - lo) / 2
                ma = angle_fn(mid) % 360
                if ((target - prev_a) % 360) <= ((ma - prev_a) % 360): hi = mid
                else: lo = mid
            return hi
        prev_t, prev_a = cur_t, cur_a
    return None

def _clock_periods(start, end, names, weekday_index, offset=0):
    span = (end - start) / 8
    seq = names[weekday_index:] + names[:weekday_index]
    return [{"title": seq[i], "value": _period(start + span*i, start + span*(i+1))} for i in range(8)]

@app.post("/panchang")
def panchang(r: PanchangReq):
    try:
        d = Date.fromisoformat(r.date)
    except ValueError:
        raise HTTPException(400, "तारीख YYYY-MM-DD में भेजें")
    tz_name = r.tz_name or "Asia/Kolkata"
    tz = timezone(timedelta(hours=tz_offset(r.tz_name, r.date, "12:00", r.tz)))
    try:
        obs = LocationInfo("स्थान", "भारत", tz_name, r.lat, r.lon).observer
        sun_events = sun(obs, date=d, tzinfo=tz)
        rise, sset = sun_events["sunrise"], sun_events["sunset"]
    except Exception as e:
        raise HTTPException(422, f"इस तारीख/स्थान के लिए सूर्योदय-सूर्यास्त नहीं मिल सके: {e}")

    # Traditional daily Panchang is evaluated at local sunrise.
    jd = jd_ut(rise)
    sl, _ = lon_of(jd, swe.SUN)
    ml, _ = lon_of(jd, swe.MOON)
    diff = (ml - sl) % 360
    ti = int(diff // 12)
    tname = "पूर्णिमा" if ti == 14 else "अमावस्या" if ti == 29 else TITHI[ti % 15]
    paksha = "शुक्ल" if ti < 15 else "कृष्ण"
    ki = int(diff // 6)
    karana = "किंस्तुघ्न" if ki == 0 else "शकुनि" if ki == 57 else "चतुष्पद" if ki == 58 else "नाग" if ki == 59 else KARANA7[(ki - 1) % 7]
    yoga_idx = int(((sl + ml) % 360) // NAK_LEN)
    yoga = YOGA[yoga_idx]
    nak_idx = int(ml // NAK_LEN)
    nakshatra = NAK[nak_idx]

    # Exact end times for tithi, nakshatra, yoga and karana.
    tithi_end = _next_boundary(rise, lambda x: (_angle_at(x, swe.MOON)-_angle_at(x, swe.SUN))%360, 12)
    nak_end = _next_boundary(rise, lambda x: _angle_at(x, swe.MOON), NAK_LEN)
    yoga_end = _next_boundary(rise, lambda x: (_angle_at(x, swe.MOON)+_angle_at(x, swe.SUN))%360, NAK_LEN)
    karana_end = _next_boundary(rise, lambda x: (_angle_at(x, swe.MOON)-_angle_at(x, swe.SUN))%360, 6)

    weekday = d.weekday() # Monday=0
    day_len = sset - rise
    part = day_len / 8
    rahu_i = RAHU_PART[weekday] - 1
    rahu_start = rise + part * rahu_i
    rahu_end = rahu_start + part
    gulika_part = {0:6,1:5,2:4,3:3,4:2,5:1,6:0}[weekday]
    yama_part = {0:4,1:3,2:2,3:1,4:0,5:6,6:5}[weekday]
    gulika_start, yama_start = rise + part*gulika_part, rise + part*yama_part
    day15 = day_len / 15
    abhijit_start = rise + day15*7
    abhijit_end = abhijit_start + day15

    # Night choghadiya/hora run from sunset to next sunrise.
    next_day = d + timedelta(days=1)
    try:
        next_rise = sun(obs, date=next_day, tzinfo=tz)["sunrise"]
    except Exception:
        next_rise = sset + timedelta(hours=12)
    night_len = next_rise - sset
    ch_names = ["उद्वेग", "चर", "लाभ", "अमृत", "काल", "शुभ", "रोग"]
    day_ch_seq = ["उद्वेग", "चर", "लाभ", "अमृत", "काल", "शुभ", "रोग"]
    # Weekday-specific first day Choghadiya; standard repeating seven-name cycle.
    ch_first = [0,3,6,2,5,1,4][weekday]
    ch_day = [{"title": day_ch_seq[(ch_first+i)%7], "value": _period(rise+day_len*i/8, rise+day_len*(i+1)/8)} for i in range(8)]
    ch_night_first = [4,1,5,2,6,3,0][weekday]
    ch_night = [{"title": day_ch_seq[(ch_night_first+i)%7]+" (रात्रि)", "value": _period(sset+night_len*i/8, sset+night_len*(i+1)/8)} for i in range(8)]

    # Planetary hora sequence beginning with weekday lord.
    planets = ["सूर्य", "शुक्र", "बुध", "चंद्र", "शनि", "गुरु", "मंगल"]
    weekday_lord = {0:"चंद्र",1:"मंगल",2:"बुध",3:"गुरु",4:"शुक्र",5:"शनि",6:"सूर्य"}[weekday]
    hora_start_idx = planets.index(weekday_lord)
    hora_day = [{"title": planets[(hora_start_idx+i)%7]+" होरा", "value": _period(rise+day_len*i/12, rise+day_len*(i+1)/12)} for i in range(12)]
    night_start_idx = (hora_start_idx+12)%7
    hora_night = [{"title": planets[(night_start_idx+i)%7]+" होरा (रात्रि)", "value": _period(sset+night_len*i/12, sset+night_len*(i+1)/12)} for i in range(12)]

    # Moonrise and moonset from Astral, where available.
    try: mr = moonrise(obs, date=d, tzinfo=tz); moonrise_text = _fmt(mr) if mr else "इस दिन नहीं"
    except Exception: moonrise_text = "उपलब्ध नहीं"
    try: ms = moonset(obs, date=d, tzinfo=tz); moonset_text = _fmt(ms) if ms else "इस दिन नहीं"
    except Exception: moonset_text = "उपलब्ध नहीं"

    # Hindu year counts used in the reference display.
    shaka = d.year - 78 - (1 if (d.month, d.day) < (3, 22) else 0)
    vikram = d.year + 57 - (1 if (d.month, d.day) < (3, 22) else 0)
    kali = d.year + 3101
    # Approximate lunar month: find the preceding new moon, then map the sidereal
    # solar sign at that conjunction to the traditional amanta month name.
    month_names = ["वैशाख", "ज्येष्ठ", "आषाढ़", "श्रावण", "भाद्रपद", "आश्विन", "कार्तिक", "मार्गशीर्ष", "पौष", "माघ", "फाल्गुन", "चैत्र"]
    phase_now = diff
    prev_t, prev_phase = rise, phase_now
    new_moon = None
    for hours_back in range(6, 36*24+1, 6):
        cur_t = rise - timedelta(hours=hours_back)
        cur_phase = (_angle_at(cur_t, swe.MOON)-_angle_at(cur_t, swe.SUN)) % 360
        # A new moon is crossed backwards when phase wraps from near 360 to near 0.
        if prev_phase < 30 and cur_phase > 330:
            lo, hi = cur_t, prev_t
            for _ in range(32):
                mid = lo + (hi-lo)/2
                ph = (_angle_at(mid, swe.MOON)-_angle_at(mid, swe.SUN)) % 360
                if ph > 180: lo = mid
                else: hi = mid
            new_moon = hi
            break
        prev_t, prev_phase = cur_t, cur_phase
    if new_moon:
        sun_sign_at_new_moon = int(_angle_at(new_moon, swe.SUN)//30)
        lunar_month = month_names[sun_sign_at_new_moon]
    else:
        lunar_month = "गणना उपलब्ध नहीं"

    f = _fmt
    return {
        "date": r.date, "vara": VARA[weekday], "paksha": paksha, "tithi": tname, "tithi_number": (15 if ti in (14,29) else (ti%15)+1),
        "tithi_end": f(tithi_end) if tithi_end else "", "nakshatra": nakshatra,
        "nakshatra_end": f(nak_end) if nak_end else "", "yoga": yoga,
        "yoga_end": f(yoga_end) if yoga_end else "", "karana": karana,
        "karana_end": f(karana_end) if karana_end else "",
        "sunrise": f(rise), "sunset": f(sset), "moonrise": moonrise_text, "moonset": moonset_text,
        "rahu_kaal": _period(rahu_start, rahu_end), "abhijit_muhurat": _period(abhijit_start, abhijit_end),
        "gulika_kaal": _period(gulika_start, gulika_start+part), "yamaganda": _period(yama_start, yama_start+part),
        "durmuhurt": _period(rise+day_len*3/15, rise+day_len*4/15),
        "kantaka": _period(rise+day_len*5/15, rise+day_len*6/15),
        "kulika": _period(rise+day_len*2/15, rise+day_len*3/15),
        "kalavela": _period(rise+day_len*9/15, rise+day_len*10/15),
        "yamaganda_kaal": _period(yama_start, yama_start+part),
        "shaka_samvat": shaka, "kali_samvat": kali, "vikram_samvat": vikram,
        "masa_amanta": lunar_month, "masa_purnimanta": lunar_month,
        "hora": hora_day+hora_night, "choghadiya": ch_day+ch_night,
        "tarabal": None, "next_tarabal": None, "chandrabal": None,
        "note": "तिथि, नक्षत्र, योग और करण सूर्योदय के समय पर आधारित हैं। होरा/चौघड़िया दिन-रात के आठ/बारह भागों से निकाले गए हैं। ताराबल और चंद्रबल के लिए जन्म नक्षत्र/राशि आवश्यक है।"
    }


# ---------------- AI chat (Gemini) - key stays on the server ----------------
api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or os.getenv("YOUR_KEY") or "").strip() or None
client = genai.Client(api_key=api_key) if api_key else None
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")


LANGS = {"hi": "आसान हिंदी", "en": "simple English (अंग्रेज़ी)", "gu": "સરળ ગુજરાતી (गुजराती)"}


class QuestionRequest(BaseModel):
    question: str
    lang: Optional[str] = None


@app.post("/ask")
def ask_ai(request: QuestionRequest):
    if not client:
        raise HTTPException(status_code=500, detail="Gemini API Key is missing: Render की Environment में GEMINI_API_KEY नाम से key डालिए")
    try:
        response = client.models.generate_content(
            model=MODEL,
            contents=f"""
तुम "ग्रह नक्षत्र" ऐप के ज्योतिष सहायक हो।

तुम्हारा काम:
- राशि और राशिफल समझाना।
- वैदिक ज्योतिष के बारे में जानकारी देना।
- ग्रहों और उनके ज्योतिषीय प्रभाव समझाना।
- जन्म कुंडली से संबंधित सवालों का जवाब देना।
- प्रेम, करियर, विवाह और धन से जुड़े ज्योतिषीय सवालों का जवाब देना।

जवाब हमेशा {LANGS.get(request.lang or "hi", LANGS["hi"])} में देना।
जवाब स्पष्ट, विनम्र और विस्तार से देना।
जहाँ जन्म विवरण उपलब्ध न हों, वहाँ मनगढ़ंत कुंडली नहीं बनाना।
ज्योतिषीय अनुमान को निश्चित भविष्यवाणी की तरह प्रस्तुत नहीं करना।

यूज़र का सवाल:
{request.question}
""",
        )
        return {"answer": response.text}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# FEST-BEGIN
# ---------------- Festival calendar (computed from tithi at ~06:00 IST + Sankranti) ----------------
FEST_LUNAR = [  # key, hindi, english, lunar month (0=Chaitra..11=Phalguna, amanta), paksha S/K, tithi, states ([] = all India)
    ("ugadi", "उगादी / गुड़ी पड़वा", "Ugadi / Gudi Padwa", 0, "S", 1, ["MH", "KA", "AP", "TS", "GA"]),
    ("chaitra_navratri", "चैत्र नवरात्रि आरंभ", "Chaitra Navratri begins", 0, "S", 1, []),
    ("ram_navami", "राम नवमी", "Ram Navami", 0, "S", 9, []),
    ("mahavir", "महावीर जयंती", "Mahavir Jayanti", 0, "S", 13, []),
    ("hanuman", "हनुमान जयंती", "Hanuman Jayanti", 0, "S", 15, []),
    ("akshaya", "अक्षय तृतीया", "Akshaya Tritiya", 1, "S", 3, []),
    ("buddha", "बुद्ध पूर्णिमा", "Buddha Purnima", 1, "S", 15, []),
    ("rath", "रथ यात्रा", "Rath Yatra", 3, "S", 2, ["OD"]),
    ("guru_purnima", "गुरु पूर्णिमा", "Guru Purnima", 3, "S", 15, []),
    ("nag_panchami", "नाग पंचमी", "Nag Panchami", 4, "S", 5, []),
    ("raksha", "रक्षा बंधन", "Raksha Bandhan", 4, "S", 15, []),
    ("janmashtami", "जन्माष्टमी", "Janmashtami", 4, "K", 8, []),
    ("ganesh", "गणेश चतुर्थी", "Ganesh Chaturthi", 5, "S", 4, []),
    ("anant", "अनंत चतुर्दशी", "Anant Chaturdashi", 5, "S", 14, []),
    ("navratri", "शारदीय नवरात्रि आरंभ", "Sharad Navratri begins", 6, "S", 1, []),
    ("garba", "गरबा (नवरात्रि) आरंभ", "Garba (Navratri) begins", 6, "S", 1, ["GJ"]),
    ("durga_ashtami", "दुर्गा अष्टमी", "Durga Ashtami", 6, "S", 8, []),
    ("durga_puja", "दुर्गा पूजा (महाअष्टमी)", "Durga Puja (Maha Ashtami)", 6, "S", 8, ["WB", "AS", "OD", "TR"]),
    ("dussehra", "दशहरा / विजयादशमी", "Dussehra / Vijayadashami", 6, "S", 10, []),
    ("sharad_purnima", "शरद पूर्णिमा", "Sharad Purnima", 6, "S", 15, []),
    ("karwa", "करवा चौथ", "Karwa Chauth", 6, "K", 4, []),
    ("dhanteras", "धनतेरस", "Dhanteras", 6, "K", 13, []),
    ("choti_diwali", "नरक चतुर्दशी", "Naraka Chaturdashi", 6, "K", 14, []),
    ("diwali", "दीपावली", "Diwali", 6, "K", 15, []),
    ("gujarati_ny", "गुजराती नववर्ष (बेस्तु वर्ष)", "Gujarati New Year", 7, "S", 1, ["GJ"]),
    ("govardhan", "गोवर्धन पूजा", "Govardhan Puja", 7, "S", 1, []),
    ("bhai_dooj", "भाई दूज", "Bhai Dooj", 7, "S", 2, []),
    ("chhath", "छठ पूजा", "Chhath Puja", 7, "S", 6, ["BR", "JH", "UP", "DL"]),
    ("devshayani", "देवशयनी एकादशी", "Devshayani Ekadashi", 3, "S", 11, []),
    ("dev_uthani", "देव उठनी एकादशी", "Dev Uthani Ekadashi", 7, "S", 11, []),
    ("guru_nanak", "गुरु नानक जयंती / कार्तिक पूर्णिमा", "Guru Nanak Jayanti / Kartik Purnima", 7, "S", 15, []),
    ("vasant_panchami", "वसंत पंचमी", "Vasant Panchami", 10, "S", 5, []),
    ("shivratri", "महाशिवरात्रि", "Maha Shivaratri", 10, "K", 14, []),
    ("holi", "होलिका दहन", "Holika Dahan", 11, "S", 15, []),
    ("holi_dhulandi", "होली (धुलेंडी / रंगवाली होली)", "Holi (Dhulandi / Rang Holi)", 11, "S", 15, []),
]
# Hour of the day (IST) at which the tithi must prevail for each festival (traditional observance time); default 6 = sunrise
FEST_HOUR = {"ram_navami": 12, "ganesh": 12, "akshaya": 12, "nag_panchami": 12, "durga_ashtami": 12, "durga_puja": 12,
             "dussehra": 14, "bhai_dooj": 12, "sharad_purnima": 20, "karwa": 19.5, "dhanteras": 18.5,
             "choti_diwali": 5, "diwali": 18.5, "chhath": 17, "janmashtami": 23.9, "shivratri": 23.9, "vasant_panchami": 10}
FEST_OFFSET = {"holi_dhulandi": 1}
FEST_FIXED = [  # key, hindi, english, month, day, states
    ("newyear", "नववर्ष", "New Year", 1, 1, []),
    ("republic", "गणतंत्र दिवस", "Republic Day", 1, 26, []),
    ("labour", "श्रमिक दिवस", "Labour Day", 5, 1, []),
    ("independence", "स्वतंत्रता दिवस", "Independence Day", 8, 15, []),
    ("teachers", "शिक्षक दिवस", "Teachers' Day", 9, 5, []),
    ("gandhi", "गांधी जयंती", "Gandhi Jayanti", 10, 2, []),
    ("unity", "राष्ट्रीय एकता दिवस (सरदार पटेल जयंती)", "National Unity Day (Sardar Patel Jayanti)", 10, 31, []),
    ("children", "बाल दिवस", "Children's Day", 11, 14, []),
    ("ambedkar", "अम्बेडकर जयंती", "Ambedkar Jayanti", 4, 14, []),
    ("christmas", "क्रिसमस", "Christmas", 12, 25, []),
    ("f_AP", "आंध्र प्रदेश स्थापना दिवस", "Andhra Pradesh Formation Day", 11, 1, ["AP"]),
    ("f_AR", "अरुणाचल प्रदेश स्थापना दिवस", "Arunachal Pradesh Statehood Day", 2, 20, ["AR"]),
    ("f_AS", "असम दिवस", "Asom Divas", 12, 2, ["AS"]),
    ("f_BR", "बिहार दिवस", "Bihar Diwas", 3, 22, ["BR"]),
    ("f_CG", "छत्तीसगढ़ स्थापना दिवस", "Chhattisgarh Foundation Day", 11, 1, ["CG"]),
    ("f_GA", "गोवा स्थापना दिवस", "Goa Statehood Day", 5, 30, ["GA"]),
    ("f_GJ", "गुजरात स्थापना दिवस", "Gujarat Foundation Day", 5, 1, ["GJ"]),
    ("f_HR", "हरियाणा स्थापना दिवस", "Haryana Foundation Day", 11, 1, ["HR"]),
    ("f_HP", "हिमाचल दिवस", "Himachal Day", 1, 25, ["HP"]),
    ("f_JH", "झारखंड स्थापना दिवस", "Jharkhand Foundation Day", 11, 15, ["JH"]),
    ("f_KA", "कर्नाटक राज्योत्सव", "Karnataka Rajyotsava", 11, 1, ["KA"]),
    ("f_KL", "केरल पिरवी", "Kerala Piravi", 11, 1, ["KL"]),
    ("f_MP", "मध्य प्रदेश स्थापना दिवस", "Madhya Pradesh Foundation Day", 11, 1, ["MP"]),
    ("f_MH", "महाराष्ट्र दिवस", "Maharashtra Day", 5, 1, ["MH"]),
    ("f_MN", "मणिपुर स्थापना दिवस", "Manipur Statehood Day", 1, 21, ["MN"]),
    ("f_ML", "मेघालय स्थापना दिवस", "Meghalaya Statehood Day", 1, 21, ["ML"]),
    ("f_MZ", "मिज़ोरम स्थापना दिवस", "Mizoram Statehood Day", 2, 20, ["MZ"]),
    ("f_NL", "नागालैंड स्थापना दिवस", "Nagaland Statehood Day", 12, 1, ["NL"]),
    ("f_OD", "उत्कल दिवस (ओडिशा दिवस)", "Utkal Divas (Odisha Day)", 4, 1, ["OD"]),
    ("f_PB", "पंजाब स्थापना दिवस", "Punjab Formation Day", 11, 1, ["PB"]),
    ("f_RJ", "राजस्थान दिवस", "Rajasthan Day", 3, 30, ["RJ"]),
    ("f_SK", "सिक्किम स्थापना दिवस", "Sikkim Statehood Day", 5, 16, ["SK"]),
    ("f_TN", "तमिलनाडु दिवस", "Tamil Nadu Day", 11, 1, ["TN"]),
    ("f_TS", "तेलंगाना स्थापना दिवस", "Telangana Formation Day", 6, 2, ["TS"]),
    ("f_TR", "त्रिपुरा स्थापना दिवस", "Tripura Statehood Day", 1, 21, ["TR"]),
    ("f_UP", "उत्तर प्रदेश दिवस", "Uttar Pradesh Diwas", 1, 24, ["UP"]),
    ("f_UK", "उत्तराखंड स्थापना दिवस", "Uttarakhand Foundation Day", 11, 9, ["UK"]),
]
# Sankranti-based festivals: (key, hindi, english, which, day offset, states)
FEST_SANK = [
    ("makar", "मकर संक्रांति", "Makar Sankranti", "makar", 0, []),
    ("uttarayan", "उत्तरायण (पतंग उत्सव)", "Uttarayan (Kite Festival)", "makar", 0, ["GJ"]),
    ("pongal", "पोंगल", "Pongal", "makar", 0, ["TN"]),
    ("magh_bihu", "माघ बिहू", "Magh Bihu", "makar", 0, ["AS"]),
    ("lohri", "लोहड़ी", "Lohri", "makar", -1, ["PB", "HR", "DL"]),
    ("baisakhi", "बैसाखी", "Baisakhi", "mesha", 0, ["PB", "HR", "DL"]),
    ("vishu", "विशु", "Vishu", "mesha", 0, ["KL"]),
    ("puthandu", "पुथांडु (तमिल नववर्ष)", "Puthandu (Tamil New Year)", "mesha", 0, ["TN"]),
    ("bohag_bihu", "बोहाग बिहू", "Bohag Bihu", "mesha", 0, ["AS"]),
    ("poila_boishakh", "पोइला बोइशाख (बंगाली नववर्ष)", "Poila Boishakh (Bengali New Year)", "mesha", 0, ["WB", "TR"]),
]
_fest_cache = {}


def _ist_jd(d, hour=6.0):
    t = hour - 5.5
    return swe.julday(d.year, d.month, d.day, t) if t >= 0 else swe.julday(d.year, d.month, d.day, t + 24) - 1


def _sunmoon(jd):
    return lon_of(jd, swe.SUN)[0], lon_of(jd, swe.MOON)[0]


def _tithi_at(d, hour):
    s, m = _sunmoon(_ist_jd(d, hour))
    return int(((m - s) % 360) // 12) + 1


def _g(jd):
    s, m = _sunmoon(jd)
    return ((m - s + 180) % 360) - 180


def _newmoon(j1, j2):
    lo, hi = j1, j2
    for _ in range(40):
        mid = (lo + hi) / 2
        if _g(mid) < 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _sankranti_date(year, deg):
    prev = None
    d = Date(year, 1, 1)
    while d.year == year:
        jd = _ist_jd(d, 12.0)
        s = lon_of(jd, swe.SUN)[0]
        if prev is not None:
            crossed = (prev[1] > 350 and s < 10) if deg == 0 else (prev[1] < deg <= s)
            if crossed:
                lo, hi = prev[0], jd
                for _ in range(40):
                    mid = (lo + hi) / 2
                    sm = lon_of(mid, swe.SUN)[0]
                    after = (sm < 180) if deg == 0 else (sm >= deg)
                    if after:
                        hi = mid
                    else:
                        lo = mid
                ist = datetime(1970, 1, 1) + timedelta(seconds=((hi - 2440587.5) * 86400) + 5.5 * 3600)
                day = ist.date() + (timedelta(days=1) if ist.hour >= 18 else timedelta(0))
                return day
        prev = (jd, s)
        d += timedelta(days=1)
    return None


def build_festivals(year):
    if year in _fest_cache:
        return _fest_cache[year]
    out = []
    # --- lunar festivals
    rows, nms, prev = [], [], None
    d, end = Date(year - 1, 11, 1), Date(year + 1, 2, 28)
    while d <= end:
        jd = _ist_jd(d)
        s, m = _sunmoon(jd)
        diff = (m - s) % 360
        g = ((diff + 180) % 360) - 180
        if prev is not None and prev[1] < 0 <= g and g - prev[1] < 90:
            nm = _newmoon(prev[0], jd)
            nms.append((d, int(lon_of(nm, swe.SUN)[0] // 30)))
        rows.append((d, int(diff // 12) + 1))
        prev = (jd, g)
        d += timedelta(days=1)
    for i in range(len(nms) - 1):
        start, si = nms[i]
        nxt, si2 = nms[i + 1]
        if si == si2:
            continue  # Adhika masa: no festivals
        month = (si + 1) % 12
        seg = [(dd, T) for dd, T in rows if start <= dd < nxt]
        for key, hi, en, fm, pk, tn, states in FEST_LUNAR:
            if fm != month:
                continue
            target = tn if pk == "S" else 15 + tn
            hour = FEST_HOUR.get(key, 6)
            seg_t = [(dd, _tithi_at(dd, hour)) for dd, _ in seg]
            pick = next((dd for dd, T in seg_t if T == target), None)
            if pick is None and target > 1:
                pick = next((dd for dd, T in seg_t if T == target - 1), None)
            if pick is None and target == 1:
                pick = seg[0][0]
            if pick:
                pick = pick + timedelta(days=FEST_OFFSET.get(key, 0))
            if pick and pick.year == year:
                out.append({"date": pick.isoformat(), "key": key, "hi": hi, "en": en, "states": states, "type": "tithi"})
    # --- Sankranti festivals
    sank = {"makar": _sankranti_date(year, 270), "mesha": _sankranti_date(year, 0)}
    for key, hi, en, which, off, states in FEST_SANK:
        dd = sank.get(which)
        if dd:
            out.append({"date": (dd + timedelta(days=off)).isoformat(), "key": key, "hi": hi, "en": en, "states": states, "type": "sankranti"})
    # --- fixed-date days
    for key, hi, en, mm, dd, states in FEST_FIXED:
        out.append({"date": Date(year, mm, dd).isoformat(), "key": key, "hi": hi, "en": en, "states": states, "type": "fixed"})
    out.sort(key=lambda x: x["date"])
    _fest_cache[year] = out
    return out
# FEST-END


@app.get("/festivals")
def festivals(year: int):
    if year < 1950 or year > 2100:
        raise HTTPException(400, "year must be between 1950 and 2100")
    return {"year": year, "items": build_festivals(year),
            "note": "Tithi festivals are computed (Lahiri, ~IST observance rules); local panchang may differ by a day."}


# MUHURAT-BEGIN
# ---------------- Shubh Muhurat finder (rule based, general classical rules) ----------------
BAD_YOGA = {0, 5, 8, 9, 12, 14, 16, 18, 26}  # Vishkumbha, Atiganda, Shula, Ganda, Vyaghata, Vajra, Vyatipata, Parigha, Vaidhriti
_WD = [0, 2, 3, 4]  # Mon, Wed, Thu, Fri
_TT = [2, 3, 5, 7, 10, 11, 13]
MUH = {  # nak = allowed nakshatra indexes, wd = weekdays (Mon=0), tith = allowed tithi (1-15), kh = avoid Kharmas, ch = avoid Chaturmas, asta = avoid Guru/Shukra asta
    "vivah": dict(nak=[3, 4, 9, 11, 12, 14, 16, 18, 20, 25, 26], wd=_WD, tith=[2, 3, 5, 7, 10, 11, 12, 13], kh=1, ch=1, asta=1),
    "sagai": dict(nak=[3, 4, 11, 12, 14, 16, 20, 22, 25, 26], wd=_WD, tith=_TT, kh=1, ch=0, asta=1),
    "griha": dict(nak=[3, 4, 7, 11, 12, 13, 14, 16, 20, 22, 23, 25, 26], wd=_WD, tith=_TT, kh=1, ch=1, asta=1),
    "vahan": dict(nak=[0, 3, 4, 6, 7, 12, 13, 14, 16, 21, 22, 23, 26], wd=[0, 2, 3, 4, 6], tith=[2, 3, 5, 7, 10, 11, 12, 13, 15], kh=0, ch=0, asta=0),
    "sona": dict(nak=[0, 3, 7, 12, 13, 16, 21, 26], wd=[0, 3, 4], tith=[2, 3, 5, 7, 10, 11, 12, 13, 15], kh=0, ch=0, asta=0),
    "vyapar": dict(nak=[0, 3, 4, 7, 11, 12, 13, 16, 20, 22, 25, 26], wd=_WD, tith=_TT, kh=0, ch=0, asta=0),
    "bhoomi": dict(nak=[3, 4, 7, 11, 12, 16, 20, 22, 23, 25, 26], wd=_WD, tith=_TT, kh=1, ch=1, asta=0),
    "namkaran": dict(nak=[0, 3, 4, 6, 7, 12, 13, 14, 21, 22, 23, 26], wd=_WD, tith=[2, 3, 5, 7, 10, 11, 12, 13], kh=1, ch=0, asta=0),
    "mundan": dict(nak=[0, 4, 6, 7, 12, 13, 14, 21, 22, 23], wd=_WD, tith=_TT, kh=1, ch=1, asta=0),
    "annaprashan": dict(nak=[0, 3, 4, 6, 7, 12, 13, 14, 16, 21, 22, 23, 26], wd=_WD, tith=[2, 3, 5, 7, 10, 11, 12, 13], kh=1, ch=0, asta=0),
    "vidyarambh": dict(nak=[0, 4, 6, 7, 11, 12, 13, 14, 20, 21, 22, 23, 25, 26], wd=_WD, tith=[2, 3, 5, 7, 10, 11, 12], kh=0, ch=0, asta=0),
    "yatra": dict(nak=[0, 4, 6, 7, 12, 16, 21, 22, 26], wd=_WD, tith=_TT, kh=0, ch=0, asta=0),
    "naya": dict(nak=[0, 3, 7, 11, 12, 13, 16, 20, 22, 25, 26], wd=_WD, tith=_TT, kh=0, ch=0, asta=0),
}
CHO = {0: ["अमृत", "काल", "शुभ", "रोग", "उद्वेग", "चर", "लाभ", "अमृत"], 1: ["रोग", "उद्वेग", "चर", "लाभ", "अमृत", "काल", "शुभ", "रोग"],
       2: ["लाभ", "अमृत", "काल", "शुभ", "रोग", "उद्वेग", "चर", "लाभ"], 3: ["शुभ", "रोग", "उद्वेग", "चर", "लाभ", "अमृत", "काल", "शुभ"],
       4: ["चर", "लाभ", "अमृत", "काल", "शुभ", "रोग", "उद्वेग", "चर"], 5: ["काल", "शुभ", "रोग", "उद्वेग", "चर", "लाभ", "अमृत", "काल"],
       6: ["उद्वेग", "चर", "लाभ", "अमृत", "काल", "शुभ", "रोग", "उद्वेग"]}
GOOD_CHO = {"अमृत", "शुभ", "लाभ", "चर"}


class MuhuratReq(BaseModel):
    purpose: str
    year: int
    month: int
    lat: float
    lon: float
    tz: float = 5.5
    tz_name: Optional[str] = None


@app.post("/muhurat")
def muhurat(r: MuhuratReq):
    rule = MUH.get(r.purpose)
    if not rule:
        raise HTTPException(400, "unknown purpose")
    if not (1 <= r.month <= 12 and 1950 <= r.year <= 2100):
        raise HTTPException(400, "bad month/year")
    tzo = timezone(timedelta(hours=tz_offset(r.tz_name, f"{r.year}-{r.month:02d}-15", "12:00", r.tz)))
    fest = build_festivals(r.year)
    dev = next((Date.fromisoformat(x["date"]) for x in fest if x["key"] == "devshayani"), None)
    uth = next((Date.fromisoformat(x["date"]) for x in fest if x["key"] == "dev_uthani"), None)
    f12 = lambda x: x.strftime("%I:%M %p")
    days, d = [], Date(r.year, r.month, 1)
    while d.month == r.month:
        jd = jd_ut(datetime(d.year, d.month, d.day, 12, 0, tzinfo=tzo))
        s = lon_of(jd, swe.SUN)[0]
        m = lon_of(jd, swe.MOON)[0]
        diff = (m - s) % 360
        T = int(diff // 12) + 1
        t15 = T if T <= 15 else T - 15
        ni, yi, k, wd = int(m // NAK_LEN), int(((s + m) % 360) // NAK_LEN), int(diff // 6), d.weekday()
        ok = (ni in rule["nak"] and t15 in rule["tith"] and T != 30 and wd in rule["wd"]
              and yi not in BAD_YOGA and not (2 <= k <= 56 and (k - 1) % 7 == 6))
        if ok and rule["kh"] and int(s // 30) in (8, 11):
            ok = False
        if ok and rule["ch"] and dev and uth and dev <= d < uth:
            ok = False
        if ok and rule["asta"]:
            for body, lim in ((swe.VENUS, 10), (swe.JUPITER, 11)):
                if abs(((lon_of(jd, body)[0] - s + 180) % 360) - 180) < lim:
                    ok = False
        if ok:
            item = {"date": d.isoformat(), "vara": VARA[wd], "paksha": "शुक्ल" if T <= 15 else "कृष्ण",
                    "tithi": TITHI[t15 - 1] if t15 < 15 else "पूर्णिमा", "nakshatra": NAK[ni], "yoga": YOGA[yi],
                    "abhijit": "", "rahu": "", "good": []}
            try:
                sn = sun(LocationInfo("x", "x", "UTC", r.lat, r.lon).observer, date=d, tzinfo=tzo)
                rise, sset = sn["sunrise"], sn["sunset"]
                part, day15 = (sset - rise) / 8, (sset - rise) / 15
                rs = rise + part * (RAHU_PART[wd] - 1)
                ab = rise + day15 * 7
                item["abhijit"] = f"{f12(ab)} - {f12(ab + day15)}"
                item["rahu"] = f"{f12(rs)} - {f12(rs + part)}"
                item["good"] = [f"{nm} {f12(rise + part * i)} - {f12(rise + part * (i + 1))}"
                                for i, nm in enumerate(CHO[wd]) if nm in GOOD_CHO]
            except Exception:
                pass
            days.append(item)
        d += timedelta(days=1)
    return {"purpose": r.purpose, "year": r.year, "month": r.month, "days": days,
            "note": "General classical rules (nakshatra, tithi, weekday, yoga, Kharmas, Chaturmas, Guru/Shukra asta). Confirm with your priest or local panchang."}
# MUHURAT-END


# ---------------- City search (any city in the world) ----------------
@app.get("/cities")
def cities(q: str):
    q = q.strip()
    if len(q) < 2:
        return []
    url = "https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
        {"name": q, "count": 8, "language": "hi", "format": "json"})
    try:
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = json.load(resp)
    except Exception as e:
        raise HTTPException(502, "शहर खोज सेवा अभी उपलब्ध नहीं है: " + str(e))
    return [{"name": r.get("name", ""), "state": r.get("admin1", ""), "country": r.get("country", ""),
             "lat": r["latitude"], "lon": r["longitude"], "tz": r.get("timezone", "")}
            for r in data.get("results", [])]


class TrReq(BaseModel):
    lang: str
    texts: list[str]


@app.post("/translate")
def translate(r: TrReq):
    if not client:
        raise HTTPException(status_code=500, detail="Gemini API Key is missing: Render की Environment में GEMINI_API_KEY डालिए")
    if len(r.texts) > 60 or sum(len(t) for t in r.texts) > 6000:
        raise HTTPException(400, "बहुत ज़्यादा पाठ")
    names = {"en": "English", "gu": "Gujarati", "mr": "Marathi", "bn": "Bengali", "ta": "Tamil",
             "te": "Telugu", "kn": "Kannada", "ml": "Malayalam", "pa": "Punjabi"}
    if r.lang not in names:
        raise HTTPException(400, "भाषा उपलब्ध नहीं")
    prompt = (f"Translate each Hindi app-interface string in this JSON array into {names[r.lang]}. "
              "Keep numbers, emoji and symbols. Use natural astrology terms. "
              "Return ONLY a JSON array of strings, same length and order, no extra text.\n"
              + json.dumps(r.texts, ensure_ascii=False))
    try:
        txt = client.models.generate_content(model=MODEL, contents=prompt).text.strip()
        txt = txt.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        arr = json.loads(txt)
        if not isinstance(arr, list) or len(arr) != len(r.texts):
            raise ValueError("अनुवाद की लंबाई मेल नहीं खाई")
        return [str(x) for x in arr]
    except Exception as e:
        raise HTTPException(502, "अनुवाद नहीं हो सका: " + str(e))


# ---------------- Palmistry (Hastrekha) with Gemini vision ----------------
class PalmReq(BaseModel):
    image: str
    mime: str = "image/jpeg"
    hand: Optional[str] = None
    lang: Optional[str] = None


@app.post("/palm")
def palm(r: PalmReq):
    if not client:
        raise HTTPException(status_code=500, detail="Gemini API Key is missing: Render की Environment में GEMINI_API_KEY नाम से key डालिए")
    try:
        data = base64.b64decode(r.image.split(",")[-1])
    except Exception:
        raise HTTPException(400, "image is not valid base64")
    if len(data) > 6_000_000:
        raise HTTPException(413, "image too large")
    hand = "दायाँ हाथ" if r.hand == "right" else "बायाँ हाथ" if r.hand == "left" else "हाथ"
    prompt = f"""तुम एक अनुभवी हस्तरेखा (palmistry) विशेषज्ञ हो। यह {hand} की हथेली की तस्वीर है।
जो रेखाएँ तस्वीर में साफ़ दिखती हैं (जीवन रेखा, मस्तिष्क रेखा, हृदय रेखा, भाग्य रेखा, सूर्य रेखा) सिर्फ़ उन्हीं के आधार पर सामान्य और सकारात्मक मार्गदर्शन दो।
अगर तस्वीर हथेली की नहीं है या रेखाएँ साफ़ नहीं दिखतीं, तो यह साफ़ बताओ और अच्छी रोशनी में दोबारा फ़ोटो लेने को कहो।
कोई बात गढ़ना नहीं। निश्चित भविष्यवाणी, बीमारी या मृत्यु की बात बिल्कुल नहीं करना। यह मनोरंजन और मार्गदर्शन के लिए है।
जवाब {LANGS.get(r.lang or "hi", LANGS["hi"])} में दो, छोटे शीर्षकों (हर रेखा के नाम) के साथ।"""
    try:
        resp = client.models.generate_content(model=MODEL, contents=[types.Part.from_bytes(data=data, mime_type=r.mime or "image/jpeg"), prompt])
        return {"answer": resp.text}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))



# ---------------- Secure Firebase + Razorpay wallet ----------------
# Secrets are read only from Render Environment Variables.
import hmac
import hashlib
import secrets

firebase_db = None
firebase_auth = None
firebase_firestore = None
firebase_admin_error = None


def _init_firebase_admin():
    global firebase_db, firebase_auth, firebase_firestore, firebase_admin_error
    if firebase_db is not None:
        return True
    raw = (os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON") or "").strip()
    if not raw:
        firebase_admin_error = "FIREBASE_SERVICE_ACCOUNT_JSON is not configured"
        return False
    try:
        import firebase_admin
        from firebase_admin import credentials, firestore, auth
        try:
            firebase_admin.get_app()
        except ValueError:
            try:
                service_data = json.loads(raw)
            except json.JSONDecodeError:
                # Also accept Base64-encoded JSON, if the environment value was encoded.
                service_data = json.loads(base64.b64decode(raw).decode("utf-8"))
            firebase_admin.initialize_app(credentials.Certificate(service_data))
        firebase_db = firestore.client()
        firebase_auth = auth
        firebase_firestore = firestore
        firebase_admin_error = None
        return True
    except Exception as exc:
        firebase_admin_error = f"Firebase Admin initialization failed: {type(exc).__name__}: {exc}"
        return False


def _razorpay_client():
    key_id = (os.getenv("RAZORPAY_KEY_ID") or os.getenv("Live_API_Key") or "").strip()
    key_secret = (os.getenv("RAZORPAY_KEY_SECRET") or os.getenv("Live_Key_Secret") or "").strip()
    if not key_id or not key_secret:
        raise HTTPException(status_code=503, detail="Razorpay Live API keys Render Environment में सेट नहीं हैं।")
    try:
        import razorpay
        return razorpay.Client(auth=(key_id, key_secret)), key_id, key_secret
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Razorpay SDK उपलब्ध नहीं है: {type(exc).__name__}")


def _wallet_uid(authorization: Optional[str]) -> str:
    if not _init_firebase_admin():
        raise HTTPException(status_code=503, detail="Firebase Admin तैयार नहीं है। Render Environment में FIREBASE_SERVICE_ACCOUNT_JSON जाँचें।")
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="कृपया पहले ऐप में लॉगिन करें।")
    token = authorization.split(" ", 1)[1].strip()
    try:
        decoded = firebase_auth.verify_id_token(token)
        return decoded["uid"]
    except Exception:
        raise HTTPException(status_code=401, detail="लॉगिन सत्र की पुष्टि नहीं हुई। कृपया दोबारा लॉगिन करें।")


class WalletOrderRequest(BaseModel):
    amount: int = Field(..., ge=1, le=100000)


class WalletVerifyRequest(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


@app.get("/wallet")
def get_wallet(authorization: Optional[str] = Header(default=None)):
    uid = _wallet_uid(authorization)
    user_ref = firebase_db.collection("users").document(uid)
    user_snap = user_ref.get()
    user_data = user_snap.to_dict() or {}
    wallet = int(user_data.get("wallet", 0) or 0)
    txs = []
    try:
        docs = user_ref.collection("walletTransactions").order_by("created", direction="DESCENDING").limit(50).stream()
        for doc in docs:
            d = doc.to_dict() or {}
            created = d.get("created")
            txs.append({
                "id": doc.id,
                "amount": int(d.get("amount", 0) or 0),
                "status": d.get("status", "success"),
                "payment_id": d.get("payment_id", ""),
                "created_at": created.isoformat() if hasattr(created, "isoformat") else None,
            })
    except Exception:
        # Balance remains available even if transaction history cannot be read.
        txs = []
    return {"wallet": wallet, "transactions": txs}


@app.post("/wallet/create-order")
def create_wallet_order(request: WalletOrderRequest, authorization: Optional[str] = Header(default=None)):
    uid = _wallet_uid(authorization)
    client, key_id, _ = _razorpay_client()
    amount_paise = int(request.amount) * 100
    receipt = "gn_" + secrets.token_hex(12)
    try:
        order = client.order.create(data={"amount": amount_paise, "currency": "INR", "receipt": receipt})
        order_id = order["id"]
        user_ref = firebase_db.collection("users").document(uid)
        existing_user = user_ref.get()
        existing_data = existing_user.to_dict() or {}
        user_ref.set({"wallet": int(existing_data.get("wallet", 0) or 0)}, merge=True)
        user_ref.collection("walletOrders").document(order_id).set({
            "amount": int(request.amount), "amount_paise": amount_paise,
            "currency": "INR", "status": "created", "created": firebase_firestore.SERVER_TIMESTAMP,
        })
        return {"key_id": key_id, "order_id": order_id, "amount": amount_paise, "currency": "INR", "name": "Graha Nakshatra"}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Razorpay order नहीं बन सका: {type(exc).__name__}: {exc}")


@app.post("/wallet/verify-payment")
def verify_wallet_payment(request: WalletVerifyRequest, authorization: Optional[str] = Header(default=None)):
    uid = _wallet_uid(authorization)
    client, _, key_secret = _razorpay_client()
    expected = hmac.new(
        key_secret.encode("utf-8"),
        f"{request.razorpay_order_id}|{request.razorpay_payment_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, request.razorpay_signature):
        raise HTTPException(status_code=400, detail="पेमेंट सिग्नेचर सही नहीं है। वॉलेट में पैसे नहीं जोड़े गए।")

    user_ref = firebase_db.collection("users").document(uid)
    order_ref = user_ref.collection("walletOrders").document(request.razorpay_order_id)
    try:
        order_snap = order_ref.get()
        if not order_snap.exists:
            raise HTTPException(status_code=404, detail="यह पेमेंट ऑर्डर आपके खाते में नहीं मिला।")
        order_data = order_snap.to_dict() or {}
        amount = int(order_data.get("amount", 0) or 0)
        amount_paise = int(order_data.get("amount_paise", 0) or 0)
        if amount < 1 or amount_paise != amount * 100:
            raise HTTPException(status_code=400, detail="पेमेंट राशि की पुष्टि नहीं हुई।")

        payment = client.payment.fetch(request.razorpay_payment_id)
        if payment.get("order_id") != request.razorpay_order_id or int(payment.get("amount", 0)) != amount_paise:
            raise HTTPException(status_code=400, detail="पेमेंट ऑर्डर या राशि मेल नहीं खाती।")
        if payment.get("status") == "authorized":
            client.payment.capture(request.razorpay_payment_id, amount_paise)
            payment = client.payment.fetch(request.razorpay_payment_id)
        if payment.get("status") != "captured":
            raise HTTPException(status_code=409, detail="पेमेंट अभी कैप्चर नहीं हुआ है। वॉलेट में राशि नहीं जोड़ी गई।")

        payment_ref = user_ref.collection("walletTransactions").document(request.razorpay_payment_id)

        @firebase_firestore.transactional
        def _credit(transaction):
            current_order = order_ref.get(transaction=transaction)
            if not current_order.exists:
                raise HTTPException(status_code=404, detail="पेमेंट ऑर्डर नहीं मिला।")
            current_data = current_order.to_dict() or {}
            current_user = user_ref.get(transaction=transaction)
            user_data = current_user.to_dict() or {}
            current_balance = int(user_data.get("wallet", 0) or 0)
            if current_data.get("status") == "paid":
                return current_balance
            new_balance = current_balance + amount
            transaction.set(user_ref, {"wallet": new_balance}, merge=True)
            transaction.update(order_ref, {
                "status": "paid", "payment_id": request.razorpay_payment_id,
                "paid_at": firebase_firestore.SERVER_TIMESTAMP,
            })
            transaction.set(payment_ref, {
                "amount": amount, "payment_id": request.razorpay_payment_id,
                "order_id": request.razorpay_order_id, "status": "success",
                "created": firebase_firestore.SERVER_TIMESTAMP,
            }, merge=True)
            return new_balance

        balance = _credit(firebase_db.transaction())
        return {"verified": True, "wallet": balance, "credited": amount}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"पेमेंट सत्यापन में समस्या: {type(exc).__name__}: {exc}")


# ---------------- App install files (PWA) ----------------
PWA_FILES = {"manifest.json": "application/manifest+json", "sw.js": "application/javascript",
             "icon-192.png": "image/png", "icon-512.png": "image/png"}


@app.get("/{name}")
def pwa_file(name: str):
    if name not in PWA_FILES:
        raise HTTPException(404, "Not Found")
    return FileResponse(Path(__file__).parent / name, media_type=PWA_FILES[name])
