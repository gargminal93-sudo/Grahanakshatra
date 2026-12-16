ग्रह नक्षत्र – प्रोजेक्ट पैकेज

इस ZIP में पूरी मौजूदा index.html ऐप और main.py backend रखे गए हैं। यह केवल लॉगिन पेज नहीं है। मौजूदा कोड में लॉगिन/साइनअप, Firebase Auth/Firestore integration, कुंडली, पंचांग और अन्य स्क्रीन मौजूद हैं।

चलाने के लिए (HP Windows laptop):
1) ZIP को एक नए फोल्डर में Extract करें।
2) Python 3.10+ इंस्टॉल हो और Terminal/PowerShell में इस फोल्डर पर जाएँ।
3) चलाएँ: python -m venv .venv
4) Windows: .venv\Scripts\activate
5) चलाएँ: pip install -r requirements.txt
6) चलाएँ: uvicorn main:app --reload --host 127.0.0.1 --port 8000
7) Chrome में खोलें: http://127.0.0.1:8000

Firebase:
- index.html में window.FBC नाम से Firebase Web config पहले से सेट है। यह Firebase project configuration है, Admin private key नहीं।
- Firebase Console > Authentication में Email/Password और Google providers चालू होने चाहिए।
- Authentication > Settings > Authorized domains में localhost (और deploy होने पर अपना domain) जोड़ें।
- Firestore database और security rules सही होने चाहिए।
- पुराने Firebase users तभी उपलब्ध होंगे जब यही वही Firebase project config हो।

Backend Environment Variables (Render/hosting):
- GEMINI_API_KEY: AI chat/AI features के लिए
- FIREBASE_SERVICE_ACCOUNT_JSON: Firebase Admin service-account JSON (इसे सार्वजनिक न करें)
- RAZORPAY_KEY_ID और RAZORPAY_KEY_SECRET: भुगतान के लिए; केवल सुरक्षित hosting environment में रखें
- GEMINI_MODEL वैकल्पिक है

महत्वपूर्ण:
- API keys, service-account JSON, Razorpay secret को GitHub या इस ZIP में न डालें।
- यह package source-code baseline है; Firebase provider settings, Firestore rules, Gemini, Razorpay और production hosting को अपने accounts में verify/configure करना होगा।
- AstroSage के ब्रांड, proprietary assets या उनके exact text/code की नकल नहीं की गई है; layout/features से प्रेरित स्वतंत्र implementation है।
