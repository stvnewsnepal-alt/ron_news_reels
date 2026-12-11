# Tech Information Video Automation

यो project ले हरेक दिन नेपाल समय बिहान ७:०० र बेलुका ७:०० बजे एउटा नेपाली Tech YouTube Short बनाउँछ र upload गर्छ।

## GitHub Secrets (पहिलेको YouTube OAuth नै)
Repository → Settings → Secrets and variables → Actions → Repository secrets मा:
- GEMINI_API_KEY
- YT_CLIENT_ID
- YT_CLIENT_SECRET
- YT_REFRESH_TOKEN

Variables (ऐच्छिक):
- GEMINI_MODEL = gemini-2.5-flash
- UPLOAD_PRIVACY = public
- CHANNEL_NAME = तपाईंको Tech Channel नाम

## महत्त्वपूर्ण
1. पहिलेको OAuth refresh token मा YouTube Data API v3 को upload अनुमति हुनुपर्छ।
2. `UPLOAD_PRIVACY` लाई सुरुमा `private` राखेर परीक्षण गर्नुहोस्; ठीक भएपछि `public` बनाउनुहोस्।
3. GitHub Actions schedule UTC मा हुन्छ: 01:15 र 13:15 UTC = नेपाल समय 07:00 र 19:00।
4. GitHub Free plan मा Actions usage limit हुन्छ; FFmpeg rendering ले केही minutes खर्च गर्छ।
5. Gemini Free tier को quota/model availability परिवर्तन हुन सक्छ। API billing enable नगर्नुहोस्; quota सकिएमा त्यो run असफल हुन सक्छ।
6. Edge TTS unofficial online service हो; internet उपलब्ध हुनुपर्छ।
7. Shorts को thumbnail छनोट YouTube मा फरक हुन सक्छ। पहिलो frame नै custom cover-जस्तो बनाइएको छ; Shorts का लागि API बाट custom thumbnail सेट गर्न सकिने सुविधा सबै channel मा उपलब्ध हुँदैन।
8. यो code ले कसैको account/device मा प्रवेश गर्ने hacking steps बनाउँदैन; सुरक्षित educational tech explainers बनाउँछ।
