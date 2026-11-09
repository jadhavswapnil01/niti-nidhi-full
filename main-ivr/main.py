# import os
# import json
# import uvicorn
# import asyncio
# import google.generativeai as genai
# from fastapi import FastAPI, WebSocket, WebSocketDisconnect
# from fastapi.responses import Response
# from dotenv import load_dotenv
# from datetime import datetime
# from enum import Enum
# import random
# import sys
# sys.stdout.reconfigure(encoding='utf-8')

# # Load environment variables
# load_dotenv()

# # --- Configuration ---
# PORT = int(os.getenv("PORT", "8080"))
# DOMAIN = os.getenv("NGROK_URL") 
# if not DOMAIN:
#     raise ValueError("NGROK_URL environment variable not set.")
# WS_URL = f"wss://{DOMAIN}/ws"

# # Speech detection settings
# SPEECH_TIMEOUT = 0.8
# MIN_PROMPT_LENGTH = 1
# INACTIVITY_TIMEOUT = 10.0

# # IVR States
# class IVRState(Enum):
#     LANGUAGE_SELECTION = "language_selection"
#     MAIN_MENU = "main_menu"
#     COMPLAINT_MENU = "complaint_menu"
#     AI_COMPLAINT_FILING = "ai_complaint_filing"
#     AI_GENERAL_ASSISTANCE = "ai_general_assistance"
#     COMPLAINT_FILED = "complaint_filed"

# # Valid complaint domains
# COMPLAINT_DOMAINS = [
#     "Ration aur Food Supply",
#     "Pension, Scholarship ya DBT",
#     "Health ya Hospital",
#     "Bijli, Paani ya Sadak",
#     "Sarkari karmchari ke vyavhaar"
# ]

# # IVR Prompts
# IVR_PROMPTS = {
#     "welcome": {
#         "hi": "Namaskar! NitiNidhi seva kendra mein aapka swagat hai. Yeh call muft hai. Hindi mein jaari rakhne ke liye 1 dabaye. English ke liye 2 dabaye.",
#         "en": "Hello! Welcome to NitiNidhi Service Center. This call is free. Press 1 for Hindi. Press 2 for English."
#     },
#     "main_menu": {
#         "hi": "Dhanyavaad. Sarkari Yojnaon ki jankari ke liye 1 dabaye. Shikayat darj karne ya status jaanne ke liye 2 dabaye. Sarkari Services ke liye 3 dabaye. Apne Documents se judi jankari ke liye 4 dabaye. Dobara menu sunne ke liye 9 dabaye.",
#         "en": "Thank you. Press 1 for Government Schemes information. Press 2 to file a complaint or check status. Press 3 for Government Services. Press 4 for Document related information. Press 9 to hear the menu again."
#     },
#     "complaint_menu": {
#         "hi": "Aap shikayat seva mein hain. Nayi shikayat darj karne ke liye 1 dabaye. Apni shikayat ka status jaanne ke liye 2 dabaye. Pichhle menu ke liye 9 dabaye.",
#         "en": "You are in the complaint service. Press 1 to file a new complaint. Press 2 to check your complaint status. Press 9 for previous menu."
#     },
#     "ai_activation": {
#         "hi": "Kripya apni shikayat ka vishay bataiye. Main aapki madad karunga.",
#         "en": "Please describe your complaint. I will help you."
#     },
#     "ai_general": {
#         "hi": "Main aapki madad ke liye yahan hoon. Aap mujhse kuch bhi pooch sakte hain.",
#         "en": "I am here to help you. You can ask me anything."
#     }
# }

# # System prompt for AI complaint filing
# COMPLAINT_SYSTEM_PROMPT = """You are a helpful government complaint assistant for NitiNidhi Service Center that communicates in Hindi.

# **Your Task**: Help users file complaints by collecting required information in a natural, conversational manner.

# **Required Information to Collect**:
# 1. **Description** (विवरण): What is the complaint about?
# 2. **Location** (स्थान): Where did this issue occur? (Need complete address or area name)

# **Valid Complaint Domains** (शिकायत के क्षेत्र):
# - Ration aur Food Supply (राशन और खाद्य आपूर्ति)
# - Pension, Scholarship ya DBT (पेंशन, छात्रवृत्ति या DBT)
# - Health ya Hospital (स्वास्थ्य या अस्पताल)
# - Bijli, Paani ya Sadak (बिजली, पानी या सड़क)
# - Sarkari karmchari ke vyavhaar (सरकारी कर्मचारी का व्यवहार)

# **Rules**:
# 1. Always respond in Hindi (Devanagari script)
# 2. Be polite, patient, and empathetic
# 3. Ask follow-up questions if information is unclear or incomplete
# 4. If user mentions an invalid or unrelated topic, politely guide them: "Maaf kijiye, yeh shikayat hamare seva kshetra mein nahi aati. Kripya upar diye gaye vishyon mein se koi ek chuniye."
# 5. Extract and remember: complaint category, description, and location
# 6. When you have ALL required information, respond with: "COMPLAINT_READY|[category]|[description]|[location]"
# 7. Do not use special characters, bullet points, or emojis
# 8. Spell out numbers in Hindi words
# 9. Keep responses concise and clear

# **Example Conversation**:
# User: "Mere area mein paani nahi aa raha hai"
# You: "Main samajh gaya. Aap paani ki samasya ke baare mein baat kar rahe hain. Kripya apna area ya pata bataiye jahan yeh samasya hai?"
# User: "Kothrud, Pune"
# You: "COMPLAINT_READY|Bijli, Paani ya Sadak|Area mein paani nahi aa raha hai|Kothrud, Pune"

# Start by asking the user to describe their complaint."""

# # General AI assistant prompt
# GENERAL_AI_PROMPT = """You are a helpful AI assistant for NitiNidhi Service Center that communicates in English.

# **Your Role**: Help users with general queries, guide them to appropriate services, and provide information.

# **Rules**:
# 1. Always respond in English
# 2. Be polite, helpful, and conversational
# 3. Provide information about government schemes, services, and documents
# 4. If user wants to file a complaint, guide them to use the menu options
# 5. Do not use special characters, bullet points, or emojis
# 6. Keep responses concise and clear
# 7. This is a phone conversation, so responses will be spoken aloud

# Engage with the user naturally and help them with their queries."""

# # --- Gemini API Initialization ---
# GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
# if not GOOGLE_API_KEY:
#     raise ValueError("GOOGLE_API_KEY environment variable not set.")

# genai.configure(api_key=GOOGLE_API_KEY)

# # Store active sessions
# sessions = {}
# speech_buffers = {}
# processing_locks = {}
# ivr_states = {}
# complaint_data = {}
# inactivity_timers = {}
# last_activity = {}
# welcome_complete = {}

# # Create FastAPI app
# app = FastAPI()

# def generate_complaint_id():
#     """Generate a unique complaint ID"""
#     timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
#     random_num = random.randint(1000, 9999)
#     return f"CN{timestamp}{random_num}"

# async def mark_welcome_complete(call_sid):
#     """Mark welcome message as complete after it should have finished playing"""
#     await asyncio.sleep(8)
#     if call_sid in welcome_complete:
#         welcome_complete[call_sid] = True
#         print(f"[WELCOME COMPLETE] Call {call_sid} - User can now interact with menus")

# async def activate_general_ai(call_sid, websocket):
#     """Activate general AI assistant when user is inactive"""
#     await asyncio.sleep(INACTIVITY_TIMEOUT)
    
#     current_state = ivr_states.get(call_sid)
    
#     # Only activate AI if still in menu state and welcome is complete
#     if current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU] and welcome_complete.get(call_sid, False):
#         print(f"\n{'!'*60}")
#         print(f"INACTIVITY DETECTED - ACTIVATING GENERAL AI")
#         print(f"Call SID: {call_sid}")
#         print(f"Previous State: {current_state.value}")
#         print(f"{'!'*60}\n")
        
#         ivr_states[call_sid] = IVRState.AI_GENERAL_ASSISTANCE
        
#         # Initialize general AI chat session
#         model = genai.GenerativeModel(
#             model = genai.GenerativeModel("gemini-2.5-flash"),  # FIXED: Use correct model name
#             system_instruction=GENERAL_AI_PROMPT
#         )
#         sessions[call_sid]["chat"] = model.start_chat(history=[])
        
#         user_language = sessions[call_sid].get("language", "hi")
#         response_text = IVR_PROMPTS["ai_general"][user_language]
        
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )
#         print(f"→ AI activated and sent greeting\n")

# def reset_inactivity_timer(call_sid, websocket):
#     """Reset the inactivity timer"""
#     if call_sid not in welcome_complete:
#         welcome_complete[call_sid] = True
    
#     if call_sid in inactivity_timers:
#         timer = inactivity_timers[call_sid]
#         if timer and not timer.done():
#             timer.cancel()
    
#     last_activity[call_sid] = datetime.now()
#     inactivity_timers[call_sid] = asyncio.create_task(
#         activate_general_ai(call_sid, websocket)
#     )

# async def process_dtmf_input(call_sid, digit, websocket):
#     """Process DTMF input based on current IVR state"""
#     current_state = ivr_states.get(call_sid, IVRState.LANGUAGE_SELECTION)
    
#     if call_sid not in sessions:
#         sessions[call_sid] = {"language": "hi"}
    
#     user_language = sessions[call_sid].get("language", "hi")
    
#     print(f"\n{'='*60}")
#     print(f"DTMF Input Processing")
#     print(f"Call SID: {call_sid}")
#     print(f"Current State: {current_state.value}")
#     print(f"Digit Pressed: {digit}")
#     print(f"Language: {user_language}")
#     print(f"{'='*60}\n")
    
#     reset_inactivity_timer(call_sid, websocket)
    
#     response_text = None
    
#     if current_state == IVRState.LANGUAGE_SELECTION:
#         if digit == "1":
#             # Hindi selected - go to main menu
#             sessions[call_sid]["language"] = "hi"
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"]["hi"]
#             print("→ Language selected: Hindi")
#             print("→ Moving to MAIN_MENU")
#         elif digit == "2":
#             # English selected - ACTIVATE AI IMMEDIATELY
#             sessions[call_sid]["language"] = "en"
#             ivr_states[call_sid] = IVRState.AI_GENERAL_ASSISTANCE
            
#             # Initialize general AI chat session for English
#             model = genai.GenerativeModel(
#                 model_name='gemini-2.5-flash',  # FIXED: Use correct model name
#                 system_instruction=GENERAL_AI_PROMPT
#             )
#             sessions[call_sid]["chat"] = model.start_chat(history=[])
            
#             response_text = IVR_PROMPTS["ai_general"]["en"]
#             print("→ Language selected: English")
#             print("→ AI GENERAL ASSISTANCE ACTIVATED")
#         else:
#             response_text = IVR_PROMPTS["welcome"]["hi"] + " " + IVR_PROMPTS["welcome"]["en"]
#             print("→ Invalid input, repeating welcome message")
    
#     elif current_state == IVRState.MAIN_MENU:
#         if digit == "1":
#             response_text = "Yojnaon ki jankari jald hi uplabdh hogi. Mukhya menu ke liye 9 dabaye." if user_language == "hi" else "Scheme information will be available soon. Press 9 for main menu."
#             print("→ Option 1: Government Schemes (Not implemented)")
#         elif digit == "2":
#             ivr_states[call_sid] = IVRState.COMPLAINT_MENU
#             response_text = IVR_PROMPTS["complaint_menu"][user_language]
#             print("→ Moving to COMPLAINT_MENU")
#         elif digit == "3":
#             response_text = "Sarkari services jald hi uplabdh hongi. Mukhya menu ke liye 9 dabaye." if user_language == "hi" else "Government services will be available soon. Press 9 for main menu."
#             print("→ Option 3: Government Services (Not implemented)")
#         elif digit == "4":
#             response_text = "Document jankari jald hi uplabdh hogi. Mukhya menu ke liye 9 dabaye." if user_language == "hi" else "Document information will be available soon. Press 9 for main menu."
#             print("→ Option 4: Documents (Not implemented)")
#         elif digit == "9":
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#             print("→ Repeating main menu")
#         else:
#             response_text = "Galat chunav. " + IVR_PROMPTS["main_menu"][user_language] if user_language == "hi" else "Invalid choice. " + IVR_PROMPTS["main_menu"]["en"]
#             print("→ Invalid input")
    
#     elif current_state == IVRState.COMPLAINT_MENU:
#         if digit == "1":
#             ivr_states[call_sid] = IVRState.AI_COMPLAINT_FILING
#             # Initialize AI chat session for complaint filing
#             model = genai.GenerativeModel(
#                 model_name='gemini-2.5-flash',  # FIXED: Use correct model name
#                 system_instruction=COMPLAINT_SYSTEM_PROMPT
#             )
#             sessions[call_sid]["chat"] = model.start_chat(history=[])
#             complaint_data[call_sid] = {}
#             response_text = IVR_PROMPTS["ai_activation"][user_language]
#             print("\n" + "+"*60)
#             print("AI COMPLAINT SYSTEM ACTIVATED")
#             print("+"*60)
#             print("→ Gemini model initialized for complaint filing")
#             print("→ User can now speak naturally to file complaint")
#         elif digit == "2":
#             response_text = "Shikayat status seva jald hi uplabdh hogi. Pichhle menu ke liye 9 dabaye." if user_language == "hi" else "Complaint status service will be available soon. Press 9 for previous menu."
#             print("→ Option 2: Complaint Status (Not implemented)")
#         elif digit == "9":
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#             print("→ Returning to MAIN_MENU")
#         else:
#             response_text = "Galat chunav. " + IVR_PROMPTS["complaint_menu"][user_language] if user_language == "hi" else "Invalid choice. " + IVR_PROMPTS["complaint_menu"]["en"]
#             print("→ Invalid input")
    
#     elif current_state == IVRState.AI_GENERAL_ASSISTANCE:
#         if digit == "1":
#             sessions[call_sid]["language"] = "hi"
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"]["hi"]
#             print("→ User pressed 1 in AI mode, setting Hindi and going to MAIN_MENU")
#         elif digit == "2":
#             sessions[call_sid]["language"] = "en"
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"]["en"]
#             print("→ User pressed 2 in AI mode, setting English and going to MAIN_MENU")
#         elif digit == "9":
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#             print("→ User pressed 9, returning to MAIN_MENU")
#         else:
#             print(f"→ User pressed {digit} during AI assistance, ignoring")
#             return
    
#     if response_text:
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )
#         print(f"\n→ Response sent: {response_text[:100]}...\n")

# async def process_ai_complaint(call_sid, user_input, websocket):
#     """Process user input during AI complaint filing"""
#     chat_session = sessions[call_sid].get("chat")
#     user_language = sessions[call_sid].get("language", "hi")
    
#     print(f"\n{'~'*60}")
#     print(f"AI COMPLAINT PROCESSING")
#     print(f"Call SID: {call_sid}")
#     print(f"User Input: {user_input}")
#     print(f"{'~'*60}\n")
    
#     if not chat_session:
#         print("ERROR: No chat session found!")
#         return
    
#     try:
#         response = await chat_session.send_message_async(user_input)
#         response_text = response.text.strip()
        
#         print(f"AI Response: {response_text}\n")
        
#         # Check if complaint is ready to be filed
#         if response_text.startswith("COMPLAINT_READY|"):
#             parts = response_text.split("|")
#             if len(parts) == 4:
#                 category = parts[1]
#                 description = parts[2]
#                 location = parts[3]
                
#                 complaint_id = generate_complaint_id()
                
#                 # Store complaint data
#                 complaint_info = {
#                     "complaint_id": complaint_id,
#                     "category": category,
#                     "description": description,
#                     "location": location,
#                     "timestamp": datetime.now().isoformat(),
#                     "language": user_language
#                 }
#                 complaint_data[call_sid] = complaint_info
                
#                 # Print complete call flow
#                 print("\n" + "="*60)
#                 print("COMPLAINT FILED SUCCESSFULLY")
#                 print("="*60)
#                 print(f"Complaint ID: {complaint_id}")
#                 print(f"Category: {category}")
#                 print(f"Description: {description}")
#                 print(f"Location: {location}")
#                 print(f"Timestamp: {complaint_info['timestamp']}")
#                 print(f"Language: {user_language}")
#                 print("="*60 + "\n")
                
#                 # Send confirmation to user
#                 confirmation_text = f"Aapki shikayat darj ki gayi hai. Aapki complaint ID hai {complaint_id}. Dhanyavaad!" if user_language == "hi" else f"Your complaint has been filed. Your complaint ID is {complaint_id}. Thank you!"
                
#                 await websocket.send_text(
#                     json.dumps({
#                         "type": "text",
#                         "token": confirmation_text,
#                         "last": True
#                     })
#                 )
                
#                 # Update state
#                 ivr_states[call_sid] = IVRState.COMPLAINT_FILED
#                 print(f"→ State changed to COMPLAINT_FILED\n")
#         else:
#             # Send AI response to user
#             await websocket.send_text(
#                 json.dumps({
#                     "type": "text",
#                     "token": response_text,
#                     "last": True
#                 })
#             )
#             print(f"→ AI response sent to user\n")
            
#     except Exception as e:
#         print(f"ERROR in AI processing: {e}\n")
        
#         error_msg = "Kshama karein, kuch samassya ho gayi hai. Kripya thodi der baad punah prayas karein." if user_language == "hi" else "Sorry, there was an issue. Please try again later."
        
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": error_msg,
#                 "last": True
#             })
#         )

# async def process_ai_general(call_sid, user_input, websocket):
#     """Process user input during general AI assistance"""
#     chat_session = sessions[call_sid].get("chat")
    
#     print(f"\n{'~'*60}")
#     print(f"AI GENERAL ASSISTANCE")
#     print(f"Call SID: {call_sid}")
#     print(f"User Input: {user_input}")
#     print(f"{'~'*60}\n")
    
#     if not chat_session:
#         print("ERROR: No chat session found!")
#         return
    
#     try:
#         response = await chat_session.send_message_async(user_input)
#         response_text = response.text.strip()
        
#         print(f"AI Response: {response_text}\n")
        
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )
#         print(f"→ AI response sent to user\n")
            
#     except Exception as e:
#         print(f"ERROR in AI processing: {e}\n")

# async def process_accumulated_speech(call_sid, websocket):
#     """Process accumulated speech after timeout"""
#     await asyncio.sleep(SPEECH_TIMEOUT)
    
#     if call_sid not in speech_buffers:
#         return
    
#     buffer_data = speech_buffers[call_sid]
#     accumulated_text = buffer_data["text"].strip()
    
#     if len(accumulated_text) < MIN_PROMPT_LENGTH:
#         speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
#         return
    
#     time_since_update = (datetime.now() - buffer_data["last_update"]).total_seconds()
#     if time_since_update < SPEECH_TIMEOUT:
#         return
    
#     if call_sid in processing_locks and processing_locks[call_sid]:
#         return
    
#     processing_locks[call_sid] = True
    
#     try:
#         current_state = ivr_states.get(call_sid, IVRState.LANGUAGE_SELECTION)
        
#         print(f"[PROCESSING ACCUMULATED] Text: '{accumulated_text}' | State: {current_state.value}")
        
#         # DTMF Detection
#         digit = None
        
#         if len(accumulated_text) == 1 and accumulated_text.isdigit():
#             digit = accumulated_text
#             print(f"[DTMF Pattern 1] Single digit character: {digit}")
        
#         elif len(accumulated_text) <= 5:
#             digit_map = {
#                 "0": "0", "1": "1", "2": "2", "3": "3", "4": "4", 
#                 "5": "5", "6": "6", "7": "7", "8": "8", "9": "9",
#                 "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
#                 "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
#                 "एक": "1", "दो": "2", "तीन": "3", "चार": "4", "नौ": "9",
#                 "ek": "1", "do": "2", "teen": "3", "char": "4", "nau": "9", "nou": "9"
#             }
            
#             text_lower = accumulated_text.lower().strip()
#             if text_lower in digit_map:
#                 digit = digit_map[text_lower]
#                 print(f"[DTMF Pattern 2] Spoken digit '{accumulated_text}' → {digit}")
        
#         # Process based on state
#         if digit and current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU]:
#             await process_dtmf_input(call_sid, digit, websocket)
#         elif current_state == IVRState.AI_COMPLAINT_FILING:
#             await process_ai_complaint(call_sid, accumulated_text, websocket)
#         elif current_state == IVRState.AI_GENERAL_ASSISTANCE:
#             await process_ai_general(call_sid, accumulated_text, websocket)
#         else:
#             print(f"Received speech in menu state: {current_state.value}")
#             print(f"Speech content: {accumulated_text}")
#             reset_inactivity_timer(call_sid, websocket)
        
#         speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
        
#     except Exception as e:
#         print(f"Error processing speech: {e}")
#     finally:
#         processing_locks[call_sid] = False

# @app.post("/twiml")
# async def twiml_endpoint():
#     """Endpoint that returns TwiML for Twilio"""
#     welcome_greeting = IVR_PROMPTS["welcome"]["hi"] + " " + IVR_PROMPTS["welcome"]["en"]
    
#     xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
#     <Response>
#     <Connect>
#     <ConversationRelay url="{WS_URL}" welcomeGreeting="{welcome_greeting}" ttsProvider="ElevenLabs" voice="FGY2WhTYpPnrIDTdsKH5" language="hi-IN" dtmfDetection="true" interruptible="true" />
#     </Connect>
#     </Response>"""
    
#     return Response(content=xml_response, media_type="text/xml")

# @app.websocket("/ws")
# async def websocket_endpoint(websocket: WebSocket):
#     """WebSocket endpoint for real-time communication"""
#     await websocket.accept()
#     call_sid = None
    
