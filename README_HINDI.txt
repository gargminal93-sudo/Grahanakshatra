ग्रह नक्षत्र — नया ऐप प्रोजेक्ट

यह नया फ्रंटएंड है। पुराने index.html को इसमें कॉपी नहीं किया गया है।
इस प्रोजेक्ट में:
- नया responsive Hindi dashboard और login/signup UI
- Firebase Email/Password और Google login (उसी Firebase project की web config)
- जन्म स्थान खोजकर Swiss Ephemeris आधारित कुंडली API
- पंचांग, AI ज्योतिषी, राशिफल, हस्तरेखा और मुहूर्त स्क्रीन
- Firebase ID token के साथ Razorpay wallet API integration

फोल्डर में index.html और main.py एक ही स्तर पर रखें। Render पर Python Web Service के लिए:
Build Command: pip install -r requirements.txt
Start Command: uvicorn main:app --host 0.0.0.0 --port $PORT

Render Environment में सुरक्षित रूप से ये secrets/config सेट करने होंगे:
GEMINI_API_KEY
FIREBASE_SERVICE_ACCOUNT_JSON
RAZORPAY_KEY_ID
RAZORPAY_KEY_SECRET

Firebase Auth Console में Email/Password और Google providers enable होने चाहिए।
Firebase Web API config फ्रंटएंड में है; यह public client config है, service-account private key नहीं।
FIREBASE_SERVICE_ACCOUNT_JSON को कभी index.html में न डालें।

महत्वपूर्ण सीमाएँ:
- वास्तविक AI उत्तर के लिए GEMINI_API_KEY आवश्यक है।
- वॉलेट के लिए Firebase Admin service account और Razorpay live/test keys आवश्यक हैं।
- Google login के लिए Firebase Authentication में Authorized domains में Render का domain जोड़ना होगा।
- अभी ऐप में AstroSage की तरह पूरा 50+ पेज PDF report generator, guna milan, astrologer booking/call/video, notifications, subscription/paywall और production-grade kundli chart navigation शामिल नहीं हैं। ये अगले development चरण हैं; इन्हें चालू होने का दावा नहीं किया गया है।
- यह स्वतंत्र नया UI है, AstroSage का proprietary source/code नहीं।
