ग्रह नक्षत्र – Reference Complete Build

इस पैकेज में मौजूदा ग्रह नक्षत्र प्रोजेक्ट का फ्रंटएंड और FastAPI बैकएंड है। होम स्क्रीन और सेवा-लेआउट AstroSage वेबसाइट से मिली सार्वजनिक स्क्रीन/वेबसाइट संरचना को देखकर स्वतंत्र रूप से व्यवस्थित किए गए हैं; AstroSage का निजी सर्वर या उसका गणना इंजन इसमें शामिल नहीं है।

मुख्य शामिल हिस्से
- ग्रह नक्षत्र नाम और इंडिगो/टील थीम वाला मोबाइल-फ्रेंडली UI।
- Firebase Email/Password और Google sign-in का मौजूदा फ्रंटएंड कोड।
- Swiss Ephemeris आधारित /kundli गणना: लग्न, चंद्र राशि, नक्षत्र, ग्रह, भाव और विम्शोत्तरी दशा।
- /panchang: तिथि, नक्षत्र, योग, करण, सूर्योदय/सूर्यास्त, राहु काल, अभिजीत, गुलिक, यमगण्ड, होरा और चौघड़िया।
- शहर खोज /cities, AI /ask, मुहूर्त /muhurat, वॉलेट और Razorpay backend routes।
- कुंडली रिपोर्ट का प्रिंट/Save as PDF विकल्प।
- PWA manifest, service worker और app icons।

Windows पर चलाने का तरीका
1. ZIP को एक नए फोल्डर में Extract करें।
2. उसी फोल्डर में PowerShell खोलें।
3. चलाएँ: python -m venv .venv
4. चलाएँ: .venv\Scripts\activate
5. चलाएँ: pip install -r requirements.txt
6. Render/लोकल environment में आवश्यक keys सेट करें (नीचे देखें)।
7. चलाएँ: uvicorn main:app --reload --host 127.0.0.1 --port 8000
8. Chrome में http://127.0.0.1:8000 खोलें।

जरूरी environment variables
- GEMINI_API_KEY: AI उत्तरों के लिए।
- FIREBASE_SERVICE_ACCOUNT_JSON: Firebase Admin service-account JSON; इसे private रखें।
- RAZORPAY_KEY_ID और RAZORPAY_KEY_SECRET: Razorpay payment verification के लिए; secret केवल server environment में रखें।
- GEMINI_MODEL वैकल्पिक है।

जरूरी बातें
- Firebase Web config index.html में पहले से मौजूद है; Firebase Console में Email/Password और Google providers, Firestore और Authorized domains सही होने चाहिए।
- Firebase Admin, Gemini और Razorpay तभी काम करेंगे जब संबंधित server secrets और account settings सही हों। इस पैकेज से आपके Render/Firebase/Razorpay खातों पर live deployment या payment का परीक्षण नहीं किया गया है।
- कुंडली PDF का बटन ब्राउज़र की Print window खोलता है; वहाँ “Save as PDF” चुनें। यह अभी AstroSage जैसी 56-पेज रिपोर्ट नहीं है; इसमें उपलब्ध वास्तविक गणना डेटा शामिल है।
- असली कुंडली गणना के लिए जन्म स्थान से मिले latitude/longitude और timezone का उपयोग होता है।
- AstroSage की निजी backend APIs, source code, API keys या proprietary calculation service शामिल नहीं हैं।

सुरक्षा
API keys, Firebase service-account JSON और Razorpay secret को GitHub या सार्वजनिक ZIP में न डालें। .env.example केवल खाली नमूना है।