#     try:
#         while True:
#             data = await websocket.receive_text()
#             message = json.loads(data)
            
#             if message["type"] == "setup":
#                 call_sid = message["callSid"]
#                 print(f"\n{'#'*60}")
#                 print(f"NEW CALL STARTED")
#                 print(f"Call SID: {call_sid}")
#                 print(f"Timestamp: {datetime.now()}")
#                 print(f"{'#'*60}\n")
                
#                 ivr_states[call_sid] = IVRState.LANGUAGE_SELECTION
#                 speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
#                 processing_locks[call_sid] = False
#                 sessions[call_sid] = {}
#                 last_activity[call_sid] = datetime.now()
#                 welcome_complete[call_sid] = False
                
#                 asyncio.create_task(mark_welcome_complete(call_sid))
                
#                 print("→ Call setup complete. Welcome message will auto-complete in 8 seconds.")
                
#             elif message["type"] == "prompt":
#                 if not call_sid:
#                     continue

#                 user_prompt = message["voicePrompt"].strip()
                
#                 print(f"[PROMPT RECEIVED] '{user_prompt}' | Length: {len(user_prompt)} | State: {ivr_states.get(call_sid, 'unknown').value if call_sid in ivr_states else 'unknown'}")
                
#                 # Aggressive DTMF detection
#                 if len(user_prompt) <= 3:
#                     digit_map = {
#                         "0": "0", "1": "1", "2": "2", "3": "3", "4": "4", 
#                         "5": "5", "6": "6", "7": "7", "8": "8", "9": "9",
#                         "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
#                         "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
#                         "शून्य": "0", "एक": "1", "दो": "2", "तीन": "3", "चार": "4",
#                         "पांच": "5", "छह": "6", "सात": "7", "आठ": "8", "नौ": "9",
#                         "ek": "1", "do": "2", "teen": "3", "char": "4", "paanch": "5",
#                         "chhe": "6", "saat": "7", "aath": "8", "nau": "9", "nou": "9"
#                     }
                    
#                     user_prompt_lower = user_prompt.lower().strip()
#                     if user_prompt_lower in digit_map:
#                         digit = digit_map[user_prompt_lower]
#                         print(f"[VOICE->DTMF CONVERSION] '{user_prompt}' → Digit: {digit}")
                        
#                         current_state = ivr_states.get(call_sid, IVRState.LANGUAGE_SELECTION)
#                         if current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU]:
#                             await process_dtmf_input(call_sid, digit, websocket)
#                             if call_sid in speech_buffers:
#                                 speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
#                             continue
                
#                 reset_inactivity_timer(call_sid, websocket)
                
#                 if call_sid in speech_buffers:
#                     buffer_data = speech_buffers[call_sid]
                    
#                     if buffer_data["task"] and not buffer_data["task"].done():
#                         buffer_data["task"].cancel()
                    
#                     if buffer_data["text"]:
#                         buffer_data["text"] += " " + user_prompt
#                     else:
#                         buffer_data["text"] = user_prompt
                    
#                     buffer_data["last_update"] = datetime.now()
                    
#                     buffer_data["task"] = asyncio.create_task(
#                         process_accumulated_speech(call_sid, websocket)
#                     )
            
#             elif message["type"] == "dtmf":
#                 digit = message.get("digit", "")
#                 print(f"[DTMF RECEIVED] Digit: {digit}")
                
#                 if digit and call_sid:
#                     await process_dtmf_input(call_sid, digit, websocket)
            
#             else:
#                 print(f"[UNKNOWN MESSAGE TYPE] {message.get('type', 'no type')}")
                
#                 if call_sid and call_sid not in welcome_complete:
#                     welcome_complete[call_sid] = True
#                     print("→ Welcome message assumed complete after interrupt")
                
#                 reset_inactivity_timer(call_sid, websocket)
                
#                 if call_sid in speech_buffers:
#                     buffer_data = speech_buffers[call_sid]
#                     if buffer_data["task"] and not buffer_data["task"].done():
#                         buffer_data["task"].cancel()
#                     speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
                
#     except WebSocketDisconnect:
#         print(f"\n{'#'*60}")
#         print(f"CALL ENDED")
#         print(f"Call SID: {call_sid}")
#         print(f"Timestamp: {datetime.now()}")
        
#         if call_sid and call_sid in complaint_data and complaint_data[call_sid]:
#             print("\nFINAL COMPLAINT SUMMARY:")
#             print(json.dumps(complaint_data[call_sid], indent=2, ensure_ascii=False))
        
#         print(f"{'#'*60}\n")
        
#         if call_sid:
#             if call_sid in inactivity_timers:
#                 timer = inactivity_timers[call_sid]
#                 if timer and not timer.done():
#                     timer.cancel()
#                 inactivity_timers.pop(call_sid)
            
#             sessions.pop(call_sid, None)
#             if call_sid in speech_buffers:
#                 buffer_data = speech_buffers[call_sid]
#                 if buffer_data["task"] and not buffer_data["task"].done():
#                     buffer_data["task"].cancel()
#                 speech_buffers.pop(call_sid)
#             processing_locks.pop(call_sid, None)
#             ivr_states.pop(call_sid, None)
#             complaint_data.pop(call_sid, None)
#             last_activity.pop(call_sid, None)
#             welcome_complete.pop(call_sid, None)

# if __name__ == "__main__":
#     print(f"\n{'*'*60}")
#     print(f"NITINIDHI SMART IVR SYSTEM")
#     print(f"{'*'*60}")
#     print(f"Server starting on port {PORT}")
#     print(f"WebSocket URL: {WS_URL}")
#     print(f"Speech timeout: {SPEECH_TIMEOUT}s")
#     print(f"Inactivity timeout: {INACTIVITY_TIMEOUT}s")
#     print(f"{'*'*60}\n")
#     uvicorn.run(app, host="0.0.0.0", port=PORT)





































# import os
# import json
# import uvicorn
# import asyncio
# import google.generativeai as genai
# from fastapi import FastAPI, WebSocket, WebSocketDisconnect
# from fastapi.responses import Response
# from dotenv import load_dotenv
# from datetime import datetime
# from enum import Enum
# import random
# import sys
# from twilio.rest import Client
# sys.stdout.reconfigure(encoding='utf-8')

# # Load environment variables
# load_dotenv()

# # --- Configuration ---
# PORT = int(os.getenv("PORT", "8080"))
# DOMAIN = os.getenv("NGROK_URL") 
# if not DOMAIN:
#     raise ValueError("NGROK_URL environment variable not set.")
# WS_URL = f"wss://{DOMAIN}/ws"

# # Speech detection settings
# SPEECH_TIMEOUT = 0.8
# MIN_PROMPT_LENGTH = 1
# INACTIVITY_TIMEOUT = 10.0

# # IVR States
# class IVRState(Enum):
#     LANGUAGE_SELECTION = "language_selection"
#     MAIN_MENU = "main_menu"
#     COMPLAINT_MENU = "complaint_menu"
#     AI_COMPLAINT_FILING = "ai_complaint_filing"
#     AI_GENERAL_ASSISTANCE = "ai_general_assistance"
#     COMPLAINT_FILED = "complaint_filed"

# # Valid complaint domains
# COMPLAINT_DOMAINS = [
#     "Ration aur Food Supply",
#     "Pension, Scholarship ya DBT",
#     "Health ya Hospital",
#     "Bijli, Paani ya Sadak",
#     "Sarkari karmchari ke vyavhaar"
# ]

# # IVR Prompts
# IVR_PROMPTS = {
#     "welcome": {
#         "hi": "Namaskar! NitiNidhi seva kendra mein aapka swagat hai. Yeh call muft hai. Hindi mein jaari rakhne ke liye 1 dabaye. English ke liye 2 dabaye.",
#         "en": "Hello! Welcome to NitiNidhi Service Center. This call is free. Press 1 for Hindi. Press 2 for English."
#     },
#     "main_menu": {
#         "hi": "Dhanyavaad. Sarkari Yojnaon ki jankari ke liye 1 dabaye. Shikayat darj karne ya status jaanne ke liye 2 dabaye. Sarkari Services ke liye 3 dabaye. Apne Documents se judi jankari ke liye 4 dabaye. Dobara menu sunne ke liye 9 dabaye.",
#         "en": "Thank you. Press 1 for Government Schemes information. Press 2 to file a complaint or check status. Press 3 for Government Services. Press 4 for Document related information. Press 9 to hear the menu again."
#     },
#     "complaint_menu": {
#         "hi": "Aap shikayat seva mein hain. Nayi shikayat darj karne ke liye 1 dabaye. Apni shikayat ka status jaanne ke liye 2 dabaye. Pichhle menu ke liye 9 dabaye.",
#         "en": "You are in the complaint service. Press 1 to file a new complaint. Press 2 to check your complaint status. Press 9 for previous menu."
#     },
#     "ai_activation": {
#         "hi": "Kripya apni shikayat ka vishay bataiye. Main aapki madad karunga.",
#         "en": "Please describe your complaint. I will help you."
#     },
#     "ai_general": {
#         "hi": "Main aapki madad ke liye yahan hoon. Aap mujhse kuch bhi pooch sakte hain.",
#         "en": "I am here to help you. You can ask me anything."
#     }
# }

# # FIXED: Updated system prompt to ask for duration
# COMPLAINT_SYSTEM_PROMPT = """You are a helpful government complaint assistant for NitiNidhi Service Center that communicates in Hindi.

# **Your Task**: Help users file complaints by collecting required information in a natural, conversational manner.

# **Required Information to Collect (IN THIS ORDER)**:
# 1. **Description** (विवरण): What is the complaint about?
# 2. **Location** (स्थान): Where did this issue occur? (Need complete address or area name)
# 3. **Duration** (अवधि): How many days has this problem been occurring? (यह समस्या कितने दिनों से है?)

# **Valid Complaint Domains** (शिकायत के क्षेत्र):
# - Ration aur Food Supply (राशन और खाद्य आपूर्ति)
# - Pension, Scholarship ya DBT (पेंशन, छात्रवृत्ति या DBT)
# - Health ya Hospital (स्वास्थ्य या अस्पताल)
# - Bijli, Paani ya Sadak (बिजली, पानी या सड़क)
# - Sarkari karmchari ke vyavhaar (सरकारी कर्मचारी का व्यवहार)

# **Conversation Flow Rules**:
# 1. Always respond in Hindi (Devanagari script)
# 2. Be polite, patient, and empathetic
# 3. Ask ONE question at a time
# 4. After getting description, ask: "Kripya apna area ya pata bataiye jahan yeh samasya hai?"
# 5. After getting location, ask: "Yeh samasya kitne dino se hai?"
# 6. After getting duration, confirm ALL details and respond with: "COMPLAINT_READY|[category]|[description]|[location]|[duration]"
# 7. If user mentions an invalid topic, politely guide them to valid domains
# 8. Extract and remember all information as conversation progresses
# 9. Do not use special characters, bullet points, or emojis
# 10. Spell out numbers in Hindi words
# 11. Keep responses concise and clear

# **Example Conversation**:
# User: "Mere area mein paani nahi aa raha hai"
# You: "Main samajh gaya. Aap paani ki samasya ke baare mein baat kar rahe hain. Kripya apna area ya pata bataiye jahan yeh samasya hai?"
# User: "Kothrud, Pune"
# You: "Dhanyavaad. Yeh samasya kitne dino se hai?"
# User: "Teen din se"
# You: "COMPLAINT_READY|Bijli, Paani ya Sadak|Area mein paani nahi aa raha hai|Kothrud, Pune|Teen din"

# Start by asking the user to describe their complaint."""

# # General AI assistant prompt
# GENERAL_AI_PROMPT = """You are a helpful AI assistant for NitiNidhi Service Center that communicates in English.

# **Your Role**: Help users with general queries, guide them to appropriate services, and provide information.

# **Rules**:
# 1. Always respond in English
# 2. Be polite, helpful, and conversational
# 3. Provide information about government schemes, services, and documents
# 4. If user wants to file a complaint, guide them to use the menu options
# 5. Do not use special characters, bullet points, or emojis
# 6. Keep responses concise and clear
# 7. This is a phone conversation, so responses will be spoken aloud

# Engage with the user naturally and help them with their queries."""

# # --- Gemini API Initialization ---
# GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
# if not GOOGLE_API_KEY:
#     raise ValueError("GOOGLE_API_KEY environment variable not set.")

# genai.configure(api_key=GOOGLE_API_KEY)

# # --- Twilio Client Initialization ---
# TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
# TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
# TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER")

# if not TWILIO_ACCOUNT_SID or not TWILIO_AUTH_TOKEN or not TWILIO_PHONE_NUMBER:
#     raise ValueError("Twilio credentials not set in environment variables.")

# twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)

# # Store active sessions
# sessions = {}
# speech_buffers = {}
# processing_locks = {}
# ivr_states = {}
# complaint_data = {}
# inactivity_timers = {}
# last_activity = {}
# welcome_complete = {}
# caller_phone_numbers = {}

# # Create FastAPI app
# app = FastAPI()

# def generate_complaint_id():
#     """Generate a unique complaint ID"""
#     timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
#     random_num = random.randint(1000, 9999)
#     return f"CN{timestamp}{random_num}"

# async def send_complaint_sms(phone_number, complaint_id, language="hi"):
#     """Send SMS confirmation for complaint filing"""
#     try:
#         # FIXED: Better phone number formatting
#         phone_number = phone_number.strip()
        
#         # Remove any non-digit characters except +
#         import re
#         phone_number = re.sub(r'[^\d+]', '', phone_number)
        
#         # Add + if not present and number doesn't start with it
#         if not phone_number.startswith('+'):
#             phone_number = '+' + phone_number
        
#         print(f"\n{'='*60}")
#         print(f"PREPARING SMS")
#         print(f"{'='*60}")
#         print(f"To: {phone_number}")
#         print(f"Complaint ID: {complaint_id}")
#         print(f"Language: {language}")
#         print(f"{'='*60}\n")
        
#         # Create SMS message based on language
#         if language == "hi":
#             message_body = f"Namaskar! Aapki shikayat safalta purvak darj ki gayi hai. Aapki complaint ID hai: {complaint_id}. Dhanyavaad - NitiNidhi Service Center"
#         else:
#             message_body = f"Hello! Your complaint has been successfully registered. Your complaint ID is: {complaint_id}. Thank you - NitiNidhi Service Center"
        
#         # Send SMS using Twilio
#         message = twilio_client.messages.create(
#             body=message_body,
#             from_=TWILIO_PHONE_NUMBER,
#             to=phone_number
#         )
        
#         print(f"\n{'*'*60}")
#         print(f"SMS SENT SUCCESSFULLY")
#         print(f"{'*'*60}")
#         print(f"To: {phone_number}")
#         print(f"Complaint ID: {complaint_id}")
#         print(f"Message SID: {message.sid}")
#         print(f"Status: {message.status}")
#         print(f"{'*'*60}\n")
        
#         return True
        
#     except Exception as e:
#         print(f"\n{'!'*60}")
#         print(f"ERROR SENDING SMS")
#         print(f"{'!'*60}")
#         print(f"Error: {e}")
#         print(f"Phone: {phone_number}")
#         print(f"Complaint ID: {complaint_id}")
#         print(f"{'!'*60}\n")
#         return False

# async def mark_welcome_complete(call_sid):
#     """Mark welcome message as complete after it should have finished playing"""
#     await asyncio.sleep(8)
#     if call_sid in welcome_complete:
#         welcome_complete[call_sid] = True
#         print(f"[WELCOME COMPLETE] Call {call_sid} - User can now interact with menus")

# async def activate_general_ai(call_sid, websocket):
#     """Activate general AI assistant when user is inactive"""
#     await asyncio.sleep(INACTIVITY_TIMEOUT)
    
#     current_state = ivr_states.get(call_sid)
    
#     # Only activate AI if still in menu state and welcome is complete
#     if current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU] and welcome_complete.get(call_sid, False):
#         print(f"\n{'!'*60}")
#         print(f"INACTIVITY DETECTED - ACTIVATING GENERAL AI")
#         print(f"Call SID: {call_sid}")
#         print(f"Previous State: {current_state.value}")
#         print(f"{'!'*60}\n")
        
#         ivr_states[call_sid] = IVRState.AI_GENERAL_ASSISTANCE
        
#         # Initialize general AI chat session
#         model = genai.GenerativeModel(
#             model_name='gemini-2.5-flash',
#             system_instruction=GENERAL_AI_PROMPT
#         )
#         sessions[call_sid]["chat"] = model.start_chat(history=[])
        
#         user_language = sessions[call_sid].get("language", "hi")
#         response_text = IVR_PROMPTS["ai_general"][user_language]
        
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )
#         print(f"→ AI activated and sent greeting\n")

# def reset_inactivity_timer(call_sid, websocket):
#     """Reset the inactivity timer"""
#     if call_sid not in welcome_complete:
#         welcome_complete[call_sid] = True
    
#     if call_sid in inactivity_timers:
#         timer = inactivity_timers[call_sid]
#         if timer and not timer.done():
#             timer.cancel()
    
#     last_activity[call_sid] = datetime.now()
#     inactivity_timers[call_sid] = asyncio.create_task(
#         activate_general_ai(call_sid, websocket)
#     )

# async def process_dtmf_input(call_sid, digit, websocket):
#     """Process DTMF input based on current IVR state"""
#     current_state = ivr_states.get(call_sid, IVRState.LANGUAGE_SELECTION)
    
#     if call_sid not in sessions:
#         sessions[call_sid] = {"language": "hi"}
    
#     user_language = sessions[call_sid].get("language", "hi")
    
#     print(f"\n{'='*60}")
#     print(f"DTMF Input Processing")
#     print(f"Call SID: {call_sid}")
#     print(f"Current State: {current_state.value}")
#     print(f"Digit Pressed: {digit}")
#     print(f"Language: {user_language}")
#     print(f"{'='*60}\n")
    
#     reset_inactivity_timer(call_sid, websocket)
    
#     response_text = None
    
#     if current_state == IVRState.LANGUAGE_SELECTION:
#         if digit == "1":
#             sessions[call_sid]["language"] = "hi"
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"]["hi"]
#             print("→ Language selected: Hindi")
#             print("→ Moving to MAIN_MENU")
#         elif digit == "2":
#             sessions[call_sid]["language"] = "en"
#             ivr_states[call_sid] = IVRState.AI_GENERAL_ASSISTANCE
            
#             model = genai.GenerativeModel(
#                 model_name='gemini-2.5-flash',
#                 system_instruction=GENERAL_AI_PROMPT
#             )
#             sessions[call_sid]["chat"] = model.start_chat(history=[])
            
#             response_text = IVR_PROMPTS["ai_general"]["en"]
#             print("→ Language selected: English")
#             print("→ AI GENERAL ASSISTANCE ACTIVATED")
#         else:
#             response_text = IVR_PROMPTS["welcome"]["hi"] + " " + IVR_PROMPTS["welcome"]["en"]
#             print("→ Invalid input, repeating welcome message")
    
#     elif current_state == IVRState.MAIN_MENU:
#         if digit == "1":
#             response_text = "Yojnaon ki jankari jald hi uplabdh hogi. Mukhya menu ke liye 9 dabaye." if user_language == "hi" else "Scheme information will be available soon. Press 9 for main menu."
#             print("→ Option 1: Government Schemes (Not implemented)")
#         elif digit == "2":
#             ivr_states[call_sid] = IVRState.COMPLAINT_MENU
#             response_text = IVR_PROMPTS["complaint_menu"][user_language]
#             print("→ Moving to COMPLAINT_MENU")
#         elif digit == "3":
#             response_text = "Sarkari services jald hi uplabdh hongi. Mukhya menu ke liye 9 dabaye." if user_language == "hi" else "Government services will be available soon. Press 9 for main menu."
#             print("→ Option 3: Government Services (Not implemented)")
#         elif digit == "4":
#             response_text = "Document jankari jald hi uplabdh hogi. Mukhya menu ke liye 9 dabaye." if user_language == "hi" else "Document information will be available soon. Press 9 for main menu."
#             print("→ Option 4: Documents (Not implemented)")
#         elif digit == "9":
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#             print("→ Repeating main menu")
#         else:
#             response_text = "Galat chunav. " + IVR_PROMPTS["main_menu"][user_language] if user_language == "hi" else "Invalid choice. " + IVR_PROMPTS["main_menu"]["en"]
#             print("→ Invalid input")
    
#     elif current_state == IVRState.COMPLAINT_MENU:
#         if digit == "1":
#             ivr_states[call_sid] = IVRState.AI_COMPLAINT_FILING
#             model = genai.GenerativeModel(
#                 model_name='gemini-2.5-flash',
#                 system_instruction=COMPLAINT_SYSTEM_PROMPT
#             )
#             sessions[call_sid]["chat"] = model.start_chat(history=[])
#             complaint_data[call_sid] = {}
#             response_text = IVR_PROMPTS["ai_activation"][user_language]
#             print("\n" + "+"*60)
#             print("AI COMPLAINT SYSTEM ACTIVATED")
#             print("+"*60)
#             print("→ Gemini model initialized for complaint filing")
#             print("→ User can now speak naturally to file complaint")
#         elif digit == "2":
#             response_text = "Shikayat status seva jald hi uplabdh hogi. Pichhle menu ke liye 9 dabaye." if user_language == "hi" else "Complaint status service will be available soon. Press 9 for previous menu."
#             print("→ Option 2: Complaint Status (Not implemented)")
#         elif digit == "9":
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#             print("→ Returning to MAIN_MENU")
#         else:
#             response_text = "Galat chunav. " + IVR_PROMPTS["complaint_menu"][user_language] if user_language == "hi" else "Invalid choice. " + IVR_PROMPTS["complaint_menu"]["en"]
#             print("→ Invalid input")
    
