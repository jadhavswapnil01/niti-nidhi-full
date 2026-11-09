"""What the assistant knows about using Niti Nidhi and common government services, in English, Hindi and Marathi.

Each entry has example questions (used to find it, in any of the three languages) and an answer per language.
Keep answers short, plain and only state facts that are true for this app and Maharashtra.
"""

HELP = [
    {
        'id': 'file_complaint',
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
        'q': ['How do I get an income certificate?', 'caste certificate', 'domicile certificate', 'non creamy layer certificate',
              'आय प्रमाणपत्र कैसे बनवाएं?', 'जाति प्रमाणपत्र कैसे मिलेगा', 'उत्पन्नाचा दाखला कसा काढायचा?', 'जातीचा दाखला', 'रहिवासी दाखला'],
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
        'q': ['How do I apply for a job posted by the panchayat?', 'job vacancies in my village', 'my job application status',
              'पंचायत की नौकरी के लिए आवेदन कैसे करें?', 'गांव में नौकरी', 'ग्रामपंचायतीच्या नोकरीसाठी अर्ज कसा करायचा?', 'गावातील नोकऱ्या'],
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
]
