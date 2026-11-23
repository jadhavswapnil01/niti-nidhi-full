"""What the assistant knows about using Niti Nidhi and common government services, in English, Hindi and Marathi.

Each entry has example questions (used to find it, in any of the three languages) and an answer per language.
`phone` is the answer read out on the phone line, where the entry's app answer would not fit ("open Complaints").
`needs`: the note is only used when the question has one of these words.
Keep answers short, plain and only state facts that are true for this app and Maharashtra.
"""

HELP = [
    {
        'id': 'file_complaint',
        'phone': {
            'english': 'You can file a complaint on this call: press 9 for the main menu, then 2, then 1. Say what the problem '
                       'is and in which village; you get a complaint number, also by SMS. The Niti Nidhi app takes complaints too.',
            'hindi': 'इसी कॉल पर शिकायत दर्ज हो सकती है: मुख्य मेनू के लिए 9 दबाइए, फिर 2, फिर 1। समस्या और गांव का नाम बताइए; '
                     'आपको शिकायत नंबर मिलेगा, जो एस एम एस से भी आएगा। नीति निधि ऐप से भी शिकायत दर्ज कर सकते हैं।',
            'marathi': 'याच कॉलवर तक्रार नोंदवता येते: मुख्य मेनूसाठी 9 दाबा, मग 2, मग 1. समस्या आणि गावाचे नाव सांगा; तुम्हाला '
                       'तक्रार क्रमांक मिळेल, तो एस एम एस नेही येईल. नीती निधी ॲपमधूनही तक्रार नोंदवता येते.',
        },
        'needs': ['complain', 'shikayat', 'takrar', 'problem', 'report', 'ticket', 'शिकायत', 'तक्रार', 'समस्या', 'कंप्लेंट', 'कम्प्लेंट'],
        'q': ['How do I file a complaint?', 'report a problem in my village', 'complaint about water, road or electricity',
              'शिकायत कैसे दर्ज करें?', 'गांव की समस्या की शिकायत करनी है', 'तक्रार कशी नोंदवायची?', 'गावातील समस्येची तक्रार करायची आहे'],
        'a': {
            'english': 'Open Complaints on the home screen and tap Report a problem. Write a short title and say where the problem is and '
                       'since when. The app suggests the type of problem and shows if neighbours already reported it, so you can tap '
                       '"This affects me too" instead of filing again. You can add up to 3 photos. You get a ticket number '
                       '(like GP-2026-001) and an update at every step. Village complaints go to your Gram Panchayat, town '
                       'complaints to the Zilla Parishad.',
            'hindi': 'होम स्क्रीन पर शिकायतें खोलें और "समस्या दर्ज करें" दबाएं। छोटा शीर्षक लिखें और बताएं कि समस्या कहाँ है और कब से है। '
                     'ऐप समस्या का प्रकार सुझाता है और दिखाता है कि पड़ोसियों ने इसे पहले से दर्ज किया है या नहीं, ताकि आप दोबारा दर्ज करने '
                     'के बजाय "मुझे भी यह समस्या है" दबा सकें। आप 3 फोटो तक जोड़ सकते हैं। आपको एक टिकट नंबर (जैसे GP-2026-001) मिलता है '
                     'और हर कदम पर सूचना मिलती है। गांव की शिकायतें ग्राम पंचायत को और शहर की शिकायतें जिला परिषद को जाती हैं।',
            'marathi': 'होम स्क्रीनवर तक्रारी उघडा आणि "तक्रार नोंदवा" दाबा. छोटे शीर्षक लिहा आणि समस्या कुठे आहे व कधीपासून आहे ते सांगा. '
                       'अॅप समस्येचा प्रकार सुचवते आणि शेजाऱ्यांनी ती आधीच नोंदवली आहे का ते दाखवते, म्हणजे पुन्हा तक्रार करण्याऐवजी '
                       'तुम्ही "मलाही हा त्रास आहे" दाबू शकता. 3 फोटोपर्यंत जोडता येतात. तुम्हाला तिकीट क्रमांक (उदा. GP-2026-001) मिळतो '
                       'आणि प्रत्येक टप्प्यावर कळवले जाते. गावातील तक्रारी ग्रामपंचायतीकडे आणि शहरातील तक्रारी जिल्हा परिषदेकडे जातात.',
        },
    },
    {
        'id': 'track_complaint',
        'phone': {
            'english': 'To hear the status of complaints made from this phone number, press 9 for the main menu, then 2, then 2. '
                       'Every complaint has a deadline by urgency: critical 1 day, high 3 days, medium 7 days, low 14 days.',
            'hindi': 'इस फोन नंबर से दर्ज शिकायतों की स्थिति सुनने के लिए मुख्य मेनू के लिए 9 दबाइए, फिर 2, फिर 2। हर शिकायत की '
                     'गंभीरता के हिसाब से समय-सीमा होती है: अति गंभीर 1 दिन, गंभीर 3 दिन, सामान्य 7 दिन, कम 14 दिन।',
            'marathi': 'या फोन नंबरवरून नोंदवलेल्या तक्रारींची स्थिती ऐकण्यासाठी मुख्य मेनूसाठी 9 दाबा, मग 2, मग 2. प्रत्येक '
                       'तक्रारीला तातडीनुसार मुदत असते: अति तातडीची 1 दिवस, तातडीची 3 दिवस, मध्यम 7 दिवस, कमी 14 दिवस.',
        },
        'needs': ['complain', 'shikayat', 'takrar', 'problem', 'report', 'ticket', 'शिकायत', 'तक्रार', 'समस्या', 'कंप्लेंट', 'कम्प्लेंट', 'status', 'track', 'स्थिति', 'स्थिती'],
        'q': ['How can I check my complaint status?', 'when will my complaint be solved', 'track complaint ticket number',
              'मेरी शिकायत की स्थिति कैसे देखें?', 'शिकायत कब तक हल होगी', 'माझ्या तक्रारीची स्थिती कशी पाहायची?', 'तक्रार कधी सुटेल'],
        'a': {
            'english': 'Open Complaints to see each of your complaints and its stage: Registered, In progress or Resolved. Every '
                       'complaint gets a deadline from its urgency: critical 1 day, high 3 days, medium 7 days, low 14 days. You can '
                       'also track any complaint with its ticket number, and you get a notification whenever it moves.',
            'hindi': 'शिकायतें खोलकर अपनी हर शिकायत और उसका चरण देखें: दर्ज, काम जारी, या हल। हर शिकायत की जरूरत के हिसाब से समय-सीमा '
                     'होती है: अति गंभीर 1 दिन, गंभीर 3 दिन, सामान्य 7 दिन, कम 14 दिन। टिकट नंबर से किसी भी शिकायत को ट्रैक कर सकते '
                     'हैं, और हर बदलाव पर आपको सूचना मिलती है।',
            'marathi': 'तक्रारी उघडून तुमची प्रत्येक तक्रार आणि तिचा टप्पा पहा: नोंदवली, काम सुरू, किंवा सुटली. प्रत्येक तक्रारीला तातडीनुसार '
                       'मुदत असते: अति तातडीची 1 दिवस, तातडीची 3 दिवस, मध्यम 7 दिवस, कमी 14 दिवस. तिकीट क्रमांकाने कोणतीही तक्रार '
                       'पाहता येते आणि प्रत्येक बदलावर तुम्हाला सूचना मिळते.',
        },
    },
    {
        'id': 'not_resolved',
        'needs': ['complain', 'shikayat', 'takrar', 'problem', 'report', 'ticket', 'शिकायत', 'तक्रार', 'समस्या', 'कंप्लेंट', 'कम्प्लेंट', 'reopen', 'not solved', 'not fixed'],
        'q': ['My complaint was not solved on time', 'complaint closed but problem still there', 'reopen complaint',
              'शिकायत समय पर हल नहीं हुई', 'शिकायत बंद हो गई पर समस्या बाकी है', 'तक्रार वेळेत सुटली नाही', 'तक्रार बंद झाली पण समस्या तशीच आहे'],
        'a': {
            'english': 'If the deadline passes, the complaint is sent up to the Zilla Parishad automatically and you are told. When '
                       'it is marked resolved you can rate the work. If the problem is not really fixed, open the complaint and tap '
                       '"Reopen complaint" within 14 days.',
            'hindi': 'अगर समय-सीमा निकल जाए, तो शिकायत अपने आप जिला परिषद को भेज दी जाती है और आपको बताया जाता है। हल होने के बाद आप काम '
                     'को रेटिंग दे सकते हैं। अगर समस्या सच में ठीक नहीं हुई, तो 14 दिन के अंदर शिकायत खोलकर "शिकायत फिर से खोलें" दबाएं।',
            'marathi': 'मुदत संपली तर तक्रार आपोआप जिल्हा परिषदेकडे पाठवली जाते आणि तुम्हाला कळवले जाते. तक्रार सुटल्यावर तुम्ही कामाला '
                       'रेटिंग देऊ शकता. समस्या खरोखर दुरुस्त झाली नसेल तर 14 दिवसांच्या आत तक्रार उघडून "तक्रार पुन्हा उघडा" दाबा.',
        },
    },
    {
        'id': 'verify_certificate',
        'needs': ['certif', 'praman', 'dakhl', 'dakhal', 'qr', 'प्रमाण', 'दाखल', 'सर्टिफ'],
        'q': ['How do I check if a certificate is genuine?', 'verify certificate QR code', 'my certificates',
              'प्रमाणपत्र असली है या नहीं कैसे जांचें?', 'मेरे प्रमाणपत्र कहाँ हैं', 'प्रमाणपत्र खरे आहे का कसे तपासायचे?', 'माझी प्रमाणपत्रे कुठे आहेत'],
        'a': {
            'english': 'Certificates issued through Niti Nidhi carry a QR code. Scan it with any phone camera to open the official '
                       'verification page, which shows whether it is valid, expired or cancelled. Your own certificates are under '
                       'Documents in the app.',
            'hindi': 'नीति निधि से जारी प्रमाणपत्रों पर QR कोड होता है। किसी भी फोन कैमरे से उसे स्कैन करें, आधिकारिक जांच पेज खुलेगा जो '
                     'बताता है कि प्रमाणपत्र मान्य है, समाप्त हो गया है या रद्द है। आपके अपने प्रमाणपत्र ऐप में दस्तावेज़ में हैं।',
            'marathi': 'नीती निधीमधून दिलेल्या प्रमाणपत्रांवर QR कोड असतो. कोणत्याही फोनच्या कॅमेऱ्याने तो स्कॅन करा, अधिकृत तपासणी पान '
                       'उघडेल जे प्रमाणपत्र वैध आहे, मुदत संपली आहे की रद्द आहे ते दाखवते. तुमची प्रमाणपत्रे अॅपमध्ये दस्तऐवज विभागात आहेत.',
        },
    },
    {
        'id': 'income_caste_certificate',
        # only when a certificate is asked about (not "money every year for farmers")
        'needs': ['certif', 'praman', 'dakhl', 'dakhal', 'प्रमाण', 'दाखल', 'सर्टिफ'],
        'q': ['How do I get an income certificate?', 'caste certificate', 'domicile certificate', 'non creamy layer certificate',
              'आय प्रमाणपत्र कैसे बनवाएं?', 'जाति प्रमाणपत्र कैसे मिलेगा', 'उत्पन्नाचा दाखला कसा काढायचा?', 'जातीचा दाखला',
              'अधिवास प्रमाणपत्र', 'डोमिसाईल दाखला'],
        'a': {
            'english': 'In Maharashtra, income, caste, domicile and non-creamy-layer certificates are issued by the Tahsildar or SDO '
                       'office. Apply online on the Aaple Sarkar portal (aaplesarkar.mahaonline.gov.in) or at an Aaple Sarkar Seva '
                       'Kendra near you. Usually needed: Aadhaar, ration card, address proof and a photo; the portal lists the '
                       'exact documents and fee for each certificate.',
            'hindi': 'महाराष्ट्र में आय, जाति, अधिवास (डोमिसाइल) और नॉन-क्रीमी लेयर प्रमाणपत्र तहसीलदार या SDO कार्यालय जारी करता है। '
                     'आपले सरकार पोर्टल (aaplesarkar.mahaonline.gov.in) पर ऑनलाइन या नजदीकी आपले सरकार सेवा केंद्र पर आवेदन करें। '
                     'आमतौर पर आधार, राशन कार्ड, पते का प्रमाण और फोटो लगते हैं; हर प्रमाणपत्र के सही दस्तावेज़ और शुल्क पोर्टल पर दिए हैं।',
            'marathi': 'महाराष्ट्रात उत्पन्नाचा, जातीचा, अधिवास (डोमिसाईल) आणि नॉन-क्रिमीलेयर दाखले तहसीलदार किंवा SDO कार्यालय देते. '
                       'आपले सरकार पोर्टलवर (aaplesarkar.mahaonline.gov.in) ऑनलाइन किंवा जवळच्या आपले सरकार सेवा केंद्रात अर्ज करा. '
                       'साधारणपणे आधार, रेशन कार्ड, पत्त्याचा पुरावा आणि फोटो लागतो; प्रत्येक दाखल्याची नेमकी कागदपत्रे व शुल्क पोर्टलवर दिलेले आहे.',
        },
    },
    {
        'id': 'documents_common',
        'phone': {
            'english': 'Most schemes ask for: Aadhaar card, ration card, a bank passbook for an account linked to Aadhaar, a passport '
                       'photo, an income certificate, a caste certificate for reserved categories, residence proof and, for '
                       'farmers, the 7/12 and 8-A extracts. For the documents of one scheme, ask about it by name.',
            'hindi': 'ज्यादातर योजनाओं में ये लगते हैं: आधार कार्ड, राशन कार्ड, आधार से जुड़े खाते की बैंक पासबुक, पासपोर्ट फोटो, आय '
                     'प्रमाणपत्र, आरक्षित वर्ग के लिए जाति प्रमाणपत्र, निवास प्रमाण, और किसानों के लिए 7/12 और 8-अ उतारा। किसी एक '
                     'योजना के दस्तावेज़ जानने के लिए उसका नाम लेकर पूछिए।',
            'marathi': 'बहुतेक योजनांसाठी हे लागते: आधार कार्ड, रेशन कार्ड, आधारशी जोडलेल्या खात्याचे बँक पासबुक, पासपोर्ट फोटो, '
                       'उत्पन्नाचा दाखला, राखीव प्रवर्गासाठी जातीचा दाखला, रहिवासी पुरावा, आणि शेतकऱ्यांसाठी 7/12 व 8-अ उतारा. एखाद्या '
                       'योजनेची कागदपत्रे जाणून घेण्यासाठी तिचे नाव घेऊन विचारा.',
        },
        'needs': ['document', 'paper', 'kagad', 'kagaz', 'dastavej', 'दस्तावेज', 'कागज', 'कागद', 'डॉक्युमेंट', 'डॉक्यूमेंट'],
        'q': ['Which documents are needed for schemes?', 'what papers do I need to apply', 'documents required',
              'योजना के लिए कौन से दस्तावेज़ चाहिए?', 'आवेदन के लिए कागज़', 'योजनेसाठी कोणती कागदपत्रे लागतात?', 'अर्जासाठी कागदपत्रे'],
        'a': {
            'english': 'Most schemes ask for: Aadhaar card, ration card, a bank passbook for an account linked to Aadhaar, a passport '
                       'photo, an income certificate, a caste certificate (for reserved categories), residence proof and, for '
                       'farmers, the 7/12 extract and 8-A. Every scheme page in the app lists its own documents.',
            'hindi': 'ज्यादातर योजनाओं में ये लगते हैं: आधार कार्ड, राशन कार्ड, आधार से जुड़े खाते की बैंक पासबुक, पासपोर्ट फोटो, आय '
                     'प्रमाणपत्र, जाति प्रमाणपत्र (आरक्षित वर्ग के लिए), निवास प्रमाण और किसानों के लिए 7/12 उतारा व 8-अ। ऐप में हर '
                     'योजना के पेज पर उसके दस्तावेज़ दिए हैं।',
            'marathi': 'बहुतेक योजनांसाठी हे लागते: आधार कार्ड, रेशन कार्ड, आधारशी जोडलेल्या खात्याचे बँक पासबुक, पासपोर्ट फोटो, उत्पन्नाचा '
                       'दाखला, जातीचा दाखला (राखीव प्रवर्गासाठी), रहिवासी पुरावा आणि शेतकऱ्यांसाठी 7/12 उतारा व 8-अ. अॅपमधील प्रत्येक '
                       'योजनेच्या पानावर तिची कागदपत्रे दिलेली आहेत.',
        },
    },
    {
        'id': 'emergency',
        # only for emergencies and helplines (not "help for widows", "pmay")
        'needs': ['emergency', 'emergancy', 'ambulance', 'police', 'helpline', 'help line', 'fire', 'accident', '112', '108', '181', '1098', 'aapat', 'apatkal', 'आपात', 'आपत्', 'आणीबाणी', 'एम्बुलें', 'एंबुलें', 'अॅम्ब्युल', 'रुग्णवाहिका', 'पुलिस', 'पोलीस', 'पोलिस', 'हेल्पलाइन', 'हेल्पलाईन', 'अग्निशमन', 'दुर्घटना', 'अपघात'],
        'q': ['emergency number', 'ambulance number', 'police helpline', 'women helpline', 'आपातकालीन नंबर', 'एम्बुलेंस का नंबर',
              'आपत्कालीन क्रमांक', 'रुग्णवाहिका क्रमांक'],
        'a': {
            'english': 'For any emergency call 112 (police, fire, ambulance). Ambulance: 108. Women helpline: 181. Child helpline: '
                       '1098. Disaster control room: 1077. Cyber fraud: 1930. All numbers are in Helpline in the app.',
            'hindi': 'किसी भी आपात स्थिति में 112 पर कॉल करें (पुलिस, अग्निशमन, एम्बुलेंस)। एम्बुलेंस: 108। महिला हेल्पलाइन: 181। बाल '
                     'हेल्पलाइन: 1098। आपदा नियंत्रण कक्ष: 1077। साइबर धोखाधड़ी: 1930। सभी नंबर ऐप के हेल्पलाइन में हैं।',
            'marathi': 'कोणत्याही आणीबाणीत 112 वर कॉल करा (पोलीस, अग्निशमन, रुग्णवाहिका). रुग्णवाहिका: 108. महिला हेल्पलाइन: 181. बाल '
                       'हेल्पलाइन: 1098. आपत्ती नियंत्रण कक्ष: 1077. सायबर फसवणूक: 1930. सर्व क्रमांक अॅपमधील हेल्पलाइनमध्ये आहेत.',
        },
    },
    {
        'id': 'fraud',
        'q': ['Someone asked me for money to get a scheme', 'asked for OTP on phone', 'is this call fraud', 'lost money online',
              'योजना के लिए किसी ने पैसे मांगे', 'फोन पर OTP मांगा', 'योजनेसाठी पैसे मागितले', 'फोनवर OTP मागितला'],
        # only when someone is asking for money or secrets, or money was lost (not "I need money for a house")
        'needs': ['otp', 'fraud', 'cheat', 'scam', 'bribe', 'ask', 'demand', 'lost', 'pin', 'password', 'fake', 'call',
                  'मांग', 'मांगे', 'मागित', 'मागत', 'मागितल', 'फसव', 'धोखा', 'ठग', 'रिश्वत', 'लाच', 'गेले', 'गए', 'फोन', 'कॉल',
                  'पासवर्ड', 'ओटीपी', 'फ्रॉड'],
        'a': {
            'english': 'Never share an OTP, your bank PIN or password with anyone, and never pay anyone to "approve" a scheme: '
                       'government schemes do not charge such fees. Apply only on official portals or at government offices. If '
                       'you lost money online, call 1930 at once or report it on cybercrime.gov.in.',
            'hindi': 'कभी भी किसी को OTP, बैंक PIN या पासवर्ड न बताएं, और योजना "मंजूर" करवाने के लिए किसी को पैसे न दें: सरकारी योजनाएं ऐसा '
                     'कोई शुल्क नहीं लेतीं। सिर्फ सरकारी पोर्टल या सरकारी कार्यालय में आवेदन करें। अगर ऑनलाइन पैसे गए हैं, तो तुरंत 1930 '
                     'पर कॉल करें या cybercrime.gov.in पर शिकायत करें।',
            'marathi': 'कोणालाही OTP, बँक PIN किंवा पासवर्ड सांगू नका, आणि योजना "मंजूर" करण्यासाठी कोणालाही पैसे देऊ नका: सरकारी योजना असे '
                       'शुल्क घेत नाहीत. फक्त अधिकृत पोर्टलवर किंवा सरकारी कार्यालयात अर्ज करा. ऑनलाइन पैसे गेले असतील तर लगेच 1930 वर '
                       'कॉल करा किंवा cybercrime.gov.in वर तक्रार करा.',
        },
    },
    {
        'id': 'profile_matching',
        'phone': {
            'english': 'If this phone number is registered in the Niti Nidhi app and the profile is filled, answers on this line '
                       'check each scheme against that profile. Otherwise ask about a scheme, or say who it is for, like a '
                       'farmer, a widow or a student.',
            'hindi': 'अगर यह फोन नंबर नीति निधि ऐप में दर्ज है और प्रोफ़ाइल भरी है, तो इस लाइन पर जवाब उसी प्रोफ़ाइल के हिसाब से योजनाएं '
                     'जांचते हैं। नहीं तो किसी योजना के बारे में पूछिए, या बताइए कि किसके लिए चाहिए, जैसे किसान, विधवा या विद्यार्थी।',
            'marathi': 'हा फोन नंबर नीती निधी ॲपमध्ये नोंदवलेला असेल आणि प्रोफाइल भरलेली असेल, तर या लाइनवरची उत्तरे त्या प्रोफाइलनुसार '
                       'योजना तपासतात. नाहीतर एखाद्या योजनेबद्दल विचारा, किंवा कोणासाठी हवी ते सांगा, जसे शेतकरी, विधवा किंवा विद्यार्थी.',
        },
        # only "which schemes fit me" (not a question naming a scheme, like "gharkul yojana")
        'needs': ['eligib', 'qualif', 'for me', 'suit', 'match', 'profile', 'which scheme', 'what scheme', 'can i get', 'patra', 'mere liye', 'mujhe kaun', 'majhyasathi', 'mala konty', 'kaun si yojana', 'konsi yojana', 'पात्र', 'मेरे लिए', 'मुझे कौन', 'किन योजना', 'कौन सी योजना', 'कौनसी योजना', 'माझ्यासाठी', 'मला कोणत्या', 'कोणत्या योजना', 'मला कुठल्या', 'प्रोफाइल', 'प्रोफ़ाइल'],
        'q': ['Which schemes am I eligible for?', 'schemes for me', 'how does the app know which schemes suit me',
              'मैं किन योजनाओं के लिए पात्र हूँ?', 'मेरे लिए योजनाएं', 'मी कोणत्या योजनांसाठी पात्र आहे?', 'माझ्यासाठी योजना'],
        'a': {
            'english': 'Fill your profile once (age, gender, income, category, occupation, district). The app then checks each '
                       'scheme\'s rules and marks it "You qualify" or "You may qualify", and hides schemes you cannot get. When a '
                       'new matching scheme is added you get an alert. See "Schemes for you" on the home screen.',
            'hindi': 'एक बार अपनी प्रोफ़ाइल भरें (उम्र, लिंग, आय, वर्ग, व्यवसाय, जिला)। ऐप हर योजना के नियम जांचकर बताता है "आप पात्र हैं" या '
                     '"आप पात्र हो सकते हैं", और जो योजनाएं आपको नहीं मिल सकतीं उन्हें छिपा देता है। नई मेल खाती योजना आने पर आपको सूचना '
                     'मिलती है। होम स्क्रीन पर "आपके लिए योजनाएं" देखें।',
            'marathi': 'एकदा तुमची प्रोफाइल भरा (वय, लिंग, उत्पन्न, प्रवर्ग, व्यवसाय, जिल्हा). अॅप प्रत्येक योजनेचे नियम तपासून "तुम्ही पात्र '
                       'आहात" किंवा "तुम्ही पात्र असू शकता" असे दाखवते आणि जी योजना मिळू शकत नाही ती लपवते. नवीन जुळणारी योजना आली की '
                       'तुम्हाला सूचना मिळते. होम स्क्रीनवर "तुमच्यासाठी योजना" पहा.',
        },
    },
    {
        'id': 'jobs',
        'phone': {
            'english': 'Job openings from your Gram Panchayat and the Zilla Parishad are listed in the Niti Nidhi app under Jobs, '
                       'where you can apply and follow your application. You can also ask at the Gram Panchayat office.',
            'hindi': 'आपकी ग्राम पंचायत और जिला परिषद की नौकरियां नीति निधि ऐप में नौकरियां विभाग में दिखती हैं, वहीं आवेदन करके उसकी '
                     'स्थिति देख सकते हैं। ग्राम पंचायत कार्यालय में भी पूछ सकते हैं।',
            'marathi': 'तुमच्या ग्रामपंचायत आणि जिल्हा परिषदेच्या नोकऱ्या नीती निधी ॲपमध्ये नोकऱ्या विभागात दिसतात, तिथेच अर्ज करून '
                       'त्याची स्थिती पाहता येते. ग्रामपंचायत कार्यालयातही विचारू शकता.',
        },
        'q': ['How do I apply for a job posted by the panchayat?', 'job vacancies in my village', 'my job application status',
              'पंचायत की नौकरी के लिए आवेदन कैसे करें?', 'गांव में नौकरी', 'ग्रामपंचायतीच्या नोकरीसाठी अर्ज कसा करायचा?', 'गावातील नोकऱ्या'],
        # only when the question is about a job (not any "scheme for farmers")
        'needs': ['job', 'vacanc', 'naukri', 'nokri', 'bharti', 'resume', 'नौकरी', 'नोकरी', 'नोकऱ्या', 'भरती', 'रिक्त', 'जॉब'],
        'a': {
            'english': 'Open Jobs to see openings posted by your Gram Panchayat and the Zilla Parishad. Tap a job, read who can apply '
                       'and press Apply now; you can add a short note and your resume. Follow your applications under My '
                       'applications; you are notified when you are shortlisted or selected.',
            'hindi': 'नौकरियां खोलें, वहां आपकी ग्राम पंचायत और जिला परिषद की निकली नौकरियां दिखेंगी। नौकरी पर टैप करें, कौन आवेदन कर सकता है '
                     'पढ़ें और "अभी आवेदन करें" दबाएं; छोटा नोट और अपना रिज्यूमे जोड़ सकते हैं। "मेरे आवेदन" में स्थिति देखें; शॉर्टलिस्ट या '
                     'चयन होने पर सूचना मिलती है।',
            'marathi': 'नोकऱ्या उघडा, तिथे तुमच्या ग्रामपंचायत आणि जिल्हा परिषदेच्या जागा दिसतील. नोकरीवर टॅप करा, कोण अर्ज करू शकतो ते वाचा '
                       'आणि "आत्ता अर्ज करा" दाबा; छोटी टीप आणि तुमचा रिझ्युमे जोडता येतो. "माझे अर्ज" मध्ये स्थिती पहा; निवड यादीत किंवा '
                       'निवड झाल्यावर सूचना मिळते.',
        },
    },
    {
        'id': 'about',
        'phone': {
            'english': 'On this Niti Nidhi phone line you can ask about government schemes, services and documents, file a '
                       'complaint about a problem in your village and hear its status. The Niti Nidhi app does all this too.',
            'hindi': 'नीति निधि की इस फोन लाइन पर आप सरकारी योजनाओं, सेवाओं और दस्तावेज़ों के बारे में पूछ सकते हैं, गांव की समस्या की '
                     'शिकायत दर्ज कर सकते हैं और उसकी स्थिति सुन सकते हैं। नीति निधि ऐप में भी यह सब होता है।',
            'marathi': 'नीती निधीच्या या फोन लाइनवर तुम्ही सरकारी योजना, सेवा आणि कागदपत्रांबद्दल विचारू शकता, गावातील समस्येची तक्रार '
                       'नोंदवू शकता आणि तिची स्थिती ऐकू शकता. नीती निधी ॲपमध्येही हे सर्व करता येते.',
        },
        'needs': ['app', 'niti', 'help', 'नीति', 'नीती', 'ऐप', 'अॅप', 'मदद', 'मदत'],
        'q': ['What can this app do?', 'what is Niti Nidhi', 'help', 'यह ऐप क्या करता है?', 'नीति निधि क्या है',
              'हे अॅप काय करते?', 'नीती निधी म्हणजे काय'],
        'a': {
            'english': 'Niti Nidhi helps you find government schemes you qualify for, report village problems and follow them until '
                       'they are fixed, get and verify certificates, read local notices and job openings, and reach helplines. Ask '
                       'me about any scheme in your own words.',
            'hindi': 'नीति निधि से आप अपने लिए सही सरकारी योजनाएं ढूंढ सकते हैं, गांव की समस्याएं दर्ज करके ठीक होने तक उन पर नज़र रख सकते '
                     'हैं, प्रमाणपत्र पा और जांच सकते हैं, स्थानीय सूचनाएं और नौकरियां देख सकते हैं, और हेल्पलाइन तक पहुंच सकते हैं। किसी '
                     'भी योजना के बारे में अपने शब्दों में पूछें।',
            'marathi': 'नीती निधीमुळे तुम्ही तुमच्यासाठी योग्य सरकारी योजना शोधू शकता, गावातील समस्या नोंदवून त्या सुटेपर्यंत लक्ष ठेवू शकता, '
                       'दाखले मिळवून तपासू शकता, स्थानिक सूचना व नोकऱ्या पाहू शकता आणि हेल्पलाइनपर्यंत पोहोचू शकता. कोणत्याही योजनेबद्दल '
                       'तुमच्या शब्दांत विचारा.',
        },
    },
    # ---------------------------------------------------------------- government services and documents
    {
        'id': 'birth_death_certificate',
        'needs': ['birth', 'death', 'janm', 'janam', 'mrutyu', 'mrityu', 'जन्म', 'मृत्यु', 'मृत्यू', 'मौत'],
        'q': ['How do I get a birth certificate?', 'death certificate', 'register a birth or a death',
              'जन्म प्रमाणपत्र कैसे बनवाएं?', 'मृत्यु प्रमाणपत्र कहाँ मिलेगा', 'जन्म दाखला कसा काढायचा?', 'मृत्यू दाखला कुठे मिळतो',
              'janm praman patra kaise banega'],
        'a': {
            'english': 'A birth or a death should be registered within 21 days, which is free. In a village the Gram Panchayat '
                       '(the Gram Sevak) registers it and gives the certificate; in a town, the municipal office does. For a birth '
                       'in a hospital, the hospital usually reports it. Late registration needs a fee and more papers, so ask at '
                       'the Gram Panchayat.',
            'hindi': 'जन्म या मृत्यु का पंजीकरण 21 दिन के अंदर करवाना चाहिए, यह मुफ़्त है। गांव में ग्राम पंचायत (ग्राम सेवक) पंजीकरण करके '
                     'प्रमाणपत्र देती है; शहर में नगर पालिका कार्यालय देता है। अस्पताल में जन्म हो तो आमतौर पर अस्पताल ही इसकी सूचना देता '
                     'है। देर से पंजीकरण के लिए शुल्क और कुछ और कागज़ लगते हैं, इसलिए ग्राम पंचायत में पूछें।',
            'marathi': 'जन्म किंवा मृत्यूची नोंद 21 दिवसांच्या आत करावी, ती मोफत असते. गावात ग्रामपंचायत (ग्रामसेवक) नोंद करून दाखला '
                       'देते; शहरात नगरपालिका कार्यालय देते. रुग्णालयात जन्म झाला असेल तर साधारणपणे रुग्णालयच त्याची माहिती देते. '
                       'उशिरा नोंदणीसाठी शुल्क आणि आणखी कागदपत्रे लागतात, म्हणून ग्रामपंचायतीत विचारा.',
        },
    },
    {
        'id': 'ration_card',
        'needs': ['ration', 'rashan', 'reshan', 'राशन', 'रेशन', 'शिधा', 'shidha'],
        'q': ['How do I get a new ration card?', 'add a name to the ration card', 'ration shop is not giving ration',
              'राशन कार्ड कैसे बनवाएं?', 'राशन कार्ड में नाम जोड़ना है', 'रेशन कार्ड कसे काढायचे?', 'रेशन कार्डमध्ये नाव कसे टाकायचे',
              'ration card kaise banega'],
        'a': {
            'english': 'A new ration card, or adding or removing a name, is handled by the supply branch of your Tahsil office; you '
                       'can also apply through an Aaple Sarkar Seva Kendra. Usually needed: Aadhaar of every family member, '
                       'address proof, an income certificate and a photo of the head of the family. If the ration shop does not '
                       'give your ration, tell the Tahsil supply office.',
            'hindi': 'नया राशन कार्ड बनवाना हो, या उसमें नाम जोड़ना या हटाना हो, तो तहसील कार्यालय के आपूर्ति (पुरवठा) विभाग में आवेदन '
                     'करें; आपले सरकार सेवा केंद्र से भी आवेदन हो सकता है। आमतौर पर परिवार के सभी लोगों का आधार, पते का प्रमाण, आय '
                     'प्रमाणपत्र और परिवार के मुखिया की फोटो लगती है। अगर राशन दुकान राशन न दे, तो तहसील के आपूर्ति कार्यालय को बताएं।',
            'marathi': 'नवीन रेशन कार्ड काढायचे असेल, किंवा त्यात नाव जोडायचे किंवा कमी करायचे असेल, तर तहसील कार्यालयाच्या पुरवठा '
                       'शाखेत अर्ज करा; आपले सरकार सेवा केंद्रातूनही अर्ज करता येतो. साधारणपणे कुटुंबातील सर्वांचे आधार, पत्त्याचा '
                       'पुरावा, उत्पन्नाचा दाखला आणि कुटुंबप्रमुखाचा फोटो लागतो. रेशन दुकानदार रेशन देत नसेल तर तहसील पुरवठा '
                       'कार्यालयाला कळवा.',
        },
    },
    {
        'id': 'land_records',
        'needs': ['7/12', '७/१२', '7 12', 'satbara', 'saatbara', 'सातबारा', 'सात बारा', '8a', '8-a', '8 a', '८-अ', '8-अ', '8 अ',
                  'ferfar', 'फेरफार', 'jamin', 'zameen', 'jameen', 'land', 'जमीन', 'ज़मीन', 'जमिनी', 'भूमि', 'utara', 'उतारा',
                  'khasra', 'खसरा', 'khatauni', 'खतौनी', 'talathi', 'तलाठी', 'patwari', 'पटवारी', 'mutation'],
        'q': ['How do I get the 7/12 extract?', 'land record 8-A extract', 'change the name on the land record after buying land',
              'सातबारा उतारा कहाँ मिलेगा?', 'जमीन के कागज़ कैसे निकालें', 'सातबारा उतारा कसा मिळेल?', 'फेरफार नोंद कशी करायची',
              'जमिनीचा 8 अ उतारा'],
        'a': {
            'english': 'The 7/12 extract and the 8-A extract of your land are given by your village Talathi office. A digitally '
                       'signed copy can also be taken online from the Maharashtra land records website (Mahabhumi) or at an Aaple '
                       'Sarkar Seva Kendra. To change the name after buying or inheriting land (ferfar, mutation), apply to the '
                       'Talathi with the sale deed or the inheritance papers.',
            'hindi': 'आपकी ज़मीन का 7/12 उतारा (सातबारा) और 8-अ उतारा गांव के तलाठी कार्यालय से मिलता है। डिजिटल हस्ताक्षर वाली प्रति '
                     'महाराष्ट्र भूमि अभिलेख की वेबसाइट (महाभूमि) से ऑनलाइन या आपले सरकार सेवा केंद्र से भी मिल सकती है। ज़मीन खरीदने '
                     'या विरासत में मिलने के बाद नाम बदलवाने (फेरफार) के लिए खरीद का दस्तावेज़ या विरासत के कागज़ लेकर तलाठी के पास '
                     'आवेदन करें।',
            'marathi': 'तुमच्या जमिनीचा सातबारा (7/12) उतारा आणि 8-अ उतारा गावच्या तलाठी कार्यालयात मिळतो. डिजिटल स्वाक्षरीचा उतारा '
                       'महाभूमी संकेतस्थळावरून ऑनलाइन किंवा आपले सरकार सेवा केंद्रातही मिळतो. जमीन विकत घेतल्यानंतर किंवा वारसाने '
                       'मिळाल्यानंतर नाव लावण्यासाठी (फेरफार) खरेदीखत किंवा वारसाची कागदपत्रे घेऊन तलाठ्याकडे अर्ज करा.',
        },
    },
    {
        'id': 'gram_panchayat_services',
        'needs': ['gram panchayat', 'grampanchayat', 'panchayat', 'ग्राम पंचायत', 'ग्रामपंचायत', 'पंचायत', 'gramsevak', 'gram sevak',
                  'ग्रामसेवक', 'ग्राम सेवक', 'रहिवासी', 'निवासी', 'rahivasi', 'nivasi', 'residence', 'namuna', 'नमुना', 'no dues',
                  'थकबाकी', 'बकाया', 'bpl', 'बीपीएल', 'दारिद्र्य', 'गरीबी रेखा', 'gharpatti', 'घरपट्टी', 'घर पट्टी', 'पाणीपट्टी',
                  'house tax', 'water tax', 'property tax', 'संपत्ति कर', 'मालमत्ता कर', 'घर का टैक्स', 'टैक्स', 'nal connection',
                  'नल कनेक्शन', 'नळ कनेक्शन', 'नळ जोडणी', 'water connection', 'tap connection', 'water tap'],
        'q': ['What certificates does the Gram Panchayat give?', 'residence certificate from the gram panchayat',
              'pay house tax and water tax', 'new water tap connection', 'ग्राम पंचायत से कौन से प्रमाणपत्र मिलते हैं?',
              'निवासी प्रमाणपत्र ग्राम पंचायत', 'घर का टैक्स कहाँ भरें', 'ग्रामपंचायतीकडून कोणते दाखले मिळतात?', 'रहिवासी दाखला',
              'रहिवासी दाखला कसा मिळेल', 'घरपट्टी पाणीपट्टी कुठे भरायची', 'नमुना 8 उतारा'],
        'a': {
            'english': 'Your Gram Panchayat office gives a residence certificate, birth and death certificates, marriage '
                       'registration, the house assessment extract (Namuna 8), a no-dues certificate, and a BPL certificate if '
                       'your family is on the BPL list. House tax and water tax are paid there, and you can apply there for a new '
                       'water tap connection. Many of these can also be applied for through Aaple Sarkar.',
            'hindi': 'ग्राम पंचायत कार्यालय से निवासी (रहिवासी) प्रमाणपत्र, जन्म और मृत्यु प्रमाणपत्र, विवाह पंजीकरण, घर का मूल्यांकन '
                     'उतारा (नमुना 8), बकाया न होने का प्रमाणपत्र, और परिवार बीपीएल सूची में हो तो बीपीएल प्रमाणपत्र मिलता है। घर का '
                     'टैक्स और पानी का टैक्स वहीं भरा जाता है, और नए नल कनेक्शन के लिए भी वहीं आवेदन करें। इनमें से कई सेवाओं के लिए '
                     'आपले सरकार से भी आवेदन हो सकता है।',
            'marathi': 'ग्रामपंचायत कार्यालयातून रहिवासी दाखला, जन्म व मृत्यू दाखला, विवाह नोंदणी, घराचा आकारणी उतारा (नमुना 8), '
                       'थकबाकी नसल्याचा दाखला, आणि कुटुंब दारिद्र्यरेषेखालील यादीत असेल तर बीपीएल दाखला मिळतो. घरपट्टी आणि पाणीपट्टी '
                       'तिथेच भरली जाते, आणि नवीन नळ जोडणीसाठीही तिथेच अर्ज करा. यातील अनेक सेवांसाठी आपले सरकारवरूनही अर्ज करता येतो.',
        },
    },
    {
        'id': 'marriage_registration',
        'needs': ['marriage', 'vivah', 'shaadi', 'shadi', 'lagna', 'lagn', 'विवाह', 'शादी', 'लग्न'],
        'q': ['How do I register my marriage?', 'marriage certificate', 'विवाह पंजीकरण कैसे करें?', 'शादी का प्रमाणपत्र',
              'विवाह नोंदणी कशी करायची?', 'लग्नाचा दाखला कसा मिळेल'],
        'a': {
            'english': 'In a village, marriages are registered at the Gram Panchayat; in a town, at the municipal office. The '
                       'husband and wife go together with proof of age, Aadhaar, photos, the wedding invitation or a wedding '
                       'photo, and witnesses with their ID. The marriage certificate is given after that.',
            'hindi': 'गांव में विवाह का पंजीकरण ग्राम पंचायत में और शहर में नगर पालिका कार्यालय में होता है। पति और पत्नी उम्र का प्रमाण, '
                     'आधार, फोटो, शादी का निमंत्रण पत्र या शादी की फोटो, और गवाहों को उनके पहचान पत्र के साथ लेकर जाएं। इसके बाद विवाह '
                     'प्रमाणपत्र मिलता है।',
            'marathi': 'गावात विवाह नोंदणी ग्रामपंचायतीत आणि शहरात नगरपालिका कार्यालयात होते. पती-पत्नीने वयाचा पुरावा, आधार, फोटो, '
                       'लग्नपत्रिका किंवा लग्नाचा फोटो, आणि साक्षीदारांना त्यांच्या ओळखपत्रासह घेऊन जावे. त्यानंतर विवाह प्रमाणपत्र मिळते.',
        },
    },
    {
        'id': 'aadhaar',
        'needs': ['aadhaar', 'aadhar', 'adhar', 'आधार', 'uidai'],
        'q': ['How do I update my Aadhaar?', 'change the mobile number in Aadhaar', 'make a new Aadhaar card',
              'आधार में पता कैसे बदलें?', 'आधार में मोबाइल नंबर जोड़ना है', 'आधार कार्ड कसे दुरुस्त करायचे?',
              'आधारला मोबाईल नंबर कसा जोडायचा'],
        'a': {
            'english': 'For a new Aadhaar, or to change the mobile number, photo or other details, go to an Aadhaar Seva Kendra, '
                       'a post office or a bank that has an Aadhaar centre, and take your proof documents. The address can also '
                       'be updated online on the myAadhaar website. The Aadhaar helpline is 1947.',
            'hindi': 'नया आधार बनवाने, या मोबाइल नंबर, फोटो या दूसरी जानकारी बदलने के लिए आधार सेवा केंद्र, डाकघर या आधार केंद्र वाले '
                     'बैंक में जाएं, और अपने प्रमाण के कागज़ साथ ले जाएं। पता "माय आधार" वेबसाइट पर ऑनलाइन भी बदला जा सकता है। आधार '
                     'हेल्पलाइन का नंबर 1947 है।',
            'marathi': 'नवीन आधार काढण्यासाठी, किंवा मोबाईल नंबर, फोटो किंवा इतर माहिती बदलण्यासाठी आधार सेवा केंद्र, पोस्ट ऑफिस किंवा '
                       'आधार केंद्र असलेल्या बँकेत जा, आणि पुराव्याची कागदपत्रे सोबत न्या. पत्ता "माय आधार" संकेतस्थळावर ऑनलाइनही '
                       'बदलता येतो. आधार हेल्पलाइन क्रमांक 1947 आहे.',
        },
    },
    {
        'id': 'voter_id',
        'needs': ['voter', 'election', 'epic', 'matdar', 'matdata', 'मतदार', 'मतदाता', 'वोटर', 'निवडणूक', 'चुनाव', 'मतदान'],
        'q': ['How do I get a voter ID card?', 'add my name to the voter list', 'correct my voter card',
              'वोटर आईडी कैसे बनवाएं?', 'मतदाता सूची में नाम कैसे जोड़ें', 'मतदार ओळखपत्र कसे काढायचे?', 'मतदार यादीत नाव कसे नोंदवायचे'],
        'a': {
            'english': 'To get a voter ID card, add your name to the voter list or correct it, apply online on the Voters\' '
                       'Service Portal or the Voter Helpline app, or give the form to your booth level officer (BLO). Form 6 is '
                       'for a new voter and Form 8 for corrections. The voter helpline is 1950.',
            'hindi': 'वोटर आईडी कार्ड बनवाने, मतदाता सूची में नाम जोड़ने या सुधार के लिए वोटर सर्विस पोर्टल या वोटर हेल्पलाइन ऐप पर '
                     'ऑनलाइन आवेदन करें, या अपने बूथ लेवल अधिकारी (बीएलओ) को फॉर्म दें। नए मतदाता के लिए फॉर्म 6 और सुधार के लिए '
                     'फॉर्म 8 है। मतदाता हेल्पलाइन 1950 है।',
            'marathi': 'मतदार ओळखपत्र काढण्यासाठी, मतदार यादीत नाव नोंदवण्यासाठी किंवा दुरुस्तीसाठी वोटर सर्व्हिस पोर्टल किंवा वोटर '
                       'हेल्पलाइन ॲपवर ऑनलाइन अर्ज करा, किंवा तुमच्या केंद्रस्तरीय अधिकाऱ्याकडे (बीएलओ) फॉर्म द्या. नवीन मतदारासाठी '
                       'फॉर्म 6 आणि दुरुस्तीसाठी फॉर्म 8 आहे. मतदार हेल्पलाइन 1950 आहे.',
        },
    },
    {
        'id': 'job_card',
        'needs': ['job card', 'jobcard', 'जॉब कार्ड', 'जॉबकार्ड', 'mgnrega', 'nrega', 'narega', 'manrega', 'मनरेगा', 'नरेगा',
                  'rojgar hami', 'रोजगार हमी', 'रोजगार गारंटी', 'रोज़गार गारंटी', 'employment guarantee',
                  'rural employment'],
        'q': ['How do I get a MGNREGA job card?', 'work under the rural employment guarantee', 'मनरेगा जॉब कार्ड कैसे बनवाएं?',
              'रोजगार गारंटी में काम कैसे मिलेगा', 'रोजगार हमी जॉब कार्ड कसे काढायचे?', 'रोजगार हमी योजनेत काम कसे मिळेल'],
        'a': {
            'english': 'For a job card under the rural employment guarantee (MGNREGA, called Rojgar Hami in Maharashtra), the '
                       'adults of the household apply at the Gram Panchayat with their photos and Aadhaar. The card is free and '
                       'should be given within 15 days. Then ask the Gram Panchayat for work in writing; work should be given '
                       'within 15 days.',
            'hindi': 'ग्रामीण रोजगार गारंटी (मनरेगा, महाराष्ट्र में रोजगार हमी) का जॉब कार्ड बनवाने के लिए परिवार के वयस्क सदस्य अपनी फोटो '
                     'और आधार के साथ ग्राम पंचायत में आवेदन करें। जॉब कार्ड मुफ़्त है और 15 दिन के अंदर मिलना चाहिए। इसके बाद ग्राम '
                     'पंचायत में लिखित में काम मांगें; 15 दिन के अंदर काम मिलना चाहिए।',
            'marathi': 'रोजगार हमी योजनेचे (मनरेगा) जॉब कार्ड काढण्यासाठी कुटुंबातील प्रौढ सदस्यांनी फोटो आणि आधारसह ग्रामपंचायतीत '
                       'अर्ज करावा. जॉब कार्ड मोफत आहे आणि 15 दिवसांत मिळायला हवे. त्यानंतर ग्रामपंचायतीकडे लेखी काम मागा; 15 '
                       'दिवसांत काम मिळायला हवे.',
        },
    },
    {
        'id': 'disability_certificate',
        'needs': ['disab', 'divyang', 'apang', 'handicap', 'udid', 'दिव्यांग', 'अपंग', 'विकलांग', 'यूडीआईडी', 'यूडीआयडी'],
        'q': ['How do I get a disability certificate?', 'UDID card', 'दिव्यांग प्रमाणपत्र कैसे बनवाएं?', 'विकलांग प्रमाणपत्र',
              'अपंगत्वाचा दाखला कसा मिळेल?', 'दिव्यांग प्रमाणपत्र कसे काढायचे'],
        'a': {
            'english': 'For a disability certificate and the UDID card, apply online on the Swavlamban card (UDID) portal or at '
                       'an Aaple Sarkar Seva Kendra, then go on the given date for the medical check at the government district '
                       'or sub-district hospital. The certificate and the UDID card are issued after that check.',
            'hindi': 'दिव्यांग प्रमाणपत्र और यूडीआईडी कार्ड के लिए स्वावलंबन कार्ड (यूडीआईडी) पोर्टल पर या आपले सरकार सेवा केंद्र से '
                     'ऑनलाइन आवेदन करें, फिर दी गई तारीख पर सरकारी ज़िला या उप-ज़िला अस्पताल में जांच के लिए जाएं। जांच के बाद '
                     'प्रमाणपत्र और यूडीआईडी कार्ड मिलता है।',
            'marathi': 'अपंगत्वाचा दाखला (दिव्यांग प्रमाणपत्र) आणि यूडीआयडी कार्डसाठी स्वावलंबन कार्ड (यूडीआयडी) पोर्टलवर किंवा आपले '
                       'सरकार सेवा केंद्रातून ऑनलाइन अर्ज करा, मग दिलेल्या तारखेला सरकारी जिल्हा किंवा उपजिल्हा रुग्णालयात तपासणीसाठी '
                       'जा. तपासणीनंतर दाखला आणि यूडीआयडी कार्ड मिळते.',
        },
    },
    {
        'id': 'aaple_sarkar',
        'needs': ['service', 'seva', 'सेवा', 'online', 'ऑनलाइन', 'ऑनलाईन', 'apply', 'arj', 'अर्ज', 'आवेदन', 'aaple sarkar',
                  'aapale sarkar', 'आपले सरकार', 'csc', 'setu', 'सेतू', 'सेतु', 'kendra', 'केंद्र'],
        'q': ['Where can I apply for government services?', 'apply online for a certificate', 'what is Aaple Sarkar',
              'सरकारी सेवाओं के लिए कहाँ आवेदन करें?', 'आपले सरकार सेवा केंद्र क्या है', 'सरकारी सेवांसाठी अर्ज कुठे करायचा?',
              'आपले सरकार सेवा केंद्र म्हणजे काय'],
        'a': {
            'english': 'Most Maharashtra government services, such as certificates, land records and many licences, can be '
                       'applied for on the Aaple Sarkar portal, or at an Aaple Sarkar Seva Kendra or a CSC centre near you, where '
                       'the operator fills the form for a small fee. You get an application number to follow it, and under the '
                       'Right to Services law every service has a fixed time limit.',
            'hindi': 'महाराष्ट्र की ज़्यादातर सरकारी सेवाओं, जैसे प्रमाणपत्र, ज़मीन के उतारे और कई लाइसेंस, के लिए आपले सरकार पोर्टल पर, '
                     'या नजदीकी आपले सरकार सेवा केंद्र या सीएससी केंद्र पर आवेदन हो सकता है, जहां ऑपरेटर थोड़े शुल्क पर फॉर्म भरता है। '
                     'आपको एक आवेदन नंबर मिलता है जिससे आवेदन की स्थिति देख सकते हैं, और सेवा अधिकार कानून के तहत हर सेवा की तय '
                     'समय-सीमा होती है।',
            'marathi': 'महाराष्ट्रातील बहुतेक सरकारी सेवांसाठी, जसे दाखले, जमिनीचे उतारे आणि अनेक परवाने, आपले सरकार पोर्टलवर, किंवा '
                       'जवळच्या आपले सरकार सेवा केंद्रात किंवा सीएससी केंद्रात अर्ज करता येतो, जिथे केंद्रचालक थोड्या शुल्कात फॉर्म '
                       'भरतो. तुम्हाला अर्ज क्रमांक मिळतो, त्यावरून अर्जाची स्थिती पाहता येते, आणि लोकसेवा हक्क कायद्यानुसार प्रत्येक '
                       'सेवेला ठरलेली मुदत असते.',
        },
    },
    {
        'id': 'electricity_connection',
        'needs': ['electric', 'bijli', 'vij', 'light bill', 'बिजली', 'वीज', 'लाइट', 'लाईट', 'मीटर', 'meter', 'mahavitaran',
                  'msedcl', 'महावितरण', 'बिल'],
        'q': ['How do I get a new electricity connection?', 'electricity bill is wrong', 'नया बिजली कनेक्शन कैसे लें?',
              'बिजली का बिल ज़्यादा आया है', 'नवीन वीज जोडणी कशी घ्यायची?', 'वीज बिल जास्त आले आहे'],
        'a': {
            'english': 'For a new electricity connection, a meter or a bill problem, contact Mahavitaran (MSEDCL): apply at its '
                       'nearest office, on its website or app, or call its toll-free number 1912. A power cut or a broken street '
                       'light in your village can also be reported as a complaint in Niti Nidhi.',
            'hindi': 'नया बिजली कनेक्शन, मीटर या बिल की समस्या के लिए महावितरण से संपर्क करें: उसके नजदीकी कार्यालय में, उसकी वेबसाइट या '
                     'ऐप पर आवेदन करें, या टोल-फ्री नंबर 1912 पर कॉल करें। गांव में बिजली कटौती या खराब स्ट्रीट लाइट की शिकायत नीति '
                     'निधि में भी दर्ज कर सकते हैं।',
            'marathi': 'नवीन वीज जोडणी, मीटर किंवा बिलाच्या अडचणीसाठी महावितरणशी संपर्क साधा: जवळच्या कार्यालयात, त्यांच्या '
                       'संकेतस्थळावर किंवा ॲपवर अर्ज करा, किंवा टोल-फ्री क्रमांक 1912 वर कॉल करा. गावातील वीज खंडित होणे किंवा बंद '
                       'पथदिव्याची तक्रार नीती निधीमध्येही नोंदवता येते.',
        },
    },
]


def help_answer(note, language='english', phone=False):
    """A help note's answer in the language; on the phone, its phone version when it has one."""
    texts = (note.get('phone') if phone else None) or note['a']
    return texts.get(language) or texts['english']