#     elif current_state == IVRState.AI_GENERAL_ASSISTANCE:
#         if digit == "1":
#             sessions[call_sid]["language"] = "hi"
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"]["hi"]
#             print("→ User pressed 1 in AI mode, setting Hindi and going to MAIN_MENU")
#         elif digit == "2":
#             sessions[call_sid]["language"] = "en"
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"]["en"]
#             print("→ User pressed 2 in AI mode, setting English and going to MAIN_MENU")
#         elif digit == "9":
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#             print("→ User pressed 9, returning to MAIN_MENU")
#         else:
#             print(f"→ User pressed {digit} during AI assistance, ignoring")
#             return
    
#     if response_text:
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )
#         print(f"\n→ Response sent: {response_text[:100]}...\n")

# async def process_ai_complaint(call_sid, user_input, websocket):
#     """Process user input during AI complaint filing"""
#     chat_session = sessions[call_sid].get("chat")
#     user_language = sessions[call_sid].get("language", "hi")
    
#     print(f"\n{'~'*60}")
#     print(f"AI COMPLAINT PROCESSING")
#     print(f"Call SID: {call_sid}")
#     print(f"User Input: {user_input}")
#     print(f"{'~'*60}\n")
    
#     if not chat_session:
#         print("ERROR: No chat session found!")
#         return
    
#     try:
#         response = await chat_session.send_message_async(user_input)
#         response_text = response.text.strip()
        
#         print(f"AI Response: {response_text}\n")
        
#         # FIXED: Check if complaint is ready with all 4 fields including duration
#         if response_text.startswith("COMPLAINT_READY|"):
#             parts = response_text.split("|")
#             if len(parts) == 5:  # FIXED: Now expecting 5 parts (including duration)
#                 category = parts[1]
#                 description = parts[2]
#                 location = parts[3]
#                 duration = parts[4]
                
#                 complaint_id = generate_complaint_id()
                
#                 # Store complaint data
#                 complaint_info = {
#                     "complaint_id": complaint_id,
#                     "category": category,
#                     "description": description,
#                     "location": location,
#                     "duration": duration,
#                     "timestamp": datetime.now().isoformat(),
#                     "language": user_language
#                 }
#                 complaint_data[call_sid] = complaint_info
                
#                 print("\n" + "="*60)
#                 print("COMPLAINT READY - FILED SUCCESSFULLY")
#                 print("="*60)
#                 print(f"Complaint ID: {complaint_id}")
#                 print(f"Category: {category}")
#                 print(f"Description: {description}")
#                 print(f"Location: {location}")
#                 print(f"Duration: {duration}")
#                 print(f"Timestamp: {complaint_info['timestamp']}")
#                 print(f"Language: {user_language}")
#                 print("="*60 + "\n")
                
#                 # FIXED: Send confirmation to user (SMS will be sent after call ends)
#                 confirmation_text = f"Aapki shikayat darj ki gayi hai. Aapki complaint ID hai {complaint_id}. Jald hi aapko SMS bhi milega. Dhanyavaad!" if user_language == "hi" else f"Your complaint has been filed. Your complaint ID is {complaint_id}. You will receive an SMS shortly. Thank you!"
                
#                 await websocket.send_text(
#                     json.dumps({
#                         "type": "text",
#                         "token": confirmation_text,
#                         "last": True
#                     })
#                 )
                
#                 ivr_states[call_sid] = IVRState.COMPLAINT_FILED
#                 print(f"→ State changed to COMPLAINT_FILED\n")
#                 print(f"→ SMS will be sent after call ends\n")
#         else:
#             # Send AI response to user
#             await websocket.send_text(
#                 json.dumps({
#                     "type": "text",
#                     "token": response_text,
#                     "last": True
#                 })
#             )
#             print(f"→ AI response sent to user\n")
            
#     except Exception as e:
#         print(f"ERROR in AI processing: {e}\n")
        
#         error_msg = "Kshama karein, kuch samassya ho gayi hai. Kripya thodi der baad punah prayas karein." if user_language == "hi" else "Sorry, there was an issue. Please try again later."
        
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": error_msg,
#                 "last": True
#             })
#         )

# async def process_ai_general(call_sid, user_input, websocket):
#     """Process user input during general AI assistance"""
#     chat_session = sessions[call_sid].get("chat")
    
#     print(f"\n{'~'*60}")
#     print(f"AI GENERAL ASSISTANCE")
#     print(f"Call SID: {call_sid}")
#     print(f"User Input: {user_input}")
#     print(f"{'~'*60}\n")
    
#     if not chat_session:
#         print("ERROR: No chat session found!")
#         return
    
#     try:
#         response = await chat_session.send_message_async(user_input)
#         response_text = response.text.strip()
        
#         print(f"AI Response: {response_text}\n")
        
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )
#         print(f"→ AI response sent to user\n")
            
#     except Exception as e:
#         print(f"ERROR in AI processing: {e}\n")

# async def process_accumulated_speech(call_sid, websocket):
#     """Process accumulated speech after timeout"""
#     await asyncio.sleep(SPEECH_TIMEOUT)
    
#     if call_sid not in speech_buffers:
#         return
    
#     buffer_data = speech_buffers[call_sid]
#     accumulated_text = buffer_data["text"].strip()
    
#     if len(accumulated_text) < MIN_PROMPT_LENGTH:
#         speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
#         return
    
#     time_since_update = (datetime.now() - buffer_data["last_update"]).total_seconds()
#     if time_since_update < SPEECH_TIMEOUT:
#         return
    
#     if call_sid in processing_locks and processing_locks[call_sid]:
#         return
    
#     processing_locks[call_sid] = True
    
#     try:
#         current_state = ivr_states.get(call_sid, IVRState.LANGUAGE_SELECTION)
        
#         print(f"[PROCESSING ACCUMULATED] Text: '{accumulated_text}' | State: {current_state.value}")
        
#         # DTMF Detection
#         digit = None
        
#         if len(accumulated_text) == 1 and accumulated_text.isdigit():
#             digit = accumulated_text
#             print(f"[DTMF Pattern 1] Single digit character: {digit}")
        
#         elif len(accumulated_text) <= 5:
#             digit_map = {
#                 "0": "0", "1": "1", "2": "2", "3": "3", "4": "4", 
#                 "5": "5", "6": "6", "7": "7", "8": "8", "9": "9",
#                 "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
#                 "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
#                 "एक": "1", "दो": "2", "तीन": "3", "चार": "4", "नौ": "9",
#                 "ek": "1", "do": "2", "teen": "3", "char": "4", "nau": "9", "nou": "9"
#             }
            
#             text_lower = accumulated_text.lower().strip()
#             if text_lower in digit_map:
#                 digit = digit_map[text_lower]
#                 print(f"[DTMF Pattern 2] Spoken digit '{accumulated_text}' → {digit}")
        
#         # Process based on state
#         if digit and current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU]:
#             await process_dtmf_input(call_sid, digit, websocket)
#         elif current_state == IVRState.AI_COMPLAINT_FILING:
#             await process_ai_complaint(call_sid, accumulated_text, websocket)
#         elif current_state == IVRState.AI_GENERAL_ASSISTANCE:
#             await process_ai_general(call_sid, accumulated_text, websocket)
#         else:
#             print(f"Received speech in menu state: {current_state.value}")
#             print(f"Speech content: {accumulated_text}")
#             reset_inactivity_timer(call_sid, websocket)
        
#         speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
        
#     except Exception as e:
#         print(f"Error processing speech: {e}")
#     finally:
#         processing_locks[call_sid] = False

# @app.post("/twiml")
# async def twiml_endpoint():
#     """Endpoint that returns TwiML for Twilio"""
#     welcome_greeting = IVR_PROMPTS["welcome"]["hi"] + " " + IVR_PROMPTS["welcome"]["en"]
    
#     xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
#     <Response>
#     <Connect>
#     <ConversationRelay url="{WS_URL}" welcomeGreeting="{welcome_greeting}" ttsProvider="ElevenLabs" voice="FGY2WhTYpPnrIDTdsKH5" language="hi-IN" dtmfDetection="true" interruptible="true" />
#     </Connect>
#     </Response>"""
    
#     return Response(content=xml_response, media_type="text/xml")

# @app.websocket("/ws")
# async def websocket_endpoint(websocket: WebSocket):
#     """WebSocket endpoint for real-time communication"""
#     await websocket.accept()
#     call_sid = None
    
#     try:
#         while True:
#             data = await websocket.receive_text()
#             message = json.loads(data)
            
#             if message["type"] == "setup":
#                 call_sid = message["callSid"]
                
#                 # FIXED: Extract caller phone number properly
#                 caller_number = message.get("from", "")
#                 if caller_number:
#                     caller_phone_numbers[call_sid] = caller_number
#                     print(f"\n{'#'*60}")
#                     print(f"CALLER PHONE NUMBER CAPTURED")
#                     print(f"Call SID: {call_sid}")
#                     print(f"Phone Number: {caller_number}")
#                     print(f"{'#'*60}\n")
                
#                 print(f"\n{'#'*60}")
#                 print(f"NEW CALL STARTED")
#                 print(f"Call SID: {call_sid}")
#                 print(f"From: {caller_number}")
#                 print(f"Timestamp: {datetime.now()}")
#                 print(f"{'#'*60}\n")
                
#                 ivr_states[call_sid] = IVRState.LANGUAGE_SELECTION
#                 speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
#                 processing_locks[call_sid] = False
#                 sessions[call_sid] = {}
#                 last_activity[call_sid] = datetime.now()
#                 welcome_complete[call_sid] = False
                
#                 asyncio.create_task(mark_welcome_complete(call_sid))
                
#                 print("→ Call setup complete. Welcome message will auto-complete in 8 seconds.")
                
#             elif message["type"] == "prompt":
#                 if not call_sid:
#                     continue

#                 user_prompt = message["voicePrompt"].strip()
                
#                 print(f"[PROMPT RECEIVED] '{user_prompt}' | Length: {len(user_prompt)} | State: {ivr_states.get(call_sid, 'unknown').value if call_sid in ivr_states else 'unknown'}")
                
#                 # Aggressive DTMF detection
#                 if len(user_prompt) <= 3:
#                     digit_map = {
#                         "0": "0", "1": "1", "2": "2", "3": "3", "4": "4", 
#                         "5": "5", "6": "6", "7": "7", "8": "8", "9": "9",
#                         "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
#                         "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
#                         "शून्य": "0", "एक": "1", "दो": "2", "तीन": "3", "चार": "4",
#                         "पांच": "5", "छह": "6", "सात": "7", "आठ": "8", "नौ": "9",
#                         "ek": "1", "do": "2", "teen": "3", "char": "4", "paanch": "5",
#                         "chhe": "6", "saat": "7", "aath": "8", "nau": "9", "nou": "9"
#                     }
                    
#                     user_prompt_lower = user_prompt.lower().strip()
#                     if user_prompt_lower in digit_map:
#                         digit = digit_map[user_prompt_lower]
#                         print(f"[VOICE->DTMF CONVERSION] '{user_prompt}' → Digit: {digit}")
                        
#                         current_state = ivr_states.get(call_sid, IVRState.LANGUAGE_SELECTION)
#                         if current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU]:
#                             await process_dtmf_input(call_sid, digit, websocket)
#                             if call_sid in speech_buffers:
#                                 speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
#                             continue
                
#                 reset_inactivity_timer(call_sid, websocket)
                
#                 if call_sid in speech_buffers:
#                     buffer_data = speech_buffers[call_sid]
                    
#                     if buffer_data["task"] and not buffer_data["task"].done():
#                         buffer_data["task"].cancel()
                    
#                     if buffer_data["text"]:
#                         buffer_data["text"] += " " + user_prompt
#                     else:
#                         buffer_data["text"] = user_prompt
                    
#                     buffer_data["last_update"] = datetime.now()
                    
#                     buffer_data["task"] = asyncio.create_task(
#                         process_accumulated_speech(call_sid, websocket)
#                     )
            
#             elif message["type"] == "dtmf":
#                 digit = message.get("digit", "")
#                 print(f"[DTMF RECEIVED] Digit: {digit}")
                
#                 if digit and call_sid:
#                     await process_dtmf_input(call_sid, digit, websocket)
            
#             else:
#                 print(f"[UNKNOWN MESSAGE TYPE] {message.get('type', 'no type')}")
                
#                 if call_sid and call_sid not in welcome_complete:
#                     welcome_complete[call_sid] = True
#                     print("→ Welcome message assumed complete after interrupt")
                
#                 reset_inactivity_timer(call_sid, websocket)
                
#                 if call_sid in speech_buffers:
#                     buffer_data = speech_buffers[call_sid]
#                     if buffer_data["task"] and not buffer_data["task"].done():
#                         buffer_data["task"].cancel()
#                     speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
                
#     except WebSocketDisconnect:
#         print(f"\n{'#'*60}")
#         print(f"CALL ENDED")
#         print(f"Call SID: {call_sid}")
#         print(f"Timestamp: {datetime.now()}")
        
#         # FIXED: Send SMS after call ends if complaint was filed
#         if call_sid and call_sid in complaint_data and complaint_data[call_sid]:
#             complaint_info = complaint_data[call_sid]
#             print("\nFINAL COMPLAINT SUMMARY:")
#             print(json.dumps(complaint_info, indent=2, ensure_ascii=False))
            
#             # Send SMS after call disconnects
#             phone_number = caller_phone_numbers.get(call_sid)
#             if phone_number:
#                 print("\n→ Sending SMS confirmation after call end...")
#                 asyncio.create_task(
#                     send_complaint_sms(
#                         phone_number,
#                         complaint_info["complaint_id"],
#                         complaint_info["language"]
#                     )
#                 )
#             else:
#                 print("\n⚠ WARNING: No phone number found, cannot send SMS")
        
#         print(f"{'#'*60}\n")
        
#         if call_sid:
#             if call_sid in inactivity_timers:
#                 timer = inactivity_timers[call_sid]
#                 if timer and not timer.done():
#                     timer.cancel()
#                 inactivity_timers.pop(call_sid)
            
#             sessions.pop(call_sid, None)
#             if call_sid in speech_buffers:
#                 buffer_data = speech_buffers[call_sid]
#                 if buffer_data["task"] and not buffer_data["task"].done():
#                     buffer_data["task"].cancel()
#                 speech_buffers.pop(call_sid)
#             processing_locks.pop(call_sid, None)
#             ivr_states.pop(call_sid, None)
#             complaint_data.pop(call_sid, None)
#             last_activity.pop(call_sid, None)
#             welcome_complete.pop(call_sid, None)
#             caller_phone_numbers.pop(call_sid, None)

# if __name__ == "__main__":
#     print(f"\n{'*'*60}")
#     print(f"NITINIDHI SMART IVR SYSTEM")
#     print(f"{'*'*60}")
#     print(f"Server starting on port {PORT}")
#     print(f"WebSocket URL: {WS_URL}")
#     print(f"Speech timeout: {SPEECH_TIMEOUT}s")
#     print(f"Inactivity timeout: {INACTIVITY_TIMEOUT}s")
#     print(f"{'*'*60}\n")
#     uvicorn.run(app, host="0.0.0.0", port=PORT)




























# import os
# import json
# import uvicorn
# import asyncio
# import google.generativeai as genai
# from fastapi import FastAPI, WebSocket, WebSocketDisconnect
# from fastapi.responses import Response
# from dotenv import load_dotenv
# from datetime import datetime
# from enum import Enum
# import random
# import sys
# from twilio.rest import Client
# import re
# sys.stdout.reconfigure(encoding='utf-8')

# # Load environment variables
# load_dotenv()
# import requests
# # Store active sessions
# sessions = {}
# speech_buffers = {}
# processing_locks = {}
# ivr_states = {}
# complaint_data = {}
# inactivity_timers = {}
# last_activity = {}
# welcome_complete = {}
# caller_phone_numbers = {}
# scheme_sessions = {}  # ADD THIS LINE
# SCHEMES_API_URL = os.getenv("SCHEMES_API_URL")
# ACCESS_TOKEN = os.getenv("ACCESS_TOKEN")

# def fetch_schemes():
#     headers = {
#         "Authorization": f"Bearer {ACCESS_TOKEN}",
#         "Content-Type": "application/json"
#     }
#     print(f"\n{'='*60}")
#     print(f"FETCHING SCHEMES FROM API")
#     print(f"URL: {SCHEMES_API_URL}")
#     print(f"{'='*60}\n")
    
#     response = requests.get(SCHEMES_API_URL, headers=headers, timeout=10)
#     response.raise_for_status()
    
#     schemes_data = response.json()
    
#     print(f"\n{'*'*60}")
#     print(f"SCHEMES API RESPONSE")
#     print(f"{'*'*60}")
#     print(f"Response Status Code: {response.status_code}")
#     print(f"Response Type: {type(schemes_data)}")
#     print(f"Response Data: {json.dumps(schemes_data, indent=2, ensure_ascii=False)}")
#     print(f"{'*'*60}\n")
    
#     return schemes_data

# # --- Configuration ---
# PORT = int(os.getenv("PORT", "8080"))
# DOMAIN = os.getenv("NGROK_URL") 
# if not DOMAIN:
#     raise ValueError("NGROK_URL environment variable not set.")
# WS_URL = f"wss://{DOMAIN}/ws"

# # Speech detection settings
# SPEECH_TIMEOUT = 0.8
# MIN_PROMPT_LENGTH = 1
# INACTIVITY_TIMEOUT = 10.0

# # IVR States
# class IVRState(Enum):
#     LANGUAGE_SELECTION = "language_selection"
#     MAIN_MENU = "main_menu"
#     COMPLAINT_MENU = "complaint_menu"
#     AI_COMPLAINT_FILING = "ai_complaint_filing"
#     AI_GENERAL_ASSISTANCE = "ai_general_assistance"
#     COMPLAINT_FILED = "complaint_filed"
#     SCHEME_RECOMMENDATION = "scheme_recommendation"
#     SCHEME_LISTENING = "scheme_listening"

# # Valid complaint domains
# COMPLAINT_DOMAINS = [
#     "Ration aur Food Supply",
#     "Pension, Scholarship ya DBT",
#     "Health ya Hospital",
#     "Bijli, Paani ya Sadak",
#     "Sarkari karmchari ke vyavhaar"
# ]

# # IVR Prompts
# IVR_PROMPTS = {
#     "welcome": {
#         "hi": "Namaskar! NitiNidhi seva kendra mein aapka swagat hai. Yeha call muft hai. Hindi mein jaari rakhne ke liye 1 dabaye. English ke liye 2 dabaye.",
#         "en": "Hello! Welcome to NitiNidhi Service Center. This call is free. Press 1 for Hindi. Press 2 for English."
#     },
#     "main_menu": {
#         "hi": "Dhanyavaad. Sarkari Yojnaon ki jankari ke liye 1 dabaye. Shikayat darj karne ya status jaanne ke liye 2 dabaye. Sarkari Services ke liye 3 dabaye. Apne Documents se judi jankari ke liye 4 dabaye. Dobara menu sunne ke liye 9 dabaye.",
#         "en": "Thank you. Press 1 for Government Schemes information. Press 2 to file a complaint or check status. Press 3 for Government Services. Press 4 for Document related information. Press 9 to hear the menu again."
#     },
#     "complaint_menu": {
#         "hi": "Aap shikayat seva mein hain. Nayi shikayat darj karne ke liye 1 dabaye. Apni shikayat ka status jaanne ke liye 2 dabaye. Pichhle menu ke liye 9 dabaye.",
#         "en": "You are in the complaint service. Press 1 to file a new complaint. Press 2 to check your complaint status. Press 9 for previous menu."
#     },
#     "ai_activation": {
#         "hi": "Kripya apni shikayat ka vishay bataiye. Main aapki madad karunga.",
#         "en": "Please describe your complaint. I will help you."
#     },
#     "ai_general": {
#         "hi": "Main aapki madad ke liye yahan hoon. Aap mujhse kuch bhi pooch sakte hain.",
#         "en": "I am here to help you. You can ask me anything."
#     }
# }

# # FIXED: Updated system prompt with clearer instructions
# COMPLAINT_SYSTEM_PROMPT = """You are a helpful government complaint assistant for NitiNidhi Service Center that communicates in Hindi.

# **Your Task**: Help users file complaints by collecting required information in a natural, conversational manner.

# **Required Information to Collect (IN THIS ORDER)**:
# 1. **Description** (विवरण): What is the complaint about?
# 2. **Location** (स्थान): Where did this issue occur? (Need complete address or area name)
# 3. **Duration** (अवधि): How many days has this problem been occurring? (यह समस्या कितने दिनों से है?)

# **Valid Complaint Domains** (शिकायत के क्षेत्र):
# - Ration aur Food Supply (राशन और खाद्य आपूर्ति)
# - Pension, Scholarship ya DBT (पेंशन, छात्रवृत्ति या DBT)
# - Health ya Hospital (स्वास्थ्य या अस्पताल)
# - Bijli, Paani ya Sadak (बिजली, पानी या सड़क)
# - Sarkari karmchari ke vyavhaar (सरकारी कर्मचारी का व्यवहार)

# **Conversation Flow Rules**:
# 1. Always respond in Hindi (Devanagari script)
# 2. Be polite, patient, and empathetic
# 3. Ask ONE question at a time
# 4. After getting description, ask: "Kripya apna area ya pata bataiye jahan yeh samasya hai?"
# 5. After getting location, ask: "Yeh samasya kitne samay se hai?"
# 6. After getting duration, confirm ALL details in one sentence, then respond ONLY with: "COMPLAINT_READY|[category]|[description]|[location]|[duration]"
# 7. Do NOT add any text before or after the COMPLAINT_READY line
# 8. If user mentions an invalid topic, politely guide them to valid domains
# 9. Extract and remember all information as conversation progresses
# 10. Do not use special characters, bullet points, or emojis
# 11. Spell out numbers in Hindi words
# 12. Keep responses concise and clear

# **CRITICAL**: When all information is collected, your ENTIRE response must be ONLY:
# COMPLAINT_READY|[category]|[description]|[location]|[duration]

# Do NOT add confirmation text or anything else. The system will handle the confirmation message.

# **Example Conversation**:
# User: "Mere area mein paani nahi aa raha hai"
# You: "Main samajh gaya. Aap paani ki samasya ke baare mein baat kar rahe hain. Kripya apna area ya pata bataiye jahan yeh samasya hai?"
# User: "Kothrud, Pune"
# You: "Dhanyavaad. Yeh samasya kitne dino se hai?"
# User: "Teen din se"
# You: "COMPLAINT_READY|Bijli, Paani ya Sadak|Area mein paani nahi aa raha hai|Kothrud, Pune|Teen din"

# Start by asking the user to describe their complaint."""

# # General AI assistant prompt
# GENERAL_AI_PROMPT = """You are a helpful AI assistant for NitiNidhi Service Center that communicates in English.

# **Your Role**: Help users with general queries, guide them to appropriate services, and provide information.

# **Rules**:
# 1. Always respond in English
# 2. Be polite, helpful, and conversational
# 3. Provide information about government schemes, services, and documents
# 4. If user wants to file a complaint, guide them to use the menu options
# 5. Do not use special characters, bullet points, or emojis
# 6. Keep responses concise and clear
# 7. This is a phone conversation, so responses will be spoken aloud

# Engage with the user naturally and help them with their queries."""

# # --- Gemini API Initialization ---
# GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
# if not GOOGLE_API_KEY:
#     raise ValueError("GOOGLE_API_KEY environment variable not set.")

# genai.configure(api_key=GOOGLE_API_KEY)

# # --- Twilio Client Initialization ---
# TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
# TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
# TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER")

# if not TWILIO_ACCOUNT_SID or not TWILIO_AUTH_TOKEN or not TWILIO_PHONE_NUMBER:
#     raise ValueError("Twilio credentials not set in environment variables.")

# twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)

# # Store active sessions
# sessions = {}
# speech_buffers = {}
# processing_locks = {}
# ivr_states = {}
# complaint_data = {}
# inactivity_timers = {}
# last_activity = {}
# welcome_complete = {}
# caller_phone_numbers = {}

# # Create FastAPI app
# app = FastAPI()

# def generate_complaint_id():
#     """Generate a unique complaint ID"""
#     timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
#     random_num = random.randint(1000, 9999)
#     return f"CN{timestamp}{random_num}"

# async def send_complaint_sms(phone_number, complaint_id, language="hi"):
#     """Send SMS confirmation for complaint filing"""
#     try:
#         # Clean phone number
#         phone_number = phone_number.strip()
#         phone_number = re.sub(r'[^\d+]', '', phone_number)
        
#         if not phone_number.startswith('+'):
#             phone_number = '+' + phone_number
        
#         print(f"\n{'='*60}")
#         print(f"PREPARING SMS")
#         print(f"{'='*60}")
#         print(f"To: {phone_number}")
#         print(f"Complaint ID: {complaint_id}")
#         print(f"Language: {language}")
#         print(f"{'='*60}\n")
        
#         # Create SMS message based on language
#         if language == "hi":
#             message_body = f"Namaskar! Aapki shikayat safalta purvak darj ki gayi hai. Aapki complaint ID hai: {complaint_id}. Dhanyavaad - NitiNidhi Service Center"
#         else:
#             message_body = f"Hello! Your complaint has been successfully registered. Your complaint ID is: {complaint_id}. Thank you - NitiNidhi Service Center"
        
#         # Send SMS using Twilio
#         message = twilio_client.messages.create(
#             body=message_body,
#             from_=TWILIO_PHONE_NUMBER,
#             to=phone_number
#         )
        
#         print(f"\n{'*'*60}")
#         print(f"SMS SENT SUCCESSFULLY")
#         print(f"{'*'*60}")
#         print(f"To: {phone_number}")
#         print(f"Complaint ID: {complaint_id}")
#         print(f"Message SID: {message.sid}")
#         print(f"Status: {message.status}")
#         print(f"{'*'*60}\n")
        
#         return True
        
#     except Exception as e:
#         print(f"\n{'!'*60}")
#         print(f"ERROR SENDING SMS")
#         print(f"{'!'*60}")
#         print(f"Error: {e}")
#         print(f"Phone: {phone_number}")
#         print(f"Complaint ID: {complaint_id}")
#         print(f"{'!'*60}\n")
#         return False

# async def mark_welcome_complete(call_sid):
#     """Mark welcome message as complete after it should have finished playing"""
#     await asyncio.sleep(8)
#     if call_sid in welcome_complete:
#         welcome_complete[call_sid] = True
#         print(f"[WELCOME COMPLETE] Call {call_sid} - User can now interact with menus")

# async def activate_general_ai(call_sid, websocket):
#     """Activate general AI assistant when user is inactive"""
#     await asyncio.sleep(INACTIVITY_TIMEOUT)
    
#     current_state = ivr_states.get(call_sid)
    
#     # Only activate AI if still in menu state and welcome is complete
#     if current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU] and welcome_complete.get(call_sid, False):
#         print(f"\n{'!'*60}")
#         print(f"INACTIVITY DETECTED - ACTIVATING GENERAL AI")
#         print(f"Call SID: {call_sid}")
#         print(f"Previous State: {current_state.value}")
#         print(f"{'!'*60}\n")
        
#         ivr_states[call_sid] = IVRState.AI_GENERAL_ASSISTANCE
        
#         # Initialize general AI chat session
#         model = genai.GenerativeModel(
#             model_name='gemini-2.5-flash',
#             system_instruction=GENERAL_AI_PROMPT
#         )
#         sessions[call_sid]["chat"] = model.start_chat(history=[])
        
#         user_language = sessions[call_sid].get("language", "hi")
#         response_text = IVR_PROMPTS["ai_general"][user_language]
        
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )
#         print(f"→ AI activated and sent greeting\n")

# def reset_inactivity_timer(call_sid, websocket):
#     """Reset the inactivity timer"""
#     if call_sid not in welcome_complete:
#         welcome_complete[call_sid] = True
    
#     if call_sid in inactivity_timers:
#         timer = inactivity_timers[call_sid]
#         if timer and not timer.done():
#             timer.cancel()
    
#     last_activity[call_sid] = datetime.now()
#     inactivity_timers[call_sid] = asyncio.create_task(
#         activate_general_ai(call_sid, websocket)
#     )

# async def process_dtmf_input(call_sid, digit, websocket):
#     """Process DTMF input based on current IVR state"""
#     current_state = ivr_states.get(call_sid, IVRState.LANGUAGE_SELECTION)
    
#     if call_sid not in sessions:
#         sessions[call_sid] = {"language": "hi"}
    
#     user_language = sessions[call_sid].get("language", "hi")
    
#     print(f"\n{'='*60}")
#     print(f"DTMF Input Processing")
#     print(f"Call SID: {call_sid}")
#     print(f"Current State: {current_state.value}")
#     print(f"Digit Pressed: {digit}")
#     print(f"Language: {user_language}")
#     print(f"{'='*60}\n")
    
#     reset_inactivity_timer(call_sid, websocket)
    
#     response_text = None
    
#     if current_state == IVRState.LANGUAGE_SELECTION:
#         if digit == "1":
#             sessions[call_sid]["language"] = "hi"
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"]["hi"]
#             print("→ Language selected: Hindi")
#             print("→ Moving to MAIN_MENU")
#         elif digit == "2":
#             sessions[call_sid]["language"] = "en"
#             ivr_states[call_sid] = IVRState.AI_GENERAL_ASSISTANCE
            
#             model = genai.GenerativeModel(
#                 model_name='gemini-2.5-flash',
#                 system_instruction=GENERAL_AI_PROMPT
#             )
#             sessions[call_sid]["chat"] = model.start_chat(history=[])
            
#             response_text = IVR_PROMPTS["ai_general"]["en"]
#             print("→ Language selected: English")
#             print("→ AI GENERAL ASSISTANCE ACTIVATED")
#         else:
#             response_text = IVR_PROMPTS["welcome"]["hi"] + " " + IVR_PROMPTS["welcome"]["en"]
#             print("→ Invalid input, repeating welcome message")
    
#     elif current_state == IVRState.MAIN_MENU:
#         if digit == "1":
#             try:
#                 schemes = fetch_schemes()
#                 print(f"\n{'~'*60}")
#                 print(f"SCHEMES PROCESSING DEBUG")
#                 print(f"Schemes variable type: {type(schemes)}")
#                 print(f"Schemes variable value: {schemes}")
#                 print(f"Is schemes empty? {not schemes}")
#                 print(f"{'~'*60}\n")
                
#                 if not schemes:
#                     response_text = "Abhi yojna ki jankari uplabdh nahi hai." if user_language == "hi" else "Scheme information is not available right now."
#                     print("→ No schemes available")
#                 else:
#                     # Parse schemes data
#                     if isinstance(schemes, dict):
#                         schemes_list = schemes.get('results', schemes.get('data', schemes.get('schemes', [])))
#                         if isinstance(schemes_list, list) and len(schemes_list) > 0:
#                             pass  # schemes_list is ready
#                         else:
#                             schemes_list = list(schemes.values()) if schemes else []
#                             if not schemes_list:
#                                 response_text = "Abhi yojna ki jankari uplabdh nahi hai." if user_language == "hi" else "Scheme information is not available right now."
#                                 print("→ Schemes data is empty")
#                                 await websocket.send_text(json.dumps({"type": "text", "token": response_text, "last": True}))
#                                 return
#                     elif isinstance(schemes, list) and len(schemes) > 0:
#                         schemes_list = schemes
#                     else:
#                         response_text = "Abhi yojna ki jankari uplabdh nahi hai." if user_language == "hi" else "Scheme information is not available right now."
#                         print("→ Invalid schemes format")
#                         await websocket.send_text(json.dumps({"type": "text", "token": response_text, "last": True}))
#                         return
                    
#                     # Select random scheme
#                     random_scheme = random.choice(schemes_list)
                    
#                     # Store schemes data in session
#                     scheme_sessions[call_sid] = {
#                         "schemes": schemes_list, 
#                         "index": 0,
#                         "current_scheme": random_scheme
#                     }
                    
#                     # Change state to SCHEME_RECOMMENDATION
#                     ivr_states[call_sid] = IVRState.SCHEME_RECOMMENDATION
                    
#                     # Get scheme name
#                     scheme_name = random_scheme.get('name', random_scheme.get('title', 'Unknown Scheme')) if isinstance(random_scheme, dict) else str(random_scheme)
                    
#                     # Create response with option to hear all schemes
#                     if user_language == "hi":
#                         response_text = f"Aapke liye yeh yojna sujhaayi ja rahi hai: {scheme_name}. Saari yojnaon ko sunne ke liye 5 dabaye. Mukhya menu ke liye 9 dabaye."
#                     else:
#                         response_text = f"Here is a recommended scheme for you: {scheme_name}. Press 5 to hear all schemes. Press 9 for main menu."
                    
#                     print(f"→ Scheme recommended: {scheme_name}")
#                     print(f"→ Total schemes available: {len(schemes_list)}")
                    
#             except Exception as e:
#                 print(f"ERROR fetching schemes: {e}")
#                 response_text = "Yojna jankari laane mein samasya hui. Kripya baad mein prayas karein." if user_language == "hi" else "There was a problem fetching scheme information. Please try again later."

#         elif digit == "2":
#             ivr_states[call_sid] = IVRState.COMPLAINT_MENU
#             response_text = IVR_PROMPTS["complaint_menu"][user_language]
#             print("→ Moving to COMPLAINT_MENU")
#         elif digit == "3":
#             response_text = "Sarkari services jald hi uplabdh hongi. Mukhya menu ke liye 9 dabaye." if user_language == "hi" else "Government services will be available soon. Press 9 for main menu."
#             print("→ Option 3: Government Services (Not implemented)")
#         elif digit == "4":
#             response_text = "Document jankari jald hi uplabdh hogi. Mukhya menu ke liye 9 dabaye." if user_language == "hi" else "Document information will be available soon. Press 9 for main menu."
#             print("→ Option 4: Documents (Not implemented)")
#         elif digit == "9":
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#             print("→ Repeating main menu")
#         else:
#             response_text = "Galat chunav. " + IVR_PROMPTS["main_menu"][user_language] if user_language == "hi" else "Invalid choice. " + IVR_PROMPTS["main_menu"]["en"]
#             print("→ Invalid input")
    
#     elif current_state == IVRState.SCHEME_RECOMMENDATION:
#         if digit == "5":
#             # Start reading all schemes
#             if call_sid in scheme_sessions and scheme_sessions[call_sid].get("schemes"):
#                 schemes_list = scheme_sessions[call_sid]["schemes"]
#                 ivr_states[call_sid] = IVRState.SCHEME_LISTENING
#                 scheme_sessions[call_sid]["index"] = 0
                
#                 # Read first scheme
#                 first_scheme = schemes_list[0]
#                 scheme_name = first_scheme.get('name', first_scheme.get('title', 'Unknown Scheme')) if isinstance(first_scheme, dict) else str(first_scheme)
                
#                 # Get scheme description if available
#                 scheme_desc = first_scheme.get('description', first_scheme.get('desc', '')) if isinstance(first_scheme, dict) else ''
                
#                 if user_language == "hi":
#                     response_text = f"Yojna {1}: {scheme_name}."
#                     if scheme_desc:
#                         response_text += f" {scheme_desc}."
#                     response_text += f" Agle yojna ke liye 6 dabaye. Mukhya menu ke liye 9 dabaye."
#                 else:
#                     response_text = f"Scheme {1}: {scheme_name}."
#                     if scheme_desc:
#                         response_text += f" {scheme_desc}."
#                     response_text += f" Press 6 for next scheme. Press 9 for main menu."
                
#                 print(f"→ Started reading all schemes (1/{len(schemes_list)})")
#             else:
#                 response_text = "Yojnaon ki jankari uplabdh nahi hai." if user_language == "hi" else "Scheme information is not available."
                
#         elif digit == "9":
#             # Return to main menu
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#             if call_sid in scheme_sessions:
#                 scheme_sessions.pop(call_sid)
#             print("→ Returning to MAIN_MENU from scheme recommendation")
#         else:
#             # Invalid input in scheme recommendation state
#             if user_language == "hi":
#                 response_text = "Galat chunav. Saari yojnaon ko sunne ke liye 5 dabaye. Mukhya menu ke liye 9 dabaye."
#             else:
#                 response_text = "Invalid choice. Press 5 to hear all schemes. Press 9 for main menu."
#             print("→ Invalid input in SCHEME_RECOMMENDATION state")
    
#     elif current_state == IVRState.SCHEME_LISTENING:
#         if digit == "6":
#             # Move to next scheme
#             if call_sid in scheme_sessions:
#                 current_index = scheme_sessions[call_sid]["index"]
#                 schemes_list = scheme_sessions[call_sid]["schemes"]
                
#                 next_index = current_index + 1
                
#                 if next_index < len(schemes_list):
#                     # Read next scheme
#                     scheme_sessions[call_sid]["index"] = next_index
#                     next_scheme = schemes_list[next_index]
#                     scheme_name = next_scheme.get('name', next_scheme.get('title', 'Unknown Scheme')) if isinstance(next_scheme, dict) else str(next_scheme)
#                     scheme_desc = next_scheme.get('description', next_scheme.get('desc', '')) if isinstance(next_scheme, dict) else ''
                    
#                     if user_language == "hi":
#                         response_text = f"Yojna {next_index + 1}: {scheme_name}."
#                         if scheme_desc:
#                             response_text += f" {scheme_desc}."
#                         response_text += f" Agle yojna ke liye 6 dabaye. Mukhya menu ke liye 9 dabaye."
#                     else:
#                         response_text = f"Scheme {next_index + 1}: {scheme_name}."
#                         if scheme_desc:
#                             response_text += f" {scheme_desc}."
#                         response_text += f" Press 6 for next scheme. Press 9 for main menu."
                    
#                     print(f"→ Reading scheme {next_index + 1}/{len(schemes_list)}")
#                 else:
#                     # Reached end of schemes
#                     if user_language == "hi":
#                         response_text = "Saari yojnaon ki jankari samapt ho gayi hai. Mukhya menu ke liye 9 dabaye."
#                     else:
#                         response_text = "You have reached the end of all schemes. Press 9 for main menu."
                    
#                     ivr_states[call_sid] = IVRState.SCHEME_RECOMMENDATION
#                     print("→ Reached end of schemes list")
#             else:
#                 response_text = "Yojnaon ki jankari uplabdh nahi hai." if user_language == "hi" else "Scheme information is not available."
                
#         elif digit == "9":
#             # Return to main menu
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#             if call_sid in scheme_sessions:
#                 scheme_sessions.pop(call_sid)
#             print("→ Returning to MAIN_MENU from scheme listening")
#         else:
#             # Invalid input while listening to schemes
#             if user_language == "hi":
#                 response_text = "Galat chunav. Agle yojna ke liye 6 dabaye. Mukhya menu ke liye 9 dabaye."
#             else:
#                 response_text = "Invalid choice. Press 6 for next scheme. Press 9 for main menu."
#             print("→ Invalid input in SCHEME_LISTENING state")
    
#     elif current_state == IVRState.COMPLAINT_MENU:
#         if digit == "1":
#             ivr_states[call_sid] = IVRState.AI_COMPLAINT_FILING
#             model = genai.GenerativeModel(
#                 model_name='gemini-2.5-flash',
#                 system_instruction=COMPLAINT_SYSTEM_PROMPT
#             )
#             sessions[call_sid]["chat"] = model.start_chat(history=[])
#             complaint_data[call_sid] = {}
#             response_text = IVR_PROMPTS["ai_activation"][user_language]
#             print("\n" + "+"*60)
#             print("AI COMPLAINT SYSTEM ACTIVATED")
#             print("+"*60)
#             print("→ Gemini model initialized for complaint filing")
#             print("→ User can now speak naturally to file complaint")
#         elif digit == "2":
#             response_text = "Shikayat status seva jald hi uplabdh hogi. Pichhle menu ke liye 9 dabaye." if user_language == "hi" else "Complaint status service will be available soon. Press 9 for previous menu."
#             print("→ Option 2: Complaint Status (Not implemented)")
#         elif digit == "9":
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#             print("→ Returning to MAIN_MENU")
#         else:
#             response_text = "Galat chunav. " + IVR_PROMPTS["complaint_menu"][user_language] if user_language == "hi" else "Invalid choice. " + IVR_PROMPTS["complaint_menu"]["en"]
#             print("→ Invalid input")
    
#     elif current_state == IVRState.AI_GENERAL_ASSISTANCE:
#         if digit == "1":
#             sessions[call_sid]["language"] = "hi"
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"]["hi"]
#             print("→ User pressed 1 in AI mode, setting Hindi and going to MAIN_MENU")
#         elif digit == "2":
#             sessions[call_sid]["language"] = "en"
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"]["en"]
#             print("→ User pressed 2 in AI mode, setting English and going to MAIN_MENU")
#         elif digit == "9":
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#             print("→ User pressed 9, returning to MAIN_MENU")
#         else:
#             print(f"→ User pressed {digit} during AI assistance, ignoring")
#             return
    
#     if response_text:
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )
#         print(f"\n→ Response sent: {response_text[:100]}...\n")
        
# async def process_ai_complaint(call_sid, user_input, websocket):
#     """Process user input during AI complaint filing"""
#     chat_session = sessions[call_sid].get("chat")
#     user_language = sessions[call_sid].get("language", "hi")
    
#     print(f"\n{'~'*60}")
#     print(f"AI COMPLAINT PROCESSING")
#     print(f"Call SID: {call_sid}")
#     print(f"User Input: {user_input}")
#     print(f"{'~'*60}\n")
    
#     if not chat_session:
#         print("ERROR: No chat session found!")
#         return
    
#     try:
#         response = await chat_session.send_message_async(user_input)
#         response_text = response.text.strip()
        
#         print(f"AI Response (raw): {response_text}\n")
        
#         # FIXED: Better parsing of COMPLAINT_READY response
#         if "COMPLAINT_READY|" in response_text:
#             # Extract only the COMPLAINT_READY line
#             complaint_line = None
#             for line in response_text.split('\n'):
#                 if line.strip().startswith("COMPLAINT_READY|"):
#                     complaint_line = line.strip()
#                     break
            
#             if not complaint_line:
#                 # Try to find it anywhere in the text
#                 match = re.search(r'COMPLAINT_READY\|([^|]+)\|([^|]+)\|([^|]+)\|([^|\n]+)', response_text)
#                 if match:
#                     category = match.group(1).strip()
#                     description = match.group(2).strip()
#                     location = match.group(3).strip()
#                     duration = match.group(4).strip()
#                 else:
#                     print("ERROR: Could not parse COMPLAINT_READY format")
#                     await websocket.send_text(
#                         json.dumps({
#                             "type": "text",
#                             "token": response_text,
#                             "last": True
#                         })
#                     )
#                     return
#             else:
#                 parts = complaint_line.split("|")
#                 if len(parts) >= 5:
#                     category = parts[1].strip()
#                     description = parts[2].strip()
#                     location = parts[3].strip()
#                     duration = parts[4].strip()
#                 else:
#                     print(f"ERROR: Expected 5 parts, got {len(parts)}")
#                     await websocket.send_text(
#                         json.dumps({
#                             "type": "text",
#                             "token": response_text,
#                             "last": True
#                         })
#                     )
#                     return
            
#             complaint_id = generate_complaint_id()
            
#             # Store complaint data
#             complaint_info = {
#                 "complaint_id": complaint_id,
#                 "category": category,
#                 "description": description,
#                 "location": location,
#                 "duration": duration,
#                 "timestamp": datetime.now().isoformat(),
#                 "language": user_language
#             }
#             complaint_data[call_sid] = complaint_info
            
#             print("\n" + "="*60)
#             print("COMPLAINT READY - FILED SUCCESSFULLY")
#             print("="*60)
#             print(f"Complaint ID: {complaint_id}")
#             print(f"Category: {category}")
#             print(f"Description: {description}")
#             print(f"Location: {location}")
#             print(f"Duration: {duration}")
#             print(f"Timestamp: {complaint_info['timestamp']}")
#             print(f"Language: {user_language}")
#             print("="*60 + "\n")
            
#             # Send confirmation to user
#             confirmation_text = f"Aapki shikayat safalta purvak darj ki gayi hai. Aapki complaint ID hai {complaint_id}. Call ke baad aapko SMS bhi milega. Dhanyavaad!" if user_language == "hi" else f"Your complaint has been successfully registered. Your complaint ID is {complaint_id}. You will receive an SMS after the call. Thank you!"
            
#             await websocket.send_text(
#                 json.dumps({
#                     "type": "text",
#                     "token": confirmation_text,
#                     "last": True
#                 })
#             )
            
#             ivr_states[call_sid] = IVRState.COMPLAINT_FILED
#             print(f"→ State changed to COMPLAINT_FILED")
#             print(f"→ Confirmation sent to user")
#             print(f"→ SMS will be sent after call ends\n")
#         else:
#             # Send AI response to user
#             await websocket.send_text(
#                 json.dumps({
#                     "type": "text",
#                     "token": response_text,
#                     "last": True
#                 })
#             )
#             print(f"→ AI response sent to user\n")
            
#     except Exception as e:
#         print(f"ERROR in AI processing: {e}\n")
        
#         error_msg = "Kshama karein, kuch samassya ho gayi hai. Kripya thodi der baad punah prayas karein." if user_language == "hi" else "Sorry, there was an issue. Please try again later."
        
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": error_msg,
#                 "last": True
#             })
#         )

# async def process_ai_general(call_sid, user_input, websocket):
#     """Process user input during general AI assistance"""
#     chat_session = sessions[call_sid].get("chat")
    
#     print(f"\n{'~'*60}")
#     print(f"AI GENERAL ASSISTANCE")
#     print(f"Call SID: {call_sid}")
#     print(f"User Input: {user_input}")
#     print(f"{'~'*60}\n")
    
#     if not chat_session:
#         print("ERROR: No chat session found!")
#         return
    
#     try:
#         response = await chat_session.send_message_async(user_input)
#         response_text = response.text.strip()
        
#         print(f"AI Response: {response_text}\n")
        
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )
#         print(f"→ AI response sent to user\n")
            
#     except Exception as e:
#         print(f"ERROR in AI processing: {e}\n")

# async def process_accumulated_speech(call_sid, websocket):
#     """Process accumulated speech after timeout"""
#     await asyncio.sleep(SPEECH_TIMEOUT)
    
#     if call_sid not in speech_buffers:
#         return
    
#     buffer_data = speech_buffers[call_sid]
#     accumulated_text = buffer_data["text"].strip()
    
#     if len(accumulated_text) < MIN_PROMPT_LENGTH:
#         speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
#         return
    
#     time_since_update = (datetime.now() - buffer_data["last_update"]).total_seconds()
#     if time_since_update < SPEECH_TIMEOUT:
#         return
    
#     if call_sid in processing_locks and processing_locks[call_sid]:
#         return
    
#     processing_locks[call_sid] = True
    
#     try:
#         current_state = ivr_states.get(call_sid, IVRState.LANGUAGE_SELECTION)
        
#         print(f"[PROCESSING ACCUMULATED] Text: '{accumulated_text}' | State: {current_state.value}")
        
#         # DTMF Detection
#         digit = None
        
#         if len(accumulated_text) == 1 and accumulated_text.isdigit():
#             digit = accumulated_text
#             print(f"[DTMF Pattern 1] Single digit character: {digit}")
        
#         elif len(accumulated_text) <= 5:
#             digit_map = {
#                 "0": "0", "1": "1", "2": "2", "3": "3", "4": "4", 
#                 "5": "5", "6": "6", "7": "7", "8": "8", "9": "9",
#                 "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
#                 "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
#                 "एक": "1", "दो": "2", "तीन": "3", "चार": "4", "नौ": "9",
#                 "ek": "1", "do": "2", "teen": "3", "char": "4", "nau": "9", "nou": "9"
#             }
            
#             text_lower = accumulated_text.lower().strip()
#             if text_lower in digit_map:
#                 digit = digit_map[text_lower]
#                 print(f"[DTMF Pattern 2] Spoken digit '{accumulated_text}' → {digit}")
        
#         # Process based on state
#         if digit and current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU]:
#             await process_dtmf_input(call_sid, digit, websocket)
#         elif current_state == IVRState.AI_COMPLAINT_FILING:
#             await process_ai_complaint(call_sid, accumulated_text, websocket)
#         elif current_state == IVRState.AI_GENERAL_ASSISTANCE:
#             await process_ai_general(call_sid, accumulated_text, websocket)
#         else:
#             print(f"Received speech in menu state: {current_state.value}")
#             print(f"Speech content: {accumulated_text}")
#             reset_inactivity_timer(call_sid, websocket)
        
#         speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
        
#     except Exception as e:
#         print(f"Error processing speech: {e}")
#     finally:
#         processing_locks[call_sid] = False

# @app.post("/twiml")
# async def twiml_endpoint():
#     """Endpoint that returns TwiML for Twilio"""
#     welcome_greeting = IVR_PROMPTS["welcome"]["hi"] + " " + IVR_PROMPTS["welcome"]["en"]
    
#     xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
#     <Response>
#     <Connect>
#     <ConversationRelay url="{WS_URL}" welcomeGreeting="{welcome_greeting}" ttsProvider="ElevenLabs" voice="FGY2WhTYpPnrIDTdsKH5" language="hi-IN" dtmfDetection="true" interruptible="true" />
#     </Connect>
#     </Response>"""
    
#     return Response(content=xml_response, media_type="text/xml")

# @app.websocket("/ws")
# async def websocket_endpoint(websocket: WebSocket):
#     """WebSocket endpoint for real-time communication"""
#     await websocket.accept()
#     call_sid = None
    
#     try:
#         while True:
#             data = await websocket.receive_text()
#             message = json.loads(data)
            
#             if message["type"] == "setup":
#                 call_sid = message["callSid"]
                
#                 # Extract caller phone number
#                 caller_number = message.get("from", "")
#                 if caller_number:
#                     caller_phone_numbers[call_sid] = caller_number
#                     print(f"\n{'#'*60}")
#                     print(f"CALLER PHONE NUMBER CAPTURED")
#                     print(f"Call SID: {call_sid}")
#                     print(f"Phone Number: {caller_number}")
#                     print(f"{'#'*60}\n")
                
#                 print(f"\n{'#'*60}")
#                 print(f"NEW CALL STARTED")
#                 print(f"Call SID: {call_sid}")
#                 print(f"From: {caller_number}")
#                 print(f"Timestamp: {datetime.now()}")
#                 print(f"{'#'*60}\n")
                
#                 ivr_states[call_sid] = IVRState.LANGUAGE_SELECTION
#                 speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
#                 processing_locks[call_sid] = False
#                 sessions[call_sid] = {}
#                 last_activity[call_sid] = datetime.now()
#                 welcome_complete[call_sid] = False
                
#                 asyncio.create_task(mark_welcome_complete(call_sid))
                
#                 print("→ Call setup complete. Welcome message will auto-complete in 8 seconds.")
                
#             elif message["type"] == "prompt":
#                 if not call_sid:
#                     continue

#                 user_prompt = message["voicePrompt"].strip()
                
#                 print(f"[PROMPT RECEIVED] '{user_prompt}' | Length: {len(user_prompt)} | State: {ivr_states.get(call_sid, 'unknown').value if call_sid in ivr_states else 'unknown'}")
                
#                 # Aggressive DTMF detection
#                 if len(user_prompt) <= 3:
#                     digit_map = {
#                         "0": "0", "1": "1", "2": "2", "3": "3", "4": "4", 
#                         "5": "5", "6": "6", "7": "7", "8": "8", "9": "9",
#                         "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
#                         "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
#                         "शून्य": "0", "एक": "1", "दो": "2", "तीन": "3", "चार": "4",
#                         "पांच": "5", "छह": "6", "सात": "7", "आठ": "8", "नौ": "9",
#                         "ek": "1", "do": "2", "teen": "3", "char": "4", "paanch": "5",
#                         "chhe": "6", "saat": "7", "aath": "8", "nau": "9", "nou": "9"
#                     }
                    
#                     user_prompt_lower = user_prompt.lower().strip()
#                     if user_prompt_lower in digit_map:
#                         digit = digit_map[user_prompt_lower]
#                         print(f"[VOICE->DTMF CONVERSION] '{user_prompt}' → Digit: {digit}")
                        
#                         current_state = ivr_states.get(call_sid, IVRState.LANGUAGE_SELECTION)
#                         if current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU]:
#                             await process_dtmf_input(call_sid, digit, websocket)
#                             if call_sid in speech_buffers:
#                                 speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
#                             continue
                
#                 reset_inactivity_timer(call_sid, websocket)
                
#                 if call_sid in speech_buffers:
#                     buffer_data = speech_buffers[call_sid]
                    
#                     if buffer_data["task"] and not buffer_data["task"].done():
#                         buffer_data["task"].cancel()
                    
#                     if buffer_data["text"]:
#                         buffer_data["text"] += " " + user_prompt
#                     else:
#                         buffer_data["text"] = user_prompt
                    
#                     buffer_data["last_update"] = datetime.now()
                    
#                     buffer_data["task"] = asyncio.create_task(
#                         process_accumulated_speech(call_sid, websocket)
#                     )
            
#             elif message["type"] == "dtmf":
#                 digit = message.get("digit", "")
#                 print(f"[DTMF RECEIVED] Digit: {digit}")
                
#                 if digit and call_sid:
#                     await process_dtmf_input(call_sid, digit, websocket)
            
#             else:
#                 print(f"[UNKNOWN MESSAGE TYPE] {message.get('type', 'no type')}")
                
#                 if call_sid and call_sid not in welcome_complete:
#                     welcome_complete[call_sid] = True
#                     print("→ Welcome message assumed complete after interrupt")
                
#                 reset_inactivity_timer(call_sid, websocket)
                
#                 if call_sid in speech_buffers:
#                     buffer_data = speech_buffers[call_sid]
#                     if buffer_data["task"] and not buffer_data["task"].done():
#                         buffer_data["task"].cancel()
#                     speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
                
#     except WebSocketDisconnect:
#         print(f"\n{'#'*60}")
#         print(f"CALL ENDED")
#         print(f"Call SID: {call_sid}")
#         print(f"Timestamp: {datetime.now()}")
        
#         # Send SMS after call ends if complaint was filed
#         if call_sid and call_sid in complaint_data and complaint_data[call_sid]:
#             complaint_info = complaint_data[call_sid]
#             print("\nFINAL COMPLAINT SUMMARY:")
#             print(json.dumps(complaint_info, indent=2, ensure_ascii=False))
            
#             # Send SMS after call disconnects
#             phone_number = caller_phone_numbers.get(call_sid)
#             if phone_number:
#                 print("\n→ Sending SMS confirmation after call end...")
#                 await send_complaint_sms(
#                     phone_number,
#                     complaint_info["complaint_id"],
#                     complaint_info["language"]
#                 )
#             else:
#                 print("\n⚠ WARNING: No phone number found, cannot send SMS")
        
#         print(f"{'#'*60}\n")
        
#         if call_sid:
#             if call_sid in inactivity_timers:
#                 timer = inactivity_timers[call_sid]
#                 if timer and not timer.done():
#                     timer.cancel()
#                 inactivity_timers.pop(call_sid)
            
#             sessions.pop(call_sid, None)
#             if call_sid in speech_buffers:
#                 buffer_data = speech_buffers[call_sid]
#                 if buffer_data["task"] and not buffer_data["task"].done():
#                     buffer_data["task"].cancel()
#                 speech_buffers.pop(call_sid)
#             processing_locks.pop(call_sid, None)
#             ivr_states.pop(call_sid, None)
#             complaint_data.pop(call_sid, None)
#             last_activity.pop(call_sid, None)
#             welcome_complete.pop(call_sid, None)
#             caller_phone_numbers.pop(call_sid, None)

# if __name__ == "__main__":
#     print(f"\n{'*'*60}")
#     print(f"NITINIDHI SMART IVR SYSTEM")
#     print(f"{'*'*60}")
#     print(f"Server starting on port {PORT}")
#     print(f"WebSocket URL: {WS_URL}")
#     print(f"Speech timeout: {SPEECH_TIMEOUT}s")
#     print(f"Inactivity timeout: {INACTIVITY_TIMEOUT}s")
#     print(f"{'*'*60}\n")
#     uvicorn.run(app, host="0.0.0.0", port=PORT)



















# import os
# import json
# import uvicorn
# import asyncio
# import google.generativeai as genai
# from fastapi import FastAPI, WebSocket, WebSocketDisconnect
# from fastapi.responses import Response
# from dotenv import load_dotenv
# from datetime import datetime
# from enum import Enum
# import random
# import sys
# from twilio.rest import Client
# import re
# sys.stdout.reconfigure(encoding='utf-8')

# # Load environment variables
# load_dotenv()

# # --- Configuration ---
# PORT = int(os.getenv("PORT", "8080"))
# DOMAIN = os.getenv("NGROK_URL") 
# if not DOMAIN:
#     raise ValueError("NGROK_URL environment variable not set.")
# WS_URL = f"wss://{DOMAIN}/ws"

# # Speech detection settings
# SPEECH_TIMEOUT = 0.8
# MIN_PROMPT_LENGTH = 1
# INACTIVITY_TIMEOUT = 10.0

# # IVR States
# class IVRState(Enum):
#     LANGUAGE_SELECTION = "language_selection"
#     MAIN_MENU = "main_menu"
#     COMPLAINT_MENU = "complaint_menu"
#     AI_COMPLAINT_FILING = "ai_complaint_filing"
#     AI_GENERAL_ASSISTANCE = "ai_general_assistance"
#     COMPLAINT_FILED = "complaint_filed"

# # Valid complaint domains
# COMPLAINT_DOMAINS = [
#     "Ration aur Food Supply",
#     "Pension, Scholarship ya DBT",
#     "Health ya Hospital",
#     "Bijli, Paani ya Sadak",
#     "Sarkari karmchari ke vyavhaar"
# ]

# # IVR Prompts
# IVR_PROMPTS = {
#     "welcome": {
#         "hi": "Namaskar! NitiNidhi seva kendra mein aapka swagat hai. Yeh call muft hai. Hindi mein jaari rakhne ke liye 1 dabaye. English ke liye 2 dabaye.",
#         "en": "Hello! Welcome to NitiNidhi Service Center. This call is free. Press 1 for Hindi. Press 2 for English."
#     },
#     "main_menu": {
#         "hi": "Dhanyavaad. Sarkari Yojnaon ki jankari ke liye 1 dabaye. Shikayat darj karne ya status jaanne ke liye 2 dabaye. Sarkari Services ke liye 3 dabaye. Apne Documents se judi jankari ke liye 4 dabaye. Dobara menu sunne ke liye 9 dabaye.",
#         "en": "Thank you. Press 1 for Government Schemes information. Press 2 to file a complaint or check status. Press 3 for Government Services. Press 4 for Document related information. Press 9 to hear the menu again."
#     },
#     "complaint_menu": {
#         "hi": "Aap shikayat seva mein hain. Nayi shikayat darj karne ke liye 1 dabaye. Apni shikayat ka status jaanne ke liye 2 dabaye. Pichhle menu ke liye 9 dabaye.",
#         "en": "You are in the complaint service. Press 1 to file a new complaint. Press 2 to check your complaint status. Press 9 for previous menu."
#     },
#     "ai_activation": {
#         "hi": "Kripya apni shikayat ka vishay bataiye. Main aapki madad karunga.",
#         "en": "Please describe your complaint. I will help you."
#     },
#     "ai_general": {
#         "hi": "Main aapki madad ke liye yahan hoon. Aap mujhse kuch bhi pooch sakte hain.",
#         "en": "I am here to help you. You can ask me anything."
#     }
# }

# # FIXED: Updated system prompt with clearer instructions
# COMPLAINT_SYSTEM_PROMPT = """You are a helpful government complaint assistant for NitiNidhi Service Center that communicates in Hindi.

# **Your Task**: Help users file complaints by collecting required information in a natural, conversational manner.

# **Required Information to Collect (IN THIS ORDER)**:
# 1. **Description** (विवरण): What is the complaint about?
# 2. **Location** (स्थान): Where did this issue occur? (Need complete address or area name)
# 3. **Duration** (अवधि): How many days has this problem been occurring? (यह समस्या कितने दिनों से है?)

# **Valid Complaint Domains** (शिकायत के क्षेत्र):
# - Ration aur Food Supply (राशन और खाद्य आपूर्ति)
# - Pension, Scholarship ya DBT (पेंशन, छात्रवृत्ति या DBT)
# - Health ya Hospital (स्वास्थ्य या अस्पताल)
# - Bijli, Paani ya Sadak (बिजली, पानी या सड़क)
# - Sarkari karmchari ke vyavhaar (सरकारी कर्मचारी का व्यवहार)

# **Conversation Flow Rules**:
# 1. Always respond in Hindi (Devanagari script)
# 2. Be polite, patient, and empathetic
# 3. Ask ONE question at a time
# 4. After getting description, ask: "Kripya apna area ya pata bataiye jahan yeh samasya hai?"
# 5. After getting location, ask: "Yeh samasya kitne dino se hai?"
# 6. After getting duration, confirm ALL details in one sentence, then respond ONLY with: "COMPLAINT_READY|[category]|[description]|[location]|[duration]"
# 7. Do NOT add any text before or after the COMPLAINT_READY line
# 8. If user mentions an invalid topic, politely guide them to valid domains
# 9. Extract and remember all information as conversation progresses
# 10. Do not use special characters, bullet points, or emojis
# 11. Spell out numbers in Hindi words
# 12. Keep responses concise and clear

# **CRITICAL**: When all information is collected, your ENTIRE response must be ONLY:
# COMPLAINT_READY|[category]|[description]|[location]|[duration]

# Do NOT add confirmation text or anything else. The system will handle the confirmation message.

# **Example Conversation**:
# User: "Mere area mein paani nahi aa raha hai"
# You: "Main samajh gaya. Aap paani ki samasya ke baare mein baat kar rahe hain. Kripya apna area ya pata bataiye jahan yeh samasya hai?"
# User: "Kothrud, Pune"
# You: "Dhanyavaad. Yeh samasya kitne dino se hai?"
# User: "Teen din se"
# You: "COMPLAINT_READY|Bijli, Paani ya Sadak|Area mein paani nahi aa raha hai|Kothrud, Pune|Teen din"

# Start by asking the user to describe their complaint."""

# # General AI assistant prompt
# GENERAL_AI_PROMPT = """You are a helpful AI assistant for NitiNidhi Service Center that communicates in English.

# **Your Role**: Help users with general queries, guide them to appropriate services, and provide information.

# **Rules**:
# 1. Always respond in English
# 2. Be polite, helpful, and conversational
# 3. Provide information about government schemes, services, and documents
# 4. If user wants to file a complaint, guide them to use the menu options
# 5. Do not use special characters, bullet points, or emojis
# 6. Keep responses concise and clear
# 7. This is a phone conversation, so responses will be spoken aloud

# Engage with the user naturally and help them with their queries."""

# # --- Gemini API Initialization ---
# GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
# if not GOOGLE_API_KEY:
#     raise ValueError("GOOGLE_API_KEY environment variable not set.")

# genai.configure(api_key=GOOGLE_API_KEY)

# # --- Twilio Client Initialization ---
# TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
# TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
# TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER")

# if not TWILIO_ACCOUNT_SID or not TWILIO_AUTH_TOKEN or not TWILIO_PHONE_NUMBER:
#     raise ValueError("Twilio credentials not set in environment variables.")

# twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)

# # Store active sessions
# sessions = {}
# speech_buffers = {}
# processing_locks = {}
# ivr_states = {}
# complaint_data = {}
# inactivity_timers = {}
# last_activity = {}
# welcome_complete = {}
# caller_phone_numbers = {}

# # Create FastAPI app
# app = FastAPI()

# def generate_complaint_id():
#     """Generate a unique complaint ID"""
#     timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
#     random_num = random.randint(1000, 9999)
#     return f"CN{timestamp}{random_num}"

# async def send_complaint_sms(phone_number, complaint_id, language="hi"):
#     """Send SMS confirmation for complaint filing"""
#     try:
#         # Clean phone number
#         phone_number = phone_number.strip()
#         phone_number = re.sub(r'[^\d+]', '', phone_number)
        
#         if not phone_number.startswith('+'):
#             phone_number = '+' + phone_number
        
#         print(f"\n{'='*60}")
#         print(f"PREPARING SMS")
#         print(f"{'='*60}")
#         print(f"To: {phone_number}")
#         print(f"Complaint ID: {complaint_id}")
#         print(f"Language: {language}")
#         print(f"{'='*60}\n")
        
#         # Create SMS message based on language
#         if language == "hi":
#             message_body = f"Namaskar! Aapki shikayat safalta purvak darj ki gayi hai. Aapki complaint ID hai: {complaint_id}. Dhanyavaad - NitiNidhi Service Center"
#         else:
#             message_body = f"Hello! Your complaint has been successfully registered. Your complaint ID is: {complaint_id}. Thank you - NitiNidhi Service Center"
        
#         # Send SMS using Twilio
#         message = twilio_client.messages.create(
#             body=message_body,
#             from_=TWILIO_PHONE_NUMBER,
#             to=phone_number
#         )
        
#         print(f"\n{'*'*60}")
#         print(f"SMS SENT SUCCESSFULLY")
#         print(f"{'*'*60}")
#         print(f"To: {phone_number}")
#         print(f"Complaint ID: {complaint_id}")
#         print(f"Message SID: {message.sid}")
#         print(f"Status: {message.status}")
#         print(f"{'*'*60}\n")
        
#         return True
        
#     except Exception as e:
#         print(f"\n{'!'*60}")
#         print(f"ERROR SENDING SMS")
#         print(f"{'!'*60}")
#         print(f"Error: {e}")
#         print(f"Phone: {phone_number}")
#         print(f"Complaint ID: {complaint_id}")
#         print(f"{'!'*60}\n")
#         return False

# async def mark_welcome_complete(call_sid):
#     """Mark welcome message as complete after it should have finished playing"""
#     await asyncio.sleep(8)
#     if call_sid in welcome_complete:
#         welcome_complete[call_sid] = True
#         print(f"[WELCOME COMPLETE] Call {call_sid} - User can now interact with menus")

# async def activate_general_ai(call_sid, websocket):
#     """Activate general AI assistant when user is inactive"""
#     await asyncio.sleep(INACTIVITY_TIMEOUT)
    
#     current_state = ivr_states.get(call_sid)
    
#     # Only activate AI if still in menu state and welcome is complete
#     if current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU] and welcome_complete.get(call_sid, False):
#         print(f"\n{'!'*60}")
#         print(f"INACTIVITY DETECTED - ACTIVATING GENERAL AI")
#         print(f"Call SID: {call_sid}")
#         print(f"Previous State: {current_state.value}")
#         print(f"{'!'*60}\n")
        
#         ivr_states[call_sid] = IVRState.AI_GENERAL_ASSISTANCE
        
#         # Initialize general AI chat session
#         model = genai.GenerativeModel(
#             model_name='gemini-2.5-flash',
#             system_instruction=GENERAL_AI_PROMPT
#         )
#         sessions[call_sid]["chat"] = model.start_chat(history=[])
        
#         user_language = sessions[call_sid].get("language", "hi")
#         response_text = IVR_PROMPTS["ai_general"][user_language]
        
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )
#         print(f"→ AI activated and sent greeting\n")

# def reset_inactivity_timer(call_sid, websocket):
#     """Reset the inactivity timer"""
#     if call_sid not in welcome_complete:
#         welcome_complete[call_sid] = True
    
#     if call_sid in inactivity_timers:
#         timer = inactivity_timers[call_sid]
#         if timer and not timer.done():
#             timer.cancel()
    
#     last_activity[call_sid] = datetime.now()
#     inactivity_timers[call_sid] = asyncio.create_task(
#         activate_general_ai(call_sid, websocket)
#     )

# async def process_dtmf_input(call_sid, digit, websocket):
#     """Process DTMF input based on current IVR state"""
#     current_state = ivr_states.get(call_sid, IVRState.LANGUAGE_SELECTION)
    
#     if call_sid not in sessions:
#         sessions[call_sid] = {"language": "hi"}
    
#     user_language = sessions[call_sid].get("language", "hi")
    
#     print(f"\n{'='*60}")
#     print(f"DTMF Input Processing")
#     print(f"Call SID: {call_sid}")
#     print(f"Current State: {current_state.value}")
#     print(f"Digit Pressed: {digit}")
#     print(f"Language: {user_language}")
#     print(f"{'='*60}\n")
    
#     reset_inactivity_timer(call_sid, websocket)
    
#     response_text = None
    
#     if current_state == IVRState.LANGUAGE_SELECTION:
#         if digit == "1":
#             sessions[call_sid]["language"] = "hi"
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"]["hi"]
#             print("→ Language selected: Hindi")
#             print("→ Moving to MAIN_MENU")
#         elif digit == "2":
#             sessions[call_sid]["language"] = "en"
#             ivr_states[call_sid] = IVRState.AI_GENERAL_ASSISTANCE
            
#             model = genai.GenerativeModel(
#                 model_name='gemini-2.5-flash',
#                 system_instruction=GENERAL_AI_PROMPT
#             )
#             sessions[call_sid]["chat"] = model.start_chat(history=[])
            
#             response_text = IVR_PROMPTS["ai_general"]["en"]
#             print("→ Language selected: English")
#             print("→ AI GENERAL ASSISTANCE ACTIVATED")
#         else:
#             response_text = IVR_PROMPTS["welcome"]["hi"] + " " + IVR_PROMPTS["welcome"]["en"]
#             print("→ Invalid input, repeating welcome message")
    
#     elif current_state == IVRState.MAIN_MENU:
#         if digit == "1":
#             response_text = "Yojnaon ki jankari jald hi uplabdh hogi. Mukhya menu ke liye 9 dabaye." if user_language == "hi" else "Scheme information will be available soon. Press 9 for main menu."
#             print("→ Option 1: Government Schemes (Not implemented)")
#         elif digit == "2":
#             ivr_states[call_sid] = IVRState.COMPLAINT_MENU
#             response_text = IVR_PROMPTS["complaint_menu"][user_language]
#             print("→ Moving to COMPLAINT_MENU")
#         elif digit == "3":
#             response_text = "Sarkari services jald hi uplabdh hongi. Mukhya menu ke liye 9 dabaye." if user_language == "hi" else "Government services will be available soon. Press 9 for main menu."
#             print("→ Option 3: Government Services (Not implemented)")
#         elif digit == "4":
#             response_text = "Document jankari jald hi uplabdh hogi. Mukhya menu ke liye 9 dabaye." if user_language == "hi" else "Document information will be available soon. Press 9 for main menu."
#             print("→ Option 4: Documents (Not implemented)")
#         elif digit == "9":
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#             print("→ Repeating main menu")
#         else:
#             response_text = "Galat chunav. " + IVR_PROMPTS["main_menu"][user_language] if user_language == "hi" else "Invalid choice. " + IVR_PROMPTS["main_menu"]["en"]
#             print("→ Invalid input")
    
#     elif current_state == IVRState.COMPLAINT_MENU:
#         if digit == "1":
#             ivr_states[call_sid] = IVRState.AI_COMPLAINT_FILING
#             model = genai.GenerativeModel(
#                 model_name='gemini-2.5-flash',
#                 system_instruction=COMPLAINT_SYSTEM_PROMPT
#             )
#             sessions[call_sid]["chat"] = model.start_chat(history=[])
#             complaint_data[call_sid] = {}
#             response_text = IVR_PROMPTS["ai_activation"][user_language]
#             print("\n" + "+"*60)
#             print("AI COMPLAINT SYSTEM ACTIVATED")
#             print("+"*60)
#             print("→ Gemini model initialized for complaint filing")
#             print("→ User can now speak naturally to file complaint")
#         elif digit == "2":
#             response_text = "Shikayat status seva jald hi uplabdh hogi. Pichhle menu ke liye 9 dabaye." if user_language == "hi" else "Complaint status service will be available soon. Press 9 for previous menu."
#             print("→ Option 2: Complaint Status (Not implemented)")
#         elif digit == "9":
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#             print("→ Returning to MAIN_MENU")
#         else:
#             response_text = "Galat chunav. " + IVR_PROMPTS["complaint_menu"][user_language] if user_language == "hi" else "Invalid choice. " + IVR_PROMPTS["complaint_menu"]["en"]
#             print("→ Invalid input")
    
#     elif current_state == IVRState.AI_GENERAL_ASSISTANCE:
#         if digit == "1":
#             sessions[call_sid]["language"] = "hi"
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"]["hi"]
#             print("→ User pressed 1 in AI mode, setting Hindi and going to MAIN_MENU")
#         elif digit == "2":
#             sessions[call_sid]["language"] = "en"
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"]["en"]
#             print("→ User pressed 2 in AI mode, setting English and going to MAIN_MENU")
#         elif digit == "9":
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#             print("→ User pressed 9, returning to MAIN_MENU")
#         else:
#             print(f"→ User pressed {digit} during AI assistance, ignoring")
#             return
    
#     if response_text:
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )
#         print(f"\n→ Response sent: {response_text[:100]}...\n")

# async def process_ai_complaint(call_sid, user_input, websocket):
#     """Process user input during AI complaint filing"""
#     chat_session = sessions[call_sid].get("chat")
#     user_language = sessions[call_sid].get("language", "hi")
    
#     print(f"\n{'~'*60}")
#     print(f"AI COMPLAINT PROCESSING")
#     print(f"Call SID: {call_sid}")
#     print(f"User Input: {user_input}")
#     print(f"{'~'*60}\n")
    
#     if not chat_session:
#         print("ERROR: No chat session found!")
#         return
    
#     try:
#         response = await chat_session.send_message_async(user_input)
#         response_text = response.text.strip()
        
#         print(f"AI Response (raw): {response_text}\n")
        
#         # FIXED: Better parsing of COMPLAINT_READY response
#         if "COMPLAINT_READY|" in response_text:
#             # Extract only the COMPLAINT_READY line
#             complaint_line = None
#             for line in response_text.split('\n'):
#                 if line.strip().startswith("COMPLAINT_READY|"):
#                     complaint_line = line.strip()
#                     break
            
#             if not complaint_line:
#                 # Try to find it anywhere in the text
#                 match = re.search(r'COMPLAINT_READY\|([^|]+)\|([^|]+)\|([^|]+)\|([^|\n]+)', response_text)
#                 if match:
#                     category = match.group(1).strip()
#                     description = match.group(2).strip()
#                     location = match.group(3).strip()
#                     duration = match.group(4).strip()
#                 else:
#                     print("ERROR: Could not parse COMPLAINT_READY format")
#                     await websocket.send_text(
#                         json.dumps({
#                             "type": "text",
#                             "token": response_text,
#                             "last": True
#                         })
#                     )
#                     return
#             else:
#                 parts = complaint_line.split("|")
#                 if len(parts) >= 5:
#                     category = parts[1].strip()
#                     description = parts[2].strip()
#                     location = parts[3].strip()
#                     duration = parts[4].strip()
#                 else:
#                     print(f"ERROR: Expected 5 parts, got {len(parts)}")
#                     await websocket.send_text(
#                         json.dumps({
#                             "type": "text",
#                             "token": response_text,
#                             "last": True
#                         })
#                     )
#                     return
            
#             complaint_id = generate_complaint_id()
            
#             # Store complaint data
#             complaint_info = {
#                 "complaint_id": complaint_id,
#                 "category": category,
#                 "description": description,
#                 "location": location,
#                 "duration": duration,
#                 "timestamp": datetime.now().isoformat(),
#                 "language": user_language
#             }
#             complaint_data[call_sid] = complaint_info
            
#             print("\n" + "="*60)
#             print("COMPLAINT READY - FILED SUCCESSFULLY")
#             print("="*60)
#             print(f"Complaint ID: {complaint_id}")
#             print(f"Category: {category}")
#             print(f"Description: {description}")
#             print(f"Location: {location}")
#             print(f"Duration: {duration}")
#             print(f"Timestamp: {complaint_info['timestamp']}")
#             print(f"Language: {user_language}")
#             print("="*60 + "\n")
            
#             # Send confirmation to user
#             confirmation_text = f"Aapki shikayat safalta purvak darj ki gayi hai. Aapki complaint ID hai {complaint_id}. Call ke baad aapko SMS bhi milega. Dhanyavaad!" if user_language == "hi" else f"Your complaint has been successfully registered. Your complaint ID is {complaint_id}. You will receive an SMS after the call. Thank you!"
            
#             await websocket.send_text(
#                 json.dumps({
#                     "type": "text",
#                     "token": confirmation_text,
#                     "last": True
#                 })
#             )
            
#             ivr_states[call_sid] = IVRState.COMPLAINT_FILED
#             print(f"→ State changed to COMPLAINT_FILED")
#             print(f"→ Confirmation sent to user")
#             print(f"→ SMS will be sent after call ends\n")
#         else:
#             # Send AI response to user
#             await websocket.send_text(
#                 json.dumps({
#                     "type": "text",
#                     "token": response_text,
#                     "last": True
#                 })
#             )
#             print(f"→ AI response sent to user\n")
            
#     except Exception as e:
#         print(f"ERROR in AI processing: {e}\n")
        
#         error_msg = "Kshama karein, kuch samassya ho gayi hai. Kripya thodi der baad punah prayas karein." if user_language == "hi" else "Sorry, there was an issue. Please try again later."
        
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": error_msg,
#                 "last": True
#             })
#         )

# async def process_ai_general(call_sid, user_input, websocket):
#     """Process user input during general AI assistance"""
#     chat_session = sessions[call_sid].get("chat")
    
#     print(f"\n{'~'*60}")
#     print(f"AI GENERAL ASSISTANCE")
#     print(f"Call SID: {call_sid}")
#     print(f"User Input: {user_input}")
#     print(f"{'~'*60}\n")
    
#     if not chat_session:
#         print("ERROR: No chat session found!")
#         return
    
#     try:
#         response = await chat_session.send_message_async(user_input)
#         response_text = response.text.strip()
        
#         print(f"AI Response: {response_text}\n")
        
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )
#         print(f"→ AI response sent to user\n")
            
#     except Exception as e:
#         print(f"ERROR in AI processing: {e}\n")

# async def process_accumulated_speech(call_sid, websocket):
#     """Process accumulated speech after timeout"""
#     await asyncio.sleep(SPEECH_TIMEOUT)
    
#     if call_sid not in speech_buffers:
#         return
    
#     buffer_data = speech_buffers[call_sid]
#     accumulated_text = buffer_data["text"].strip()
    
#     if len(accumulated_text) < MIN_PROMPT_LENGTH:
#         speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
#         return
    
#     time_since_update = (datetime.now() - buffer_data["last_update"]).total_seconds()
#     if time_since_update < SPEECH_TIMEOUT:
#         return
    
#     if call_sid in processing_locks and processing_locks[call_sid]:
#         return
    
#     processing_locks[call_sid] = True
    
#     try:
#         current_state = ivr_states.get(call_sid, IVRState.LANGUAGE_SELECTION)
        
#         print(f"[PROCESSING ACCUMULATED] Text: '{accumulated_text}' | State: {current_state.value}")
        
#         # DTMF Detection
#         digit = None
        
#         if len(accumulated_text) == 1 and accumulated_text.isdigit():
#             digit = accumulated_text
#             print(f"[DTMF Pattern 1] Single digit character: {digit}")
        
#         elif len(accumulated_text) <= 5:
#             digit_map = {
#                 "0": "0", "1": "1", "2": "2", "3": "3", "4": "4", 
#                 "5": "5", "6": "6", "7": "7", "8": "8", "9": "9",
#                 "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
#                 "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
#                 "एक": "1", "दो": "2", "तीन": "3", "चार": "4", "नौ": "9",
#                 "ek": "1", "do": "2", "teen": "3", "char": "4", "nau": "9", "nou": "9"
#             }
            
#             text_lower = accumulated_text.lower().strip()
#             if text_lower in digit_map:
#                 digit = digit_map[text_lower]
#                 print(f"[DTMF Pattern 2] Spoken digit '{accumulated_text}' → {digit}")
        
#         # Process based on state
#         if digit and current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU]:
#             await process_dtmf_input(call_sid, digit, websocket)
#         elif current_state == IVRState.AI_COMPLAINT_FILING:
#             await process_ai_complaint(call_sid, accumulated_text, websocket)
#         elif current_state == IVRState.AI_GENERAL_ASSISTANCE:
#             await process_ai_general(call_sid, accumulated_text, websocket)
#         else:
#             print(f"Received speech in menu state: {current_state.value}")
#             print(f"Speech content: {accumulated_text}")
#             reset_inactivity_timer(call_sid, websocket)
        
#         speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
        
#     except Exception as e:
#         print(f"Error processing speech: {e}")
#     finally:
#         processing_locks[call_sid] = False

# @app.post("/twiml")
# async def twiml_endpoint():
#     """Endpoint that returns TwiML for Twilio"""
#     welcome_greeting = IVR_PROMPTS["welcome"]["hi"] + " " + IVR_PROMPTS["welcome"]["en"]
    
#     xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
#     <Response>
#     <Connect>
#     <ConversationRelay url="{WS_URL}" welcomeGreeting="{welcome_greeting}" ttsProvider="ElevenLabs" voice="FGY2WhTYpPnrIDTdsKH5" language="hi-IN" dtmfDetection="true" interruptible="true" />
#     </Connect>
#     </Response>"""
    
#     return Response(content=xml_response, media_type="text/xml")

# @app.websocket("/ws")
# async def websocket_endpoint(websocket: WebSocket):
#     """WebSocket endpoint for real-time communication"""
#     await websocket.accept()
#     call_sid = None
    
#     try:
#         while True:
#             data = await websocket.receive_text()
#             message = json.loads(data)
            
#             if message["type"] == "setup":
#                 call_sid = message["callSid"]
                
#                 # Extract caller phone number
#                 caller_number = message.get("from", "")
#                 if caller_number:
#                     caller_phone_numbers[call_sid] = caller_number
#                     print(f"\n{'#'*60}")
#                     print(f"CALLER PHONE NUMBER CAPTURED")
#                     print(f"Call SID: {call_sid}")
#                     print(f"Phone Number: {caller_number}")
#                     print(f"{'#'*60}\n")
                
#                 print(f"\n{'#'*60}")
#                 print(f"NEW CALL STARTED")
#                 print(f"Call SID: {call_sid}")
#                 print(f"From: {caller_number}")
#                 print(f"Timestamp: {datetime.now()}")
#                 print(f"{'#'*60}\n")
                
#                 ivr_states[call_sid] = IVRState.LANGUAGE_SELECTION
#                 speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
#                 processing_locks[call_sid] = False
#                 sessions[call_sid] = {}
#                 last_activity[call_sid] = datetime.now()
#                 welcome_complete[call_sid] = False
                
#                 asyncio.create_task(mark_welcome_complete(call_sid))
                
#                 print("→ Call setup complete. Welcome message will auto-complete in 8 seconds.")
                
#             elif message["type"] == "prompt":
#                 if not call_sid:
#                     continue

#                 user_prompt = message["voicePrompt"].strip()
                
#                 print(f"[PROMPT RECEIVED] '{user_prompt}' | Length: {len(user_prompt)} | State: {ivr_states.get(call_sid, 'unknown').value if call_sid in ivr_states else 'unknown'}")
                
#                 # Aggressive DTMF detection
#                 if len(user_prompt) <= 3:
#                     digit_map = {
#                         "0": "0", "1": "1", "2": "2", "3": "3", "4": "4", 
#                         "5": "5", "6": "6", "7": "7", "8": "8", "9": "9",
#                         "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
#                         "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
#                         "शून्य": "0", "एक": "1", "दो": "2", "तीन": "3", "चार": "4",
#                         "पांच": "5", "छह": "6", "सात": "7", "आठ": "8", "नौ": "9",
#                         "ek": "1", "do": "2", "teen": "3", "char": "4", "paanch": "5",
#                         "chhe": "6", "saat": "7", "aath": "8", "nau": "9", "nou": "9"
#                     }
                    
#                     user_prompt_lower = user_prompt.lower().strip()
#                     if user_prompt_lower in digit_map:
#                         digit = digit_map[user_prompt_lower]
#                         print(f"[VOICE->DTMF CONVERSION] '{user_prompt}' → Digit: {digit}")
                        
#                         current_state = ivr_states.get(call_sid, IVRState.LANGUAGE_SELECTION)
#                         if current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU]:
#                             await process_dtmf_input(call_sid, digit, websocket)
#                             if call_sid in speech_buffers:
#                                 speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
#                             continue
                
#                 reset_inactivity_timer(call_sid, websocket)
                
#                 if call_sid in speech_buffers:
#                     buffer_data = speech_buffers[call_sid]
                    
#                     if buffer_data["task"] and not buffer_data["task"].done():
#                         buffer_data["task"].cancel()
                    
#                     if buffer_data["text"]:
#                         buffer_data["text"] += " " + user_prompt
#                     else:
#                         buffer_data["text"] = user_prompt
                    
#                     buffer_data["last_update"] = datetime.now()
                    
#                     buffer_data["task"] = asyncio.create_task(
#                         process_accumulated_speech(call_sid, websocket)
#                     )
            
#             elif message["type"] == "dtmf":
#                 digit = message.get("digit", "")
#                 print(f"[DTMF RECEIVED] Digit: {digit}")
                
#                 if digit and call_sid:
#                     await process_dtmf_input(call_sid, digit, websocket)
            
#             else:
#                 print(f"[UNKNOWN MESSAGE TYPE] {message.get('type', 'no type')}")
                
#                 if call_sid and call_sid not in welcome_complete:
#                     welcome_complete[call_sid] = True
#                     print("→ Welcome message assumed complete after interrupt")
                
#                 reset_inactivity_timer(call_sid, websocket)
                
#                 if call_sid in speech_buffers:
#                     buffer_data = speech_buffers[call_sid]
#                     if buffer_data["task"] and not buffer_data["task"].done():
#                         buffer_data["task"].cancel()
#                     speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
                
#     except WebSocketDisconnect:
#         print(f"\n{'#'*60}")
#         print(f"CALL ENDED")
#         print(f"Call SID: {call_sid}")
#         print(f"Timestamp: {datetime.now()}")
        
#         # Send SMS after call ends if complaint was filed
#         if call_sid and call_sid in complaint_data and complaint_data[call_sid]:
#             complaint_info = complaint_data[call_sid]
#             print("\nFINAL COMPLAINT SUMMARY:")
#             print(json.dumps(complaint_info, indent=2, ensure_ascii=False))
            
#             # Send SMS after call disconnects
#             phone_number = caller_phone_numbers.get(call_sid)
#             if phone_number:
#                 print("\n→ Sending SMS confirmation after call end...")
#                 await send_complaint_sms(
#                     phone_number,
#                     complaint_info["complaint_id"],
#                     complaint_info["language"]
#                 )
#             else:
#                 print("\n⚠ WARNING: No phone number found, cannot send SMS")
        
#         print(f"{'#'*60}\n")
        
#         if call_sid:
#             if call_sid in inactivity_timers:
#                 timer = inactivity_timers[call_sid]
#                 if timer and not timer.done():
#                     timer.cancel()
#                 inactivity_timers.pop(call_sid)
            
#             sessions.pop(call_sid, None)
#             if call_sid in speech_buffers:
#                 buffer_data = speech_buffers[call_sid]
#                 if buffer_data["task"] and not buffer_data["task"].done():
#                     buffer_data["task"].cancel()
#                 speech_buffers.pop(call_sid)
#             processing_locks.pop(call_sid, None)
#             ivr_states.pop(call_sid, None)
#             complaint_data.pop(call_sid, None)
#             last_activity.pop(call_sid, None)
#             welcome_complete.pop(call_sid, None)
#             caller_phone_numbers.pop(call_sid, None)

# if __name__ == "__main__":
#     print(f"\n{'*'*60}")
#     print(f"NITINIDHI SMART IVR SYSTEM")
#     print(f"{'*'*60}")
#     print(f"Server starting on port {PORT}")
#     print(f"WebSocket URL: {WS_URL}")
#     print(f"Speech timeout: {SPEECH_TIMEOUT}s")
#     print(f"Inactivity timeout: {INACTIVITY_TIMEOUT}s")
#     print(f"{'*'*60}\n")
#     uvicorn.run(app, host="0.0.0.0", port=PORT)










import os
import json
import uvicorn
import asyncio
import google.generativeai as genai
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from dotenv import load_dotenv
from datetime import datetime
from enum import Enum
import random
import sys
from twilio.rest import Client
import re
sys.stdout.reconfigure(encoding='utf-8')

# Load environment variables
load_dotenv()
import requests
# Store active sessions
sessions = {}
speech_buffers = {}
processing_locks = {}
ivr_states = {}
complaint_data = {}
inactivity_timers = {}
last_activity = {}
welcome_complete = {}
caller_phone_numbers = {}
scheme_sessions = {}  # ADD THIS LINE
SCHEMES_API_URL = os.getenv("SCHEMES_API_URL")
ACCESS_TOKEN = os.getenv("ACCESS_TOKEN")

def fetch_schemes():
    headers = {
        "Authorization": f"Bearer {ACCESS_TOKEN}",
        "Content-Type": "application/json"
    }
    print(f"\n{'='*60}")
    print(f"FETCHING SCHEMES FROM API")
    print(f"URL: {SCHEMES_API_URL}")
    print(f"{'='*60}\n")
    
    response = requests.get(SCHEMES_API_URL, headers=headers, timeout=10)
    response.raise_for_status()
    
    schemes_data = response.json()
    
    print(f"\n{'*'*60}")
    print(f"SCHEMES API RESPONSE")
    print(f"{'*'*60}")
    print(f"Response Status Code: {response.status_code}")
    print(f"Response Type: {type(schemes_data)}")
    print(f"Response Data: {json.dumps(schemes_data, indent=2, ensure_ascii=False)}")
    print(f"{'*'*60}\n")
    
    return schemes_data

# --- Configuration ---
PORT = int(os.getenv("PORT", "8080"))
DOMAIN = os.getenv("NGROK_URL") 
if not DOMAIN:
    raise ValueError("NGROK_URL environment variable not set.")
WS_URL = f"wss://{DOMAIN}/ws"

# Speech detection settings
SPEECH_TIMEOUT = 0.8
MIN_PROMPT_LENGTH = 1
INACTIVITY_TIMEOUT = 10.0

# IVR States
class IVRState(Enum):
    LANGUAGE_SELECTION = "language_selection"
    MAIN_MENU = "main_menu"
    COMPLAINT_MENU = "complaint_menu"
    AI_COMPLAINT_FILING = "ai_complaint_filing"
    AI_GENERAL_ASSISTANCE = "ai_general_assistance"
    COMPLAINT_FILED = "complaint_filed"
    SCHEME_RECOMMENDATION = "scheme_recommendation"
    SCHEME_LISTENING = "scheme_listening"

# Valid complaint domains
COMPLAINT_DOMAINS = [
    "Ration aur Food Supply",
    "Pension, Scholarship ya DBT",
    "Health ya Hospital",
    "Bijli, Paani ya Sadak",
    "Sarkari karmchari ke vyavhaar"
]

# IVR Prompts
IVR_PROMPTS = {
    "welcome": {
        "hi": "Namaskar! NitiNidhi seva kendra mein aapka swagat hai. Yeha call muft hai. Hindi mein jaari rakhne ke liye 1 dabaye. English ke liye 2 dabaye.",
        "en": "Hello! Welcome to NitiNidhi Service Center. This call is free. Press 1 for Hindi. Press 2 for English."
    },
    "main_menu": {
        "hi": "Dhanyavaad. Sarkari Yojnaon ki jankari ke liye 1 dabaye. Shikayat darj karne ya status jaanne ke liye 2 dabaye. Sarkari Services ke liye 3 dabaye. Apne Documents se judi jankari ke liye 4 dabaye. Dobara menu sunne ke liye 9 dabaye.",
        "en": "Thank you. Press 1 for Government Schemes information. Press 2 to file a complaint or check status. Press 3 for Government Services. Press 4 for Document related information. Press 9 to hear the menu again."
    },
    "complaint_menu": {
        "hi": "Aap shikayat seva mein hain. Nayi shikayat darj karne ke liye 1 dabaye. Apni shikayat ka status jaanne ke liye 2 dabaye. Pichhle menu ke liye 9 dabaye.",
        "en": "You are in the complaint service. Press 1 to file a new complaint. Press 2 to check your complaint status. Press 9 for previous menu."
    },
    "ai_activation": {
        "hi": "Kripya apni shikayat ka vishay bataiye. Main aapki madad karunga.",
        "en": "Please describe your complaint. I will help you."
    },
    "ai_general": {
        "hi": "Main aapki madad ke liye yahan hoon. Aap mujhse kuch bhi pooch sakte hain.",
        "en": "I am here to help you. You can ask me anything."
    }
}

# FIXED: Updated system prompt with clearer instructions
COMPLAINT_SYSTEM_PROMPT = """You are a helpful government complaint assistant for NitiNidhi Service Center that communicates in Hindi.

**Your Task**: Help users file complaints by collecting required information in a natural, conversational manner.

**Required Information to Collect (IN THIS ORDER)**:
1. **Description** (विवरण): What is the complaint about?
2. **Location** (स्थान): Where did this issue occur? (Need complete address or area name)
3. **Duration** (अवधि): How many days has this problem been occurring? (यह समस्या कितने दिनों से है?)

**Valid Complaint Domains** (शिकायत के क्षेत्र):
- Ration aur Food Supply (राशन और खाद्य आपूर्ति)
- Pension, Scholarship ya DBT (पेंशन, छात्रवृत्ति या DBT)
- Health ya Hospital (स्वास्थ्य या अस्पताल)
- Bijli, Paani ya Sadak (बिजली, पानी या सड़क)
- Sarkari karmchari ke vyavhaar (सरकारी कर्मचारी का व्यवहार)

**Conversation Flow Rules**:
1. Always respond in Hindi (Devanagari script)
2. Be polite, patient, and empathetic
3. Ask ONE question at a time
4. After getting description, ask: "Kripya apna area ya pata bataiye jahan yeh samasya hai?"
5. After getting location, ask: "Yeh samasya kitne samay se hai?"
6. After getting duration, confirm ALL details in one sentence, then respond ONLY with: "COMPLAINT_READY|[category]|[description]|[location]|[duration]"
7. Do NOT add any text before or after the COMPLAINT_READY line
8. If user mentions an invalid topic, politely guide them to valid domains
9. Extract and remember all information as conversation progresses
10. Do not use special characters, bullet points, or emojis
11. Spell out numbers in Hindi words
12. Keep responses concise and clear

**CRITICAL**: When all information is collected, your ENTIRE response must be ONLY:
COMPLAINT_READY|[category]|[description]|[location]|[duration]

Do NOT add confirmation text or anything else. The system will handle the confirmation message.

**Example Conversation**:
User: "Mere area mein paani nahi aa raha hai"
You: "Main samajh gaya. Aap paani ki samasya ke baare mein baat kar rahe hain. Kripya apna area ya pata bataiye jahan yeh samasya hai?"
User: "Kothrud, Pune"
You: "Dhanyavaad. Yeh samasya kitne dino se hai?"
User: "Teen din se"
You: "COMPLAINT_READY|Bijli, Paani ya Sadak|Area mein paani nahi aa raha hai|Kothrud, Pune|Teen din"

Start by asking the user to describe their complaint."""

# General AI assistant prompt
GENERAL_AI_PROMPT = """You are a helpful AI assistant for NitiNidhi Service Center that communicates in English.

**Your Role**: Help users with general queries, guide them to appropriate services, and provide information.

**Rules**:
1. Always respond in English
2. Be polite, helpful, and conversational
3. Provide information about government schemes, services, and documents
4. If user wants to file a complaint, guide them to use the menu options
5. Do not use special characters, bullet points, or emojis
6. Keep responses concise and clear
7. This is a phone conversation, so responses will be spoken aloud

Engage with the user naturally and help them with their queries."""

# --- Gemini API Initialization ---
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
if not GOOGLE_API_KEY:
    raise ValueError("GOOGLE_API_KEY environment variable not set.")

genai.configure(api_key=GOOGLE_API_KEY)

# --- Twilio Client Initialization ---
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER")

if not TWILIO_ACCOUNT_SID or not TWILIO_AUTH_TOKEN or not TWILIO_PHONE_NUMBER:
    raise ValueError("Twilio credentials not set in environment variables.")

twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)

# Store active sessions
sessions = {}
speech_buffers = {}
processing_locks = {}
ivr_states = {}
complaint_data = {}
inactivity_timers = {}
last_activity = {}
welcome_complete = {}
caller_phone_numbers = {}

# Create FastAPI app
app = FastAPI()

def generate_complaint_id():
    """Generate a unique complaint ID"""
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    random_num = random.randint(1000, 9999)
    return f"CN{timestamp}{random_num}"

async def send_complaint_sms(phone_number, complaint_id, language="hi"):
    """Send SMS confirmation for complaint filing"""
    try:
        # Clean phone number
        phone_number = phone_number.strip()
        phone_number = re.sub(r'[^\d+]', '', phone_number)
        
        if not phone_number.startswith('+'):
            phone_number = '+' + phone_number
        
        print(f"\n{'='*60}")
        print(f"PREPARING SMS")
        print(f"{'='*60}")
        print(f"To: {phone_number}")
        print(f"Complaint ID: {complaint_id}")
        print(f"Language: {language}")
        print(f"{'='*60}\n")
        
        # Create SMS message based on language
        if language == "hi":
            message_body = f"Namaskar! Aapki shikayat safalta purvak darj ki gayi hai. Aapki complaint ID hai: {complaint_id}. Dhanyavaad - NitiNidhi Service Center"
        else:
            message_body = f"Hello! Your complaint has been successfully registered. Your complaint ID is: {complaint_id}. Thank you - NitiNidhi Service Center"
        
        # Send SMS using Twilio
        message = twilio_client.messages.create(
            body=message_body,
            from_=TWILIO_PHONE_NUMBER,
            to=phone_number
        )
        
        print(f"\n{'*'*60}")
        print(f"SMS SENT SUCCESSFULLY")
        print(f"{'*'*60}")
        print(f"To: {phone_number}")
        print(f"Complaint ID: {complaint_id}")
        print(f"Message SID: {message.sid}")
        print(f"Status: {message.status}")
        print(f"{'*'*60}\n")
        
        return True
        
    except Exception as e:
        print(f"\n{'!'*60}")
        print(f"ERROR SENDING SMS")
        print(f"{'!'*60}")
        print(f"Error: {e}")
        print(f"Phone: {phone_number}")
        print(f"Complaint ID: {complaint_id}")
        print(f"{'!'*60}\n")
        return False

async def mark_welcome_complete(call_sid):
    """Mark welcome message as complete after it should have finished playing"""
    await asyncio.sleep(8)
    if call_sid in welcome_complete:
        welcome_complete[call_sid] = True
        print(f"[WELCOME COMPLETE] Call {call_sid} - User can now interact with menus")

async def activate_general_ai(call_sid, websocket):
    """Activate general AI assistant when user is inactive"""
    await asyncio.sleep(INACTIVITY_TIMEOUT)
    
    current_state = ivr_states.get(call_sid)
    
    # Only activate AI if still in menu state and welcome is complete
    if current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU] and welcome_complete.get(call_sid, False):
        print(f"\n{'!'*60}")
        print(f"INACTIVITY DETECTED - ACTIVATING GENERAL AI")
        print(f"Call SID: {call_sid}")
        print(f"Previous State: {current_state.value}")
        print(f"{'!'*60}\n")
        
        ivr_states[call_sid] = IVRState.AI_GENERAL_ASSISTANCE
        
        # Initialize general AI chat session
        model = genai.GenerativeModel(
            model_name='gemini-2.5-flash',
            system_instruction=GENERAL_AI_PROMPT
        )
        sessions[call_sid]["chat"] = model.start_chat(history=[])
        
        user_language = sessions[call_sid].get("language", "hi")
        response_text = IVR_PROMPTS["ai_general"][user_language]
        
        await websocket.send_text(
            json.dumps({
                "type": "text",
                "token": response_text,
                "last": True
            })
        )
        print(f"→ AI activated and sent greeting\n")

def reset_inactivity_timer(call_sid, websocket):
    """Reset the inactivity timer"""
    if call_sid not in welcome_complete:
        welcome_complete[call_sid] = True
    
    if call_sid in inactivity_timers:
        timer = inactivity_timers[call_sid]
        if timer and not timer.done():
            timer.cancel()
    
    last_activity[call_sid] = datetime.now()
    inactivity_timers[call_sid] = asyncio.create_task(
        activate_general_ai(call_sid, websocket)
    )

async def process_dtmf_input(call_sid, digit, websocket):
    """Process DTMF input based on current IVR state"""
    current_state = ivr_states.get(call_sid, IVRState.LANGUAGE_SELECTION)
    
    if call_sid not in sessions:
        sessions[call_sid] = {"language": "hi"}
    
    user_language = sessions[call_sid].get("language", "hi")
    
    print(f"\n{'='*60}")
    print(f"DTMF Input Processing")
    print(f"Call SID: {call_sid}")
    print(f"Current State: {current_state.value}")
    print(f"Digit Pressed: {digit}")
    print(f"Language: {user_language}")
    print(f"{'='*60}\n")
    
    reset_inactivity_timer(call_sid, websocket)
    
    response_text = None
    
    if current_state == IVRState.LANGUAGE_SELECTION:
        if digit == "1":
            sessions[call_sid]["language"] = "hi"
            ivr_states[call_sid] = IVRState.MAIN_MENU
            response_text = IVR_PROMPTS["main_menu"]["hi"]
            print("→ Language selected: Hindi")
            print("→ Moving to MAIN_MENU")
        elif digit == "2":
            sessions[call_sid]["language"] = "en"
            ivr_states[call_sid] = IVRState.AI_GENERAL_ASSISTANCE
            
            model = genai.GenerativeModel(
                model_name='gemini-2.5-flash',
                system_instruction=GENERAL_AI_PROMPT
            )
            sessions[call_sid]["chat"] = model.start_chat(history=[])
            
            response_text = IVR_PROMPTS["ai_general"]["en"]
            print("→ Language selected: English")
            print("→ AI GENERAL ASSISTANCE ACTIVATED")
        else:
            response_text = IVR_PROMPTS["welcome"]["hi"] + " " + IVR_PROMPTS["welcome"]["en"]
            print("→ Invalid input, repeating welcome message")
    
    elif current_state == IVRState.MAIN_MENU:
        if digit == "1":
            try:
                schemes = fetch_schemes()
                print(f"\n{'~'*60}")
                print(f"SCHEMES PROCESSING DEBUG")
                print(f"Schemes variable type: {type(schemes)}")
                print(f"Schemes variable value: {schemes}")
                print(f"Is schemes empty? {not schemes}")
                print(f"{'~'*60}\n")
                
                if not schemes:
                    response_text = "Abhi yojna ki jankari uplabdh nahi hai." if user_language == "hi" else "Scheme information is not available right now."
                    print("→ No schemes available")
                else:
                    # Parse schemes data
                    if isinstance(schemes, dict):
                        schemes_list = schemes.get('results', schemes.get('data', schemes.get('schemes', [])))
                        if isinstance(schemes_list, list) and len(schemes_list) > 0:
                            pass  # schemes_list is ready
                        else:
                            schemes_list = list(schemes.values()) if schemes else []
                            if not schemes_list:
                                response_text = "Abhi yojna ki jankari uplabdh nahi hai." if user_language == "hi" else "Scheme information is not available right now."
                                print("→ Schemes data is empty")
                                await websocket.send_text(json.dumps({"type": "text", "token": response_text, "last": True}))
                                return
                    elif isinstance(schemes, list) and len(schemes) > 0:
                        schemes_list = schemes
                    else:
                        response_text = "Abhi yojna ki jankari uplabdh nahi hai." if user_language == "hi" else "Scheme information is not available right now."
                        print("→ Invalid schemes format")
                        await websocket.send_text(json.dumps({"type": "text", "token": response_text, "last": True}))
                        return
                    
                    # Select random scheme
                    random_scheme = random.choice(schemes_list)
                    
                    # Store schemes data in session
                    scheme_sessions[call_sid] = {
                        "schemes": schemes_list, 
                        "index": 0,
                        "current_scheme": random_scheme
                    }
                    
                    # Change state to SCHEME_RECOMMENDATION
                    ivr_states[call_sid] = IVRState.SCHEME_RECOMMENDATION
                    
                    # Get scheme name
                    scheme_name = random_scheme.get('name', random_scheme.get('title', 'Unknown Scheme')) if isinstance(random_scheme, dict) else str(random_scheme)
                    
                    # Create response with option to hear all schemes
                    if user_language == "hi":
                        response_text = f"Aapke liye yeh yojna sujhaayi ja rahi hai: {scheme_name}. Saari yojnaon ko sunne ke liye 5 dabaye. Mukhya menu ke liye 9 dabaye."
                    else:
                        response_text = f"Here is a recommended scheme for you: {scheme_name}. Press 5 to hear all schemes. Press 9 for main menu."
                    
                    print(f"→ Scheme recommended: {scheme_name}")
                    print(f"→ Total schemes available: {len(schemes_list)}")
                    
            except Exception as e:
                print(f"ERROR fetching schemes: {e}")
                response_text = "Yojna jankari laane mein samasya hui. Kripya baad mein prayas karein." if user_language == "hi" else "There was a problem fetching scheme information. Please try again later."

        elif digit == "2":
            ivr_states[call_sid] = IVRState.COMPLAINT_MENU
            response_text = IVR_PROMPTS["complaint_menu"][user_language]
            print("→ Moving to COMPLAINT_MENU")
        elif digit == "3":
            response_text = "Sarkari services jald hi uplabdh hongi. Mukhya menu ke liye 9 dabaye." if user_language == "hi" else "Government services will be available soon. Press 9 for main menu."
            print("→ Option 3: Government Services (Not implemented)")
        elif digit == "4":
            response_text = "Document jankari jald hi uplabdh hogi. Mukhya menu ke liye 9 dabaye." if user_language == "hi" else "Document information will be available soon. Press 9 for main menu."
            print("→ Option 4: Documents (Not implemented)")
        elif digit == "9":
            response_text = IVR_PROMPTS["main_menu"][user_language]
            print("→ Repeating main menu")
        else:
            response_text = "Galat chunav. " + IVR_PROMPTS["main_menu"][user_language] if user_language == "hi" else "Invalid choice. " + IVR_PROMPTS["main_menu"]["en"]
            print("→ Invalid input")
    
    elif current_state == IVRState.SCHEME_RECOMMENDATION:
        if digit == "5":
            # Start reading all schemes
            if call_sid in scheme_sessions and scheme_sessions[call_sid].get("schemes"):
                schemes_list = scheme_sessions[call_sid]["schemes"]
                ivr_states[call_sid] = IVRState.SCHEME_LISTENING
                scheme_sessions[call_sid]["index"] = 0
                
                # Read first scheme
                first_scheme = schemes_list[0]
                scheme_name = first_scheme.get('name', first_scheme.get('title', 'Unknown Scheme')) if isinstance(first_scheme, dict) else str(first_scheme)
                
                # Get scheme description if available
                scheme_desc = first_scheme.get('description', first_scheme.get('desc', '')) if isinstance(first_scheme, dict) else ''
                
                if user_language == "hi":
                    response_text = f"Yojna {1}: {scheme_name}."
                    if scheme_desc:
                        response_text += f" {scheme_desc}."
                    response_text += f" Agle yojna ke liye 6 dabaye. Mukhya menu ke liye 9 dabaye."
                else:
                    response_text = f"Scheme {1}: {scheme_name}."
                    if scheme_desc:
                        response_text += f" {scheme_desc}."
                    response_text += f" Press 6 for next scheme. Press 9 for main menu."
                
                print(f"→ Started reading all schemes (1/{len(schemes_list)})")
            else:
                response_text = "Yojnaon ki jankari uplabdh nahi hai." if user_language == "hi" else "Scheme information is not available."
                
        elif digit == "9":
            # Return to main menu
            ivr_states[call_sid] = IVRState.MAIN_MENU
            response_text = IVR_PROMPTS["main_menu"][user_language]
            if call_sid in scheme_sessions:
                scheme_sessions.pop(call_sid)
            print("→ Returning to MAIN_MENU from scheme recommendation")
        else:
            # Invalid input in scheme recommendation state
            if user_language == "hi":
                response_text = "Galat chunav. Saari yojnaon ko sunne ke liye 5 dabaye. Mukhya menu ke liye 9 dabaye."
            else:
                response_text = "Invalid choice. Press 5 to hear all schemes. Press 9 for main menu."
            print("→ Invalid input in SCHEME_RECOMMENDATION state")
    
    elif current_state == IVRState.SCHEME_LISTENING:
        if digit == "6":
            # Move to next scheme
            if call_sid in scheme_sessions:
                current_index = scheme_sessions[call_sid]["index"]
                schemes_list = scheme_sessions[call_sid]["schemes"]
                
                next_index = current_index + 1
                
                if next_index < len(schemes_list):
                    # Read next scheme
                    scheme_sessions[call_sid]["index"] = next_index
                    next_scheme = schemes_list[next_index]
                    scheme_name = next_scheme.get('name', next_scheme.get('title', 'Unknown Scheme')) if isinstance(next_scheme, dict) else str(next_scheme)
                    scheme_desc = next_scheme.get('description', next_scheme.get('desc', '')) if isinstance(next_scheme, dict) else ''
                    
                    if user_language == "hi":
                        response_text = f"Yojna {next_index + 1}: {scheme_name}."
                        if scheme_desc:
                            response_text += f" {scheme_desc}."
                        response_text += f" Agle yojna ke liye 6 dabaye. Mukhya menu ke liye 9 dabaye."
                    else:
                        response_text = f"Scheme {next_index + 1}: {scheme_name}."
                        if scheme_desc:
                            response_text += f" {scheme_desc}."
                        response_text += f" Press 6 for next scheme. Press 9 for main menu."
                    
                    print(f"→ Reading scheme {next_index + 1}/{len(schemes_list)}")
                else:
                    # Reached end of schemes
                    if user_language == "hi":
                        response_text = "Saari yojnaon ki jankari samapt ho gayi hai. Mukhya menu ke liye 9 dabaye."
                    else:
                        response_text = "You have reached the end of all schemes. Press 9 for main menu."
                    
                    ivr_states[call_sid] = IVRState.SCHEME_RECOMMENDATION
                    print("→ Reached end of schemes list")
            else:
                response_text = "Yojnaon ki jankari uplabdh nahi hai." if user_language == "hi" else "Scheme information is not available."
                
        elif digit == "9":
            # Return to main menu
            ivr_states[call_sid] = IVRState.MAIN_MENU
            response_text = IVR_PROMPTS["main_menu"][user_language]
            if call_sid in scheme_sessions:
                scheme_sessions.pop(call_sid)
            print("→ Returning to MAIN_MENU from scheme listening")
        else:
            # Invalid input while listening to schemes
            if user_language == "hi":
                response_text = "Galat chunav. Agle yojna ke liye 6 dabaye. Mukhya menu ke liye 9 dabaye."
            else:
                response_text = "Invalid choice. Press 6 for next scheme. Press 9 for main menu."
            print("→ Invalid input in SCHEME_LISTENING state")
    
    elif current_state == IVRState.COMPLAINT_MENU:
        if digit == "1":
            ivr_states[call_sid] = IVRState.AI_COMPLAINT_FILING
            model = genai.GenerativeModel(
                model_name='gemini-2.5-flash',
                system_instruction=COMPLAINT_SYSTEM_PROMPT
            )
            sessions[call_sid]["chat"] = model.start_chat(history=[])
            complaint_data[call_sid] = {}
            response_text = IVR_PROMPTS["ai_activation"][user_language]
            print("\n" + "+"*60)
            print("AI COMPLAINT SYSTEM ACTIVATED")
            print("+"*60)
            print("→ Gemini model initialized for complaint filing")
            print("→ User can now speak naturally to file complaint")
        elif digit == "2":
            response_text = "Shikayat status seva jald hi uplabdh hogi. Pichhle menu ke liye 9 dabaye." if user_language == "hi" else "Complaint status service will be available soon. Press 9 for previous menu."
            print("→ Option 2: Complaint Status (Not implemented)")
        elif digit == "9":
            ivr_states[call_sid] = IVRState.MAIN_MENU
            response_text = IVR_PROMPTS["main_menu"][user_language]
            print("→ Returning to MAIN_MENU")
        else:
            response_text = "Galat chunav. " + IVR_PROMPTS["complaint_menu"][user_language] if user_language == "hi" else "Invalid choice. " + IVR_PROMPTS["complaint_menu"]["en"]
            print("→ Invalid input")
    
    elif current_state == IVRState.AI_GENERAL_ASSISTANCE:
        if digit == "1":
            sessions[call_sid]["language"] = "hi"
            ivr_states[call_sid] = IVRState.MAIN_MENU
            response_text = IVR_PROMPTS["main_menu"]["hi"]
            print("→ User pressed 1 in AI mode, setting Hindi and going to MAIN_MENU")
        elif digit == "2":
            sessions[call_sid]["language"] = "en"
            ivr_states[call_sid] = IVRState.MAIN_MENU
            response_text = IVR_PROMPTS["main_menu"]["en"]
            print("→ User pressed 2 in AI mode, setting English and going to MAIN_MENU")
        elif digit == "9":
            ivr_states[call_sid] = IVRState.MAIN_MENU
            response_text = IVR_PROMPTS["main_menu"][user_language]
            print("→ User pressed 9, returning to MAIN_MENU")
        else:
            print(f"→ User pressed {digit} during AI assistance, ignoring")
            return
    
    if response_text:
        await websocket.send_text(
            json.dumps({
                "type": "text",
                "token": response_text,
                "last": True
            })
        )
        print(f"\n→ Response sent: {response_text[:100]}...\n")
        
async def process_ai_complaint(call_sid, user_input, websocket):
    """Process user input during AI complaint filing"""
    chat_session = sessions[call_sid].get("chat")
    user_language = sessions[call_sid].get("language", "hi")
    
    print(f"\n{'~'*60}")
    print(f"AI COMPLAINT PROCESSING")
    print(f"Call SID: {call_sid}")
    print(f"User Input: {user_input}")
    print(f"{'~'*60}\n")
    
    if not chat_session:
        print("ERROR: No chat session found!")
        return
    
    try:
        response = await chat_session.send_message_async(user_input)
        response_text = response.text.strip()
        
        print(f"AI Response (raw): {response_text}\n")
        
        # FIXED: Better parsing of COMPLAINT_READY response
        if "COMPLAINT_READY|" in response_text:
            # Extract only the COMPLAINT_READY line
            complaint_line = None
            for line in response_text.split('\n'):
                if line.strip().startswith("COMPLAINT_READY|"):
                    complaint_line = line.strip()
                    break
            
            if not complaint_line:
                # Try to find it anywhere in the text
                match = re.search(r'COMPLAINT_READY\|([^|]+)\|([^|]+)\|([^|]+)\|([^|\n]+)', response_text)
                if match:
                    category = match.group(1).strip()
                    description = match.group(2).strip()
                    location = match.group(3).strip()
                    duration = match.group(4).strip()
                else:
                    print("ERROR: Could not parse COMPLAINT_READY format")
                    await websocket.send_text(
                        json.dumps({
                            "type": "text",
                            "token": response_text,
                            "last": True
                        })
                    )
                    return
            else:
                parts = complaint_line.split("|")
                if len(parts) >= 5:
                    category = parts[1].strip()
                    description = parts[2].strip()
                    location = parts[3].strip()
                    duration = parts[4].strip()
                else:
                    print(f"ERROR: Expected 5 parts, got {len(parts)}")
                    await websocket.send_text(
                        json.dumps({
                            "type": "text",
                            "token": response_text,
                            "last": True
                        })
                    )
                    return
            
            complaint_id = generate_complaint_id()
            
            # Store complaint data
            complaint_info = {
                "complaint_id": complaint_id,
                "category": category,
                "description": description,
                "location": location,
                "duration": duration,
                "timestamp": datetime.now().isoformat(),
                "language": user_language
            }
            complaint_data[call_sid] = complaint_info
            
            print("\n" + "="*60)
            print("COMPLAINT READY - FILED SUCCESSFULLY")
            print("="*60)
            print(f"Complaint ID: {complaint_id}")
            print(f"Category: {category}")
            print(f"Description: {description}")
            print(f"Location: {location}")
            print(f"Duration: {duration}")
            print(f"Timestamp: {complaint_info['timestamp']}")
            print(f"Language: {user_language}")
            print("="*60 + "\n")
            
            # Send confirmation to user
            confirmation_text = f"Aapki shikayat safalta purvak darj ki gayi hai. Aapki complaint ID hai {complaint_id}. Call ke baad aapko SMS bhi milega. Dhanyavaad!" if user_language == "hi" else f"Your complaint has been successfully registered. Your complaint ID is {complaint_id}. You will receive an SMS after the call. Thank you!"
            
            await websocket.send_text(
                json.dumps({
                    "type": "text",
                    "token": confirmation_text,
                    "last": True
                })
            )
            
            ivr_states[call_sid] = IVRState.COMPLAINT_FILED
            print(f"→ State changed to COMPLAINT_FILED")
            print(f"→ Confirmation sent to user")
            print(f"→ SMS will be sent after call ends\n")
        else:
            # Send AI response to user
            await websocket.send_text(
                json.dumps({
                    "type": "text",
                    "token": response_text,
                    "last": True
                })
            )
            print(f"→ AI response sent to user\n")
            
    except Exception as e:
        print(f"ERROR in AI processing: {e}\n")
        
        error_msg = "Kshama karein, kuch samassya ho gayi hai. Kripya thodi der baad punah prayas karein." if user_language == "hi" else "Sorry, there was an issue. Please try again later."
        
        await websocket.send_text(
            json.dumps({
                "type": "text",
                "token": error_msg,
                "last": True
            })
        )

async def process_ai_general(call_sid, user_input, websocket):
    """Process user input during general AI assistance"""
    chat_session = sessions[call_sid].get("chat")
    
    print(f"\n{'~'*60}")
    print(f"AI GENERAL ASSISTANCE")
    print(f"Call SID: {call_sid}")
    print(f"User Input: {user_input}")
    print(f"{'~'*60}\n")
    
    if not chat_session:
        print("ERROR: No chat session found!")
        return
    
    try:
        response = await chat_session.send_message_async(user_input)
        response_text = response.text.strip()
        
        print(f"AI Response: {response_text}\n")
        
        await websocket.send_text(
            json.dumps({
                "type": "text",
                "token": response_text,
                "last": True
            })
        )
        print(f"→ AI response sent to user\n")
            
    except Exception as e:
        print(f"ERROR in AI processing: {e}\n")

async def process_accumulated_speech(call_sid, websocket):
    """Process accumulated speech after timeout"""
    await asyncio.sleep(SPEECH_TIMEOUT)
    
    if call_sid not in speech_buffers:
        return
    
    buffer_data = speech_buffers[call_sid]
    accumulated_text = buffer_data["text"].strip()
    
    if len(accumulated_text) < MIN_PROMPT_LENGTH:
        speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
        return
    
    time_since_update = (datetime.now() - buffer_data["last_update"]).total_seconds()
    if time_since_update < SPEECH_TIMEOUT:
        return
    
    if call_sid in processing_locks and processing_locks[call_sid]:
        return
    
    processing_locks[call_sid] = True
    
    try:
        current_state = ivr_states.get(call_sid, IVRState.LANGUAGE_SELECTION)
        
        print(f"[PROCESSING ACCUMULATED] Text: '{accumulated_text}' | State: {current_state.value}")
        
        # DTMF Detection
        digit = None
        
        if len(accumulated_text) == 1 and accumulated_text.isdigit():
            digit = accumulated_text
            print(f"[DTMF Pattern 1] Single digit character: {digit}")
        
        elif len(accumulated_text) <= 5:
            digit_map = {
                "0": "0", "1": "1", "2": "2", "3": "3", "4": "4", 
                "5": "5", "6": "6", "7": "7", "8": "8", "9": "9",
                "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
                "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
                "एक": "1", "दो": "2", "तीन": "3", "चार": "4", "नौ": "9",
                "ek": "1", "do": "2", "teen": "3", "char": "4", "nau": "9", "nou": "9"
            }
            
            text_lower = accumulated_text.lower().strip()
            if text_lower in digit_map:
                digit = digit_map[text_lower]
                print(f"[DTMF Pattern 2] Spoken digit '{accumulated_text}' → {digit}")
        
        # Process based on state
        if digit and current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU]:
            await process_dtmf_input(call_sid, digit, websocket)
        elif current_state == IVRState.AI_COMPLAINT_FILING:
            await process_ai_complaint(call_sid, accumulated_text, websocket)
        elif current_state == IVRState.AI_GENERAL_ASSISTANCE:
            await process_ai_general(call_sid, accumulated_text, websocket)
        else:
            print(f"Received speech in menu state: {current_state.value}")
            print(f"Speech content: {accumulated_text}")
            reset_inactivity_timer(call_sid, websocket)
        
        speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
        
    except Exception as e:
        print(f"Error processing speech: {e}")
    finally:
        processing_locks[call_sid] = False

# @app.post("/twiml")
# async def twiml_endpoint():
#     """Endpoint that returns TwiML for Twilio"""
    # welcome_greeting = IVR_PROMPTS["welcome"]["hi"] + " " + IVR_PROMPTS["welcome"]["en"]
    
#     xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
#     <Response>
#     <Connect>
#     <ConversationRelay url="{WS_URL}" welcomeGreeting="{welcome_greeting}" ttsProvider="ElevenLabs" voice="FGY2WhTYpPnrIDTdsKH5" language="hi-IN" dtmfDetection="true" interruptible="true" />
#     </Connect>
#     </Response>"""
    
#     return Response(content=xml_response, media_type="text/xml")

WELCOME_GREETING = "नमस्ते! मैं Twilio और Google Gemini द्वारा संचालित एक वॉइस असिस्टेंट हूं। मुझसे कुछ भी पूछें!"
@app.post("/twiml")
async def twiml_endpoint():
    """Endpoint that returns TwiML for Twilio to connect to the WebSocket"""
    xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
    <Response>
    <Connect>
    <ConversationRelay url="{WS_URL}" welcomeGreeting="{WELCOME_GREETING}" ttsProvider="ElevenLabs" voice="FGY2WhTYpPnrIDTdsKH5" language="hi-IN" />
    </Connect>
    </Response>"""
    
    return Response(content=xml_response, media_type="text/xml")



@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for real-time communication"""
    await websocket.accept()
    call_sid = None
    
    try:
        while True:
            data = await websocket.receive_text()
            message = json.loads(data)
            
            if message["type"] == "setup":
                call_sid = message["callSid"]
                
                # Extract caller phone number
                caller_number = message.get("from", "")
                if caller_number:
                    caller_phone_numbers[call_sid] = caller_number
                    print(f"\n{'#'*60}")
                    print(f"CALLER PHONE NUMBER CAPTURED")
                    print(f"Call SID: {call_sid}")
                    print(f"Phone Number: {caller_number}")
                    print(f"{'#'*60}\n")
                
                print(f"\n{'#'*60}")
                print(f"NEW CALL STARTED")
                print(f"Call SID: {call_sid}")
                print(f"From: {caller_number}")
                print(f"Timestamp: {datetime.now()}")
                print(f"{'#'*60}\n")
                
                ivr_states[call_sid] = IVRState.LANGUAGE_SELECTION
                speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
                processing_locks[call_sid] = False
                sessions[call_sid] = {}
                last_activity[call_sid] = datetime.now()
                welcome_complete[call_sid] = False
                
                asyncio.create_task(mark_welcome_complete(call_sid))
                
                print("→ Call setup complete. Welcome message will auto-complete in 8 seconds.")
                
            elif message["type"] == "prompt":
                if not call_sid:
                    continue

                user_prompt = message["voicePrompt"].strip()
                
                print(f"[PROMPT RECEIVED] '{user_prompt}' | Length: {len(user_prompt)} | State: {ivr_states.get(call_sid, 'unknown').value if call_sid in ivr_states else 'unknown'}")
                
                # Aggressive DTMF detection
                if len(user_prompt) <= 3:
                    digit_map = {
                        "0": "0", "1": "1", "2": "2", "3": "3", "4": "4", 
                        "5": "5", "6": "6", "7": "7", "8": "8", "9": "9",
                        "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
                        "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
                        "शून्य": "0", "एक": "1", "दो": "2", "तीन": "3", "चार": "4",
                        "पांच": "5", "छह": "6", "सात": "7", "आठ": "8", "नौ": "9",
                        "ek": "1", "do": "2", "teen": "3", "char": "4", "paanch": "5",
                        "chhe": "6", "saat": "7", "aath": "8", "nau": "9", "nou": "9"
                    }
                    
                    user_prompt_lower = user_prompt.lower().strip()
                    if user_prompt_lower in digit_map:
                        digit = digit_map[user_prompt_lower]
                        print(f"[VOICE->DTMF CONVERSION] '{user_prompt}' → Digit: {digit}")
                        
                        current_state = ivr_states.get(call_sid, IVRState.LANGUAGE_SELECTION)
                        if current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU]:
                            await process_dtmf_input(call_sid, digit, websocket)
                            if call_sid in speech_buffers:
                                speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
                            continue
                
                reset_inactivity_timer(call_sid, websocket)
                
                if call_sid in speech_buffers:
                    buffer_data = speech_buffers[call_sid]
                    
                    if buffer_data["task"] and not buffer_data["task"].done():
                        buffer_data["task"].cancel()
                    
                    if buffer_data["text"]:
                        buffer_data["text"] += " " + user_prompt
                    else:
                        buffer_data["text"] = user_prompt
                    
                    buffer_data["last_update"] = datetime.now()
                    
                    buffer_data["task"] = asyncio.create_task(
                        process_accumulated_speech(call_sid, websocket)
                    )
            
            elif message["type"] == "dtmf":
                digit = message.get("digit", "")
                print(f"[DTMF RECEIVED] Digit: {digit}")
                
                if digit and call_sid:
                    await process_dtmf_input(call_sid, digit, websocket)
            
            else:
                print(f"[UNKNOWN MESSAGE TYPE] {message.get('type', 'no type')}")
                
                if call_sid and call_sid not in welcome_complete:
                    welcome_complete[call_sid] = True
                    print("→ Welcome message assumed complete after interrupt")
                
                reset_inactivity_timer(call_sid, websocket)
                
                if call_sid in speech_buffers:
                    buffer_data = speech_buffers[call_sid]
                    if buffer_data["task"] and not buffer_data["task"].done():
                        buffer_data["task"].cancel()
                    speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
                
    except WebSocketDisconnect:
        print(f"\n{'#'*60}")
        print(f"CALL ENDED")
        print(f"Call SID: {call_sid}")
        print(f"Timestamp: {datetime.now()}")
        
        # Send SMS after call ends if complaint was filed
        if call_sid and call_sid in complaint_data and complaint_data[call_sid]:
            complaint_info = complaint_data[call_sid]
            print("\nFINAL COMPLAINT SUMMARY:")
            print(json.dumps(complaint_info, indent=2, ensure_ascii=False))
            
            # Send SMS after call disconnects
            phone_number = caller_phone_numbers.get(call_sid)
            if phone_number:
                print("\n→ Sending SMS confirmation after call end...")
                await send_complaint_sms(
                    phone_number,
                    complaint_info["complaint_id"],
                    complaint_info["language"]
                )
            else:
                print("\n⚠ WARNING: No phone number found, cannot send SMS")
        
        print(f"{'#'*60}\n")
        
        if call_sid:
            if call_sid in inactivity_timers:
                timer = inactivity_timers[call_sid]
                if timer and not timer.done():
                    timer.cancel()
                inactivity_timers.pop(call_sid)
            
            sessions.pop(call_sid, None)
            if call_sid in speech_buffers:
                buffer_data = speech_buffers[call_sid]
                if buffer_data["task"] and not buffer_data["task"].done():
                    buffer_data["task"].cancel()
                speech_buffers.pop(call_sid)
            processing_locks.pop(call_sid, None)
            ivr_states.pop(call_sid, None)
            complaint_data.pop(call_sid, None)
            last_activity.pop(call_sid, None)
            welcome_complete.pop(call_sid, None)
            caller_phone_numbers.pop(call_sid, None)

if __name__ == "__main__":
    print(f"\n{'*'*60}")
    print(f"NITINIDHI SMART IVR SYSTEM")
    print(f"{'*'*60}")
    print(f"Server starting on port {PORT}")
    print(f"WebSocket URL: {WS_URL}")
    print(f"Speech timeout: {SPEECH_TIMEOUT}s")
    print(f"Inactivity timeout: {INACTIVITY_TIMEOUT}s")
    print(f"{'*'*60}\n")
    uvicorn.run(app, host="0.0.0.0", port=PORT)