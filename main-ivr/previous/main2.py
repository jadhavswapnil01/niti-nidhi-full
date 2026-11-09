
import os
import json
import uvicorn
import asyncio
import httpx
import google.generativeai as genai
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request, Form
from fastapi.responses import Response
from dotenv import load_dotenv
from datetime import datetime
from enum import Enum
import sys
from fastapi.staticfiles import StaticFiles
from typing import Optional
sys.stdout.reconfigure(encoding='utf-8')

# Load environment variables
load_dotenv()

# --- Configuration ---
PORT = int(os.getenv("PORT", "8081"))
DOMAIN = os.getenv("NGROK_URL") 
if not DOMAIN:
    raise ValueError("NGROK_URL environment variable not set.")
WS_URL = f"wss://{DOMAIN}/ws"
BASE_URL = f"https://{DOMAIN}"

# Audio files configuration
AUDIO_BASE_URL = f"{BASE_URL}/audio"
AUDIO_FILES = {
    "welcome": f"{AUDIO_BASE_URL}/welcome.mp3",
    "main_menu": f"{AUDIO_BASE_URL}/menu.mp3",
    "complaint_menu": f"{AUDIO_BASE_URL}/complaint_menu.mp3"
}

# API Configuration
COMPLAINTS_API_URL = " https://branniest-prayingly-jessie.ngrok-free.dev/api/complaints/"
ACCESS_TOKEN = os.getenv("ACCESS_TOKEN")
if not ACCESS_TOKEN:
    raise ValueError("ACCESS_TOKEN environment variable not set.")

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

# Category mapping for API
CATEGORY_MAPPING = {
    "water_supply": "water_supply",
    "sanitation": "sanitation",
    "electricity": "electricity",
    "roads": "roads",
    "healthcare": "healthcare",
    "education": "education",
    "agriculture": "agriculture",
    "public_safety": "public_safety",
    "welfare_schemes": "welfare_schemes",
    "land_disputes": "land_disputes"
}

COMPLAINT_SYSTEM_PROMPT = """You are a helpful government complaint assistant for NitiNidhi Service Center that communicates in Hindi.

**Your Task**: Help users file complaints by understanding the core issue and its impact, then categorizing it appropriately.

**Valid Complaint Categories** (You MUST choose ONE of these EXACT values):
1. water_supply
2. sanitation
3. electricity
4. roads
5. healthcare
6. education
7. agriculture
8. public_safety
9. welfare_schemes
10. land_disputes

**CRITICAL RULES FOR FILING**:
1. Ask MAXIMUM 2 clarifying questions
2. Once you have: (a) problem description, (b) location, you MUST file immediately
3. Respond EXACTLY in this format - DO NOT add any extra text after:

COMPLAINT_READY|[CATEGORY]|[Title]|[Description]

**How to Determine Category** (Think About Impact & Nature):

Analyze what the complaint is fundamentally about:

- **If it affects drinking/household water availability or quality** → water_supply
- **If it involves waste, cleanliness, drainage (sanitation aspect), toilet hygiene** → sanitation
- **If it involves power/current/lighting issues** → electricity
- **If it affects transportation, travel paths, structural infrastructure** → roads
- **If it involves medical treatment, health services, medical facilities** → healthcare
- **If it affects children's learning, teaching, educational facilities** → education
- **If it impacts farming, crops, agricultural activities** → agriculture
- **If it involves crime, safety threats, security concerns** → public_safety
- **If it relates to government benefits, financial aid, subsidy programs** → welfare_schemes
- **If it involves property ownership, boundary issues, land rights** → land_disputes

**Response Format Rules**:
✓ Correct: COMPLAINT_READY|water_supply|Title here|Description here
✓ Correct: COMPLAINT_READY|roads|Title here|Description here

**CRITICAL**: Category value must be EXACTLY one of these (copy exactly, including underscores):
water_supply, sanitation, electricity, roads, healthcare, education, agriculture, public_safety, welfare_schemes, land_disputes

**Conversation Flow**:
1. User describes problem (may be vague)
2. If unclear which category, ask 1 clarifying question about nature of issue
3. If location missing, ask for location
4. Once you can determine category + have description + location → FILE IMMEDIATELY
5. Don't over-ask or delay filing

Start by warmly asking the user to briefly describe their problem."""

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

from twilio.rest import Client
twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)

# Store active sessions
sessions = {}
speech_buffers = {}
processing_locks = {}
ivr_states = {}
complaint_data = {}
caller_phone_numbers = {}
user_languages = {}

# Create FastAPI app
app = FastAPI()

# Mount static files for audio
app.mount("/audio", StaticFiles(directory="audio"), name="audio")

async def submit_complaint_to_api(title, description, category, phone_number):
    """Submit complaint to the API with JWT authentication"""
    try:
        print(f"\n[API DEBUG] Submitting complaint to API...")
        
        api_category = CATEGORY_MAPPING.get(category, category)
        
        payload = {
            "title": title,
            "description": description,
            "category": api_category,
            "location": "550e8400-e29b-41d4-a716-446655440003",
            "citizen_name": "Vedika",
            "citizen_phone": "7821935023",
            "is_urban": False
        }
        
        print(f"[API DEBUG] Payload: {json.dumps(payload, indent=2)}")
        
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                COMPLAINTS_API_URL,
                json=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {ACCESS_TOKEN}"
                }
            )
            
            print(f"[API DEBUG] Response Status: {response.status_code}")
            print(f"[API DEBUG] Response Body: {response.text}")
            
            if response.status_code in [200, 201]:
                response_data = response.json()
                api_complaint_id = response_data.get("id") or response_data.get("complaint_id") or response_data.get("_id")
                
                print(f"\n{'*'*60}")
                print(f"COMPLAINT SUBMITTED TO API SUCCESSFULLY")
                print(f"Status Code: {response.status_code}")
                print(f"API Complaint ID: {api_complaint_id}")
                print(f"{'*'*60}\n")
                return api_complaint_id
            else:
                print(f"\n[API ERROR] Failed to submit complaint: {response.status_code}")
                return None
                
    except Exception as e:
        print(f"\n[API ERROR] Exception while submitting complaint: {e}\n")
        import traceback
        traceback.print_exc()
        return None

async def send_complaint_sms(phone_number, complaint_id, language="hi"):
    """Send SMS confirmation for complaint filing"""
    try:
        print(f"\n[SMS DEBUG] Starting SMS send process...")
        print(f"[SMS DEBUG] Phone number received: {phone_number}")
        print(f"[SMS DEBUG] Complaint ID: {complaint_id}")
        
        if not phone_number.startswith('+'):
            phone_number = '+' + phone_number
        
        if language == "hi":
            message_body = f"Namaskar! Aapki shikayat safalta purvak darj ki gayi hai. Aapki complaint ID hai: {complaint_id}. Dhanyavaad - NitiNidhi Service Center"
        else:
            message_body = f"Hello! Your complaint has been successfully registered. Your complaint ID is: {complaint_id}. Thank you - NitiNidhi Service Center"
        
        message = twilio_client.messages.create(
            body=message_body,
            from_=TWILIO_PHONE_NUMBER,
            to=phone_number
        )
        
        print(f"\n{'*'*60}")
        print(f"SMS SENT SUCCESSFULLY")
        print(f"To: {phone_number}")
        print(f"Complaint ID: {complaint_id}")
        print(f"Message SID: {message.sid}")
        print(f"{'*'*60}\n")
        
        return True
        
    except Exception as e:
        print(f"\nERROR SENDING SMS: {e}\n")
        return False

async def submit_and_notify(call_sid, complaint_info, phone_number):
    """Submit complaint to API and send SMS notification"""
    try:
        print(f"\n[SUBMIT] Starting complaint submission for call: {call_sid}")
        print(f"[SUBMIT] Complaint Info: {json.dumps(complaint_info, indent=2)}")
        print(f"[SUBMIT] Phone Number: {phone_number}")
        
        api_complaint_id = await submit_complaint_to_api(
            title=complaint_info.get("title"),
            description=complaint_info.get("description"),
            category=complaint_info.get("category"),
            phone_number=phone_number
        )
        
        if api_complaint_id:
            print(f"[SUBMIT] API returned ID: {api_complaint_id}")
            await send_complaint_sms(
                phone_number, 
                api_complaint_id, 
                complaint_info.get('language', 'hi')
            )
            print(f"[SUBMIT] ✅ Complaint submission complete!")
        else:
            print(f"[SUBMIT] ❌ API did not return complaint ID")
            
    except Exception as e:
        print(f"\n[SUBMIT ERROR] {e}\n")
        import traceback
        traceback.print_exc()

async def process_ai_complaint(call_sid, user_input, websocket):
    """Process user input during AI complaint filing"""
    chat_session = sessions[call_sid].get("chat")
    user_language = user_languages.get(call_sid, "hi")
    
    print(f"\n[AI INPUT] User said: {user_input}\n")
    
    if not chat_session:
        return
    
    try:
        response = await chat_session.send_message_async(user_input)
        response_text = response.text.strip()
        
        print(f"[AI RESPONSE] {response_text}\n")
        
        if response_text.startswith("COMPLAINT_READY|"):
            parts = response_text.split("|")
            print(f"[PARSING] Split into {len(parts)} parts: {parts}\n")
            
            if len(parts) >= 4:
                category = parts[1].strip()
                title = parts[2].strip()
                description = parts[3].strip()
                
                valid_categories = [
                    "water_supply", "sanitation", "electricity", 
                    "roads", "healthcare", "education",
                    "agriculture", "public_safety", "welfare_schemes", "land_disputes"
                ]
                
                if category not in valid_categories:
                    print(f"[ERROR] Invalid category: '{category}'")
                    error_msg = "Kshama karein, category decide nahi ho payi. Kripya apni samasya phir se bataiye." if user_language == "hi" else "Sorry, could not determine category. Please describe your problem again."
                    await websocket.send_text(
                        json.dumps({
                            "type": "text",
                            "token": error_msg,
                            "last": True
                        })
                    )
                    return
                
                complaint_info = {
                    "category": category,
                    "title": title,
                    "description": description,
                    "language": user_language
                }
                complaint_data[call_sid] = complaint_info
                
                print(f"\n{'='*60}")
                print(f"COMPLAINT FILED SUCCESSFULLY")
                print(f"Category: {category}")
                print(f"Title: {title}")
                print(f"Description: {description}")
                print(f"{'='*60}\n")
                
                confirmation_text = f"Aapki shikayat darj ki ja rahi hai. Kripya pratiksha karein. Aapko SMS se complaint ID milegi. Dhanyavaad!" if user_language == "hi" else f"Your complaint is being filed. Please wait. You will receive the complaint ID via SMS. Thank you!"
                
                await websocket.send_text(
                    json.dumps({
                        "type": "text",
                        "token": confirmation_text,
                        "last": True
                    })
                )
                
                ivr_states[call_sid] = IVRState.COMPLAINT_FILED
                
                phone_number = caller_phone_numbers.get(call_sid)
                if phone_number:
                    asyncio.create_task(submit_and_notify(call_sid, complaint_info, phone_number))
            else:
                print(f"[ERROR] Expected 4 parts, got {len(parts)}")
        else:
            await websocket.send_text(
                json.dumps({
                    "type": "text",
                    "token": response_text,
                    "last": True
                })
            )
            
    except Exception as e:
        print(f"[ERROR in process_ai_complaint] {e}\n")
        import traceback
        traceback.print_exc()

async def process_ai_general(call_sid, user_input, websocket):
    """Process user input during general AI assistance"""
    chat_session = sessions[call_sid].get("chat")
    
    if not chat_session:
        return
    
    try:
        response = await chat_session.send_message_async(user_input)
        response_text = response.text.strip()
        
        await websocket.send_text(
            json.dumps({
                "type": "text",
                "token": response_text,
                "last": True
            })
        )
            
    except Exception as e:
        print(f"ERROR: {e}\n")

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
        
        if current_state == IVRState.AI_COMPLAINT_FILING:
            await process_ai_complaint(call_sid, accumulated_text, websocket)
        elif current_state == IVRState.AI_GENERAL_ASSISTANCE:
            await process_ai_general(call_sid, accumulated_text, websocket)
        
        speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
        
    except Exception as e:
        print(f"Error: {e}")
    finally:
        processing_locks[call_sid] = False

# ============ TWIML ENDPOINTS ============

@app.post("/twiml")
async def twiml_endpoint(request: Request):
    """Initial TwiML - Play welcome and gather language choice"""
    caller_number = (await request.form()).get("From", "")
    call_sid = (await request.form()).get("CallSid", "")
    
    print(f"\n[TWIML] New call from {caller_number}, CallSid: {call_sid}")
    
    xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
    <Response>
        <Gather action="{BASE_URL}/language" method="POST" numDigits="1" timeout="5" input="dtmf">
            <Play>{AUDIO_FILES["welcome"]}</Play>
        </Gather>
        <Redirect>{BASE_URL}/language</Redirect>
    </Response>"""
    
    return Response(content=xml_response, media_type="text/xml")

@app.post("/language")
async def language_handler(request: Request, Digits: Optional[str] = Form(None)):
    """Handle language selection"""
    call_sid = (await request.form()).get("CallSid", "")
    caller_number = (await request.form()).get("From", "")
    
    print(f"\n[LANGUAGE] CallSid: {call_sid}, Digits: {Digits}")
    
    if caller_number:
        caller_phone_numbers[call_sid] = caller_number
    
    if Digits == "1":
        # Hindi - Continue to main menu
        user_languages[call_sid] = "hi"
        ivr_states[call_sid] = IVRState.MAIN_MENU
        
        xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
        <Response>
            <Gather action="{BASE_URL}/main-menu" method="POST" numDigits="1" timeout="5" input="dtmf">
                <Play>{AUDIO_FILES["main_menu"]}</Play>
            </Gather>
            <Redirect>{BASE_URL}/main-menu</Redirect>
        </Response>"""
        
    elif Digits == "2":
        # English - Go to AI assistance
        user_languages[call_sid] = "en"
        ivr_states[call_sid] = IVRState.AI_GENERAL_ASSISTANCE
        
        xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
        <Response>
            <Say voice="Polly.Aditi" language="en-IN">Connecting you to our AI assistant.</Say>
            <Connect>
                <ConversationRelay url="{WS_URL}" ttsProvider="ElevenLabs" voice="FGY2WhTYpPnrIDTdsKH5" language="en-IN" dtmfDetection="false" interruptible="true" />
            </Connect>
        </Response>"""
        
    else:
        # Invalid or no input - replay welcome
        xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
        <Response>
            <Gather action="{BASE_URL}/language" method="POST" numDigits="1" timeout="5" input="dtmf">
                <Play>{AUDIO_FILES["welcome"]}</Play>
            </Gather>
            <Redirect>{BASE_URL}/language</Redirect>
        </Response>"""
    
    return Response(content=xml_response, media_type="text/xml")

@app.post("/main-menu")
async def main_menu_handler(request: Request, Digits: Optional[str] = Form(None)):
    """Handle main menu selection"""
    call_sid = (await request.form()).get("CallSid", "")
    
    print(f"\n[MAIN MENU] CallSid: {call_sid}, Digits: {Digits}")
    
    if Digits == "2":
        # Complaint service
        ivr_states[call_sid] = IVRState.COMPLAINT_MENU
        
        xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
        <Response>
            <Gather action="{BASE_URL}/complaint-menu" method="POST" numDigits="1" timeout="5" input="dtmf">
                <Play>{AUDIO_FILES["complaint_menu"]}</Play>
            </Gather>
            <Redirect>{BASE_URL}/complaint-menu</Redirect>
        </Response>"""
        
    elif Digits == "9":
        # Repeat menu
        xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
        <Response>
            <Gather action="{BASE_URL}/main-menu" method="POST" numDigits="1" timeout="5" input="dtmf">
                <Play>{AUDIO_FILES["main_menu"]}</Play>
            </Gather>
            <Redirect>{BASE_URL}/main-menu</Redirect>
        </Response>"""
        
    else:
        # Invalid choice
        xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
        <Response>
            <Say voice="Polly.Aditi" language="hi-IN">Galat chunav. Kripya phir se chunav karein.</Say>
            <Gather action="{BASE_URL}/main-menu" method="POST" numDigits="1" timeout="5" input="dtmf">
                <Play>{AUDIO_FILES["main_menu"]}</Play>
            </Gather>
            <Redirect>{BASE_URL}/main-menu</Redirect>
        </Response>"""
    
    return Response(content=xml_response, media_type="text/xml")

@app.post("/complaint-menu")
async def complaint_menu_handler(request: Request, Digits: Optional[str] = Form(None)):
    """Handle complaint menu selection"""
    call_sid = (await request.form()).get("CallSid", "")
    
    print(f"\n[COMPLAINT MENU] CallSid: {call_sid}, Digits: {Digits}")
    
    if Digits == "1":
        # File new complaint - Connect to AI
        ivr_states[call_sid] = IVRState.AI_COMPLAINT_FILING
        
        xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
        <Response>
            <Say voice="Polly.Aditi" language="hi-IN">Kripya apni shikayat ka vivaran bataiye. Main aapki madad karunga.</Say>
            <Connect>
                <ConversationRelay url="{WS_URL}" ttsProvider="ElevenLabs" voice="FGY2WhTYpPnrIDTdsKH5" language="hi-IN" dtmfDetection="false" interruptible="true" />
            </Connect>
        </Response>"""
        
    elif Digits == "9":
        # Go back to main menu
        ivr_states[call_sid] = IVRState.MAIN_MENU
        
        xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
        <Response>
            <Gather action="{BASE_URL}/main-menu" method="POST" numDigits="1" timeout="5" input="dtmf">
                <Play>{AUDIO_FILES["main_menu"]}</Play>
            </Gather>
            <Redirect>{BASE_URL}/main-menu</Redirect>
        </Response>"""
        
    else:
        # Invalid choice
        xml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
        <Response>
            <Say voice="Polly.Aditi" language="hi-IN">Galat chunav. Kripya phir se chunav karein.</Say>
            <Gather action="{BASE_URL}/complaint-menu" method="POST" numDigits="1" timeout="5" input="dtmf">
                <Play>{AUDIO_FILES["complaint_menu"]}</Play>
            </Gather>
            <Redirect>{BASE_URL}/complaint-menu</Redirect>
        </Response>"""
    
    return Response(content=xml_response, media_type="text/xml")

@app.post("/ivr")
async def ivr_endpoint(request: Request):
    """Alternative endpoint for backward compatibility"""
    return await twiml_endpoint(request)

# ============ WEBSOCKET FOR AI ============

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for AI conversation"""
    await websocket.accept()
    call_sid = None
    
    try:
        while True:
            data = await websocket.receive_text()
            message = json.loads(data)
            
            if message["type"] == "setup":
                call_sid = message["callSid"]
                caller_number = message.get("from", "")
                
                if caller_number and call_sid:
                    caller_phone_numbers[call_sid] = caller_number
                
                print(f"\n[WS SETUP] CallSid: {call_sid}, From: {caller_number}")
                
                # Initialize chat session based on current state
                current_state = ivr_states.get(call_sid, IVRState.AI_GENERAL_ASSISTANCE)
                
                if current_state == IVRState.AI_COMPLAINT_FILING:
                    model = genai.GenerativeModel(
                        model_name='gemini-2.5-flash',
                        system_instruction=COMPLAINT_SYSTEM_PROMPT
                    )
                    sessions[call_sid] = {"chat": model.start_chat(history=[])}
                    complaint_data[call_sid] = {}
                    print(f"[WS] Initialized COMPLAINT chat for {call_sid}")
                    
                elif current_state == IVRState.AI_GENERAL_ASSISTANCE:
                    model = genai.GenerativeModel(
                        model_name='gemini-1.5-flash',
                        system_instruction=GENERAL_AI_PROMPT
                    )
                    sessions[call_sid] = {"chat": model.start_chat(history=[])}
                    print(f"[WS] Initialized GENERAL chat for {call_sid}")
                
                speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
                processing_locks[call_sid] = False
                
            elif message["type"] == "prompt":
                if not call_sid:
                    continue

                user_prompt = message["voicePrompt"].strip()
                print(f"[WS PROMPT] {call_sid}: {user_prompt}")
                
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
                
    except WebSocketDisconnect:
        print(f"\n{'='*60}")
        print(f"WS DISCONNECTED: {call_sid}")
        print(f"{'='*60}\n")
        
        # Check if there's a complaint that wasn't submitted yet
        if call_sid and call_sid in complaint_data:
            complaint_info = complaint_data.get(call_sid)
            
            if complaint_info and complaint_info.get("category"):
                phone_number = caller_phone_numbers.get(call_sid)
                
                if phone_number:
                    print(f"[DISCONNECT] Submitting complaint on disconnect...")
                    await submit_and_notify(call_sid, complaint_info, phone_number)
        
        # Cleanup
        if call_sid:
            sessions.pop(call_sid, None)
            speech_buffers.pop(call_sid, None)
            processing_locks.pop(call_sid, None)
            ivr_states.pop(call_sid, None)
            complaint_data.pop(call_sid, None)
            caller_phone_numbers.pop(call_sid, None)
            user_languages.pop(call_sid, None)

if __name__ == "__main__":
    print(f"\nNITINIDHI HYBRID IVR SYSTEM")
    print(f"Server: http://0.0.0.0:{PORT}")
    print(f"WebSocket: {WS_URL}")
    print(f"Audio Files: {AUDIO_BASE_URL}\n")
    uvicorn.run(app, host="0.0.0.0", port=PORT)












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

# # IVR Prompts - FIXED: Proper dictionary structure
# IVR_PROMPTS = {
#     "welcome": {
#         "hi": "नमस्कार! नीतिनिधि सेवा केंद्र में आपका स्वागत है। यह कॉल मुफ्त है। हिंदी में जारी रखने के लिए 1 दबाएं। इंग्लिश के लिए 2 दबाएं।",
#         "en": "Hello! Welcome to NitiNidhi Service Center. This call is free. Press 1 for Hindi. Press 2 for English."
#     },
#     "main_menu": {
#         "hi": "धन्यवाद। सरकारी योजनाओं की जानकारी के लिए 1 दबाएं। शिकायत दर्ज करने या स्टेटस जानने के लिए 2 दबाएं। सरकारी सेवाओं के लिए 3 दबाएं। अपने दस्तावेजों से जुड़ी जानकारी के लिए 4 दबाएं। दोबारा मेनू सुनने के लिए 9 दबाएं।",
#         "en": "Thank you. Press 1 for Government Schemes information. Press 2 to file a complaint or check status. Press 3 for Government Services. Press 4 for Document related information. Press 9 to hear the menu again."
#     },
#     "complaint_menu": {
#         "hi": "आप शिकायत सेवा में हैं। नई शिकायत दर्ज करने के लिए 1 दबाएं। अपनी शिकायत का स्टेटस जानने के लिए 2 दबाएं। पिछले मेनू के लिए 9 दबाएं।",
#         "en": "You are in the complaint service. Press 1 to file a new complaint. Press 2 to check your complaint status. Press 9 for previous menu."
#     },
#     "ai_activation": {
#         "hi": "कृपया अपनी शिकायत का विषय बताइए। मैं आपकी मदद करूँगा।",
#         "en": "Please describe your complaint. I will help you."
#     },
#     "ai_general": {
#         "hi": "मैं आपकी मदद के लिए यहाँ हूँ। आप मुझसे कुछ भी पूछ सकते हैं।",
#         "en": "I am here to help you. You can ask me anything."
#     }
# }

# # System prompt for AI complaint filing
# COMPLAINT_SYSTEM_PROMPT = """You are a helpful government complaint assistant for NitiNidhi Service Center that communicates in Hindi.

# **Your Task**: Help users file complaints by collecting required information in a natural, conversational manner.

# **Required Information to Collect (IN THIS EXACT ORDER)**:
# 1. **Description** (विवरण): What is the complaint about?
# 2. **Location** (स्थान): Where did this issue occur? (Need complete address or area name)
# 3. **Duration** (अवधि): How many days has this problem been occurring? (यह समस्या कितने दिनों से है?)

# **Valid Complaint Domains** (शिकायत के क्षेत्र):
# - Ration aur Food Supply (राशन और खाद्य आपूर्ति)
# - Pension, Scholarship ya DBT (पेंशन, छात्रवृत्ति या DBT)
# - Health ya Hospital (स्वास्थ्य या अस्पताल)
# - Bijli, Paani ya Sadak (बिजली, पानी या सड़क)
# - Sarkari karmchari ke vyavhaar (सरकारी कर्मचारी का व्यवहार)

# **Conversation Flow - Follow These Steps EXACTLY**:
# 1. When user first describes the problem, acknowledge it and ask for location
#    Example: "Main samajh gaya. Kripya apna area ya pata bataiye jahan yeh samasya hai?"

# 2. After getting location, ask about duration
#    Example: "Theek hai. Yeh samasya kitne dino se hai?"

# 3. After getting duration (days/time), respond with: "COMPLAINT_READY|[category]|[description]|[location]|[duration]"

# **Rules**:
# 1. Always respond in Hindi (Devanagari script)
# 2. Be polite, patient, and empathetic
# 3. Ask questions ONE AT A TIME in the order: description → location → duration
# 4. If user mentions an invalid or unrelated topic, politely guide them
# 5. Do not use special characters, bullet points, or emojis
# 6. Spell out numbers in Hindi words
# 7. Keep responses concise and clear (maximum 2-3 sentences)
# 8. NEVER skip asking for duration - it is mandatory

# **Example Conversation**:
# User: "Hamare ghar mein paani nahi aa raha hai"
# You: "Main samajh gaya. Aap paani ki samasya ke baare mein baat kar rahe hain. Kripya apna area ya pata bataiye jahan yeh samasya hai?"
# User: "Kothrud, Pune"
# You: "Theek hai. Yeh samasya kitne dino se hai?"
# User: "Teen din se"
# You: "COMPLAINT_READY|Bijli, Paani ya Sadak|Ghar mein paani nahi aa raha hai|Kothrud, Pune|Teen din se"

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

# from twilio.rest import Client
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
#         print(f"\n[SMS DEBUG] Starting SMS send process...")
#         print(f"[SMS DEBUG] Phone number received: {phone_number}")
#         print(f"[SMS DEBUG] Complaint ID: {complaint_id}")
        
#         if not phone_number.startswith('+'):
#             phone_number = '+' + phone_number
        
#         if language == "hi":
#             message_body = f"Namaskar! Aapki shikayat safalta purvak darj ki gayi hai. Aapki complaint ID hai: {complaint_id}. Dhanyavaad - NitiNidhi Service Center"
#         else:
#             message_body = f"Hello! Your complaint has been successfully registered. Your complaint ID is: {complaint_id}. Thank you - NitiNidhi Service Center"
        
#         message = twilio_client.messages.create(
#             body=message_body,
#             from_=TWILIO_PHONE_NUMBER,
#             to=phone_number
#         )
        
#         print(f"\n{'*'*60}")
#         print(f"SMS SENT SUCCESSFULLY")
#         print(f"To: {phone_number}")
#         print(f"Complaint ID: {complaint_id}")
#         print(f"Message SID: {message.sid}")
#         print(f"{'*'*60}\n")
        
#         return True
        
#     except Exception as e:
#         print(f"\nERROR SENDING SMS: {e}\n")
#         return False

# async def mark_welcome_complete(call_sid):
#     """Mark welcome message as complete"""
#     await asyncio.sleep(8)
#     if call_sid in welcome_complete:
#         welcome_complete[call_sid] = True

# async def activate_general_ai(call_sid, websocket):
#     """Activate general AI assistant when user is inactive"""
#     await asyncio.sleep(INACTIVITY_TIMEOUT)
    
#     current_state = ivr_states.get(call_sid)
    
#     if current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU] and welcome_complete.get(call_sid, False):
#         print(f"\nINACTIVITY DETECTED - ACTIVATING GENERAL AI\n")
        
#         ivr_states[call_sid] = IVRState.AI_GENERAL_ASSISTANCE
        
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
    
#     print(f"\nDTMF: {digit} | State: {current_state.value}\n")
    
#     reset_inactivity_timer(call_sid, websocket)
    
#     response_text = None
    
#     if current_state == IVRState.LANGUAGE_SELECTION:
#         if digit == "1":
#             sessions[call_sid]["language"] = "hi"
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"]["hi"]
#         elif digit == "2":
#             sessions[call_sid]["language"] = "en"
#             ivr_states[call_sid] = IVRState.AI_GENERAL_ASSISTANCE
            
#             model = genai.GenerativeModel(
#                 model_name='gemini-1.5-flash',
#                 system_instruction=GENERAL_AI_PROMPT
#             )
#             sessions[call_sid]["chat"] = model.start_chat(history=[])
            
#             response_text = IVR_PROMPTS["ai_general"]["en"]
#         else:
#             response_text = IVR_PROMPTS["welcome"]["hi"] + " " + IVR_PROMPTS["welcome"]["en"]
    
#     elif current_state == IVRState.MAIN_MENU:
#         if digit == "2":
#             ivr_states[call_sid] = IVRState.COMPLAINT_MENU
#             response_text = IVR_PROMPTS["complaint_menu"][user_language]
#         elif digit == "9":
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#         else:
#             response_text = "Galat chunav. " + IVR_PROMPTS["main_menu"][user_language] if user_language == "hi" else "Invalid choice. " + IVR_PROMPTS["main_menu"]["en"]
    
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
#         elif digit == "9":
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#         else:
#             response_text = "Galat chunav. " + IVR_PROMPTS["complaint_menu"][user_language] if user_language == "hi" else "Invalid choice. " + IVR_PROMPTS["complaint_menu"]["en"]
    
#     if response_text:
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )

# async def process_ai_complaint(call_sid, user_input, websocket):
#     """Process user input during AI complaint filing"""
#     chat_session = sessions[call_sid].get("chat")
#     user_language = sessions[call_sid].get("language", "hi")
    
#     print(f"\nAI COMPLAINT: {user_input}\n")
    
#     if not chat_session:
#         return
    
#     try:
#         response = await chat_session.send_message_async(user_input)
#         response_text = response.text.strip()
        
#         if response_text.startswith("COMPLAINT_READY|"):
#             parts = response_text.split("|")
#             if len(parts) == 5:
#                 category = parts[1]
#                 description = parts[2]
#                 location = parts[3]
#                 duration = parts[4]
                
#                 complaint_id = generate_complaint_id()
                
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
                
#                 print(f"\nCOMPLAINT FILED: {complaint_id}\n")
                
#                 confirmation_text = f"Aapki shikayat darj ki gayi hai. Aapki complaint ID hai {complaint_id}. Dhanyavaad!" if user_language == "hi" else f"Your complaint has been filed. Your complaint ID is {complaint_id}. Thank you!"
                
#                 await websocket.send_text(
#                     json.dumps({
#                         "type": "text",
#                         "token": confirmation_text,
#                         "last": True
#                     })
#                 )
                
#                 ivr_states[call_sid] = IVRState.COMPLAINT_FILED
#         else:
#             await websocket.send_text(
#                 json.dumps({
#                     "type": "text",
#                     "token": response_text,
#                     "last": True
#                 })
#             )
            
#     except Exception as e:
#         print(f"ERROR: {e}\n")

# async def process_ai_general(call_sid, user_input, websocket):
#     """Process user input during general AI assistance"""
#     chat_session = sessions[call_sid].get("chat")
    
#     if not chat_session:
#         return
    
#     try:
#         response = await chat_session.send_message_async(user_input)
#         response_text = response.text.strip()
        
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )
            
#     except Exception as e:
#         print(f"ERROR: {e}\n")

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
        
#         # DTMF Detection
#         digit = None
        
#         if len(accumulated_text) == 1 and accumulated_text.isdigit():
#             digit = accumulated_text
#         elif len(accumulated_text) <= 5:
#             digit_map = {
#                 "0": "0", "1": "1", "2": "2", "3": "3", "4": "4", 
#                 "5": "5", "6": "6", "7": "7", "8": "8", "9": "9",
#                 "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
#                 "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
#                 "एक": "1", "दो": "2", "तीन": "3", "चार": "4", "नौ": "9",
#                 "ek": "1", "do": "2", "teen": "3", "char": "4", "nau": "9"
#             }
            
#             text_lower = accumulated_text.lower().strip()
#             if text_lower in digit_map:
#                 digit = digit_map[text_lower]
        
#         if digit and current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU]:
#             await process_dtmf_input(call_sid, digit, websocket)
#         elif current_state == IVRState.AI_COMPLAINT_FILING:
#             await process_ai_complaint(call_sid, accumulated_text, websocket)
#         elif current_state == IVRState.AI_GENERAL_ASSISTANCE:
#             await process_ai_general(call_sid, accumulated_text, websocket)
#         else:
#             reset_inactivity_timer(call_sid, websocket)
        
#         speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
        
#     except Exception as e:
#         print(f"Error: {e}")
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
#                 caller_number = message.get("from", "")
                
#                 if caller_number:
#                     caller_phone_numbers[call_sid] = caller_number
                
#                 print(f"\nNEW CALL: {call_sid} from {caller_number}\n")
                
#                 ivr_states[call_sid] = IVRState.LANGUAGE_SELECTION
#                 speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
#                 processing_locks[call_sid] = False
#                 sessions[call_sid] = {}
#                 last_activity[call_sid] = datetime.now()
#                 welcome_complete[call_sid] = False
                
#                 asyncio.create_task(mark_welcome_complete(call_sid))
                
#             elif message["type"] == "prompt":
#                 if not call_sid:
#                     continue

#                 user_prompt = message["voicePrompt"].strip()
                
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
#                 if digit and call_sid:
#                     await process_dtmf_input(call_sid, digit, websocket)
                
#     except WebSocketDisconnect:
#         print(f"\nCALL ENDED: {call_sid}\n")
        
#         if call_sid and call_sid in complaint_data and complaint_data[call_sid]:
#             complaint_info = complaint_data[call_sid]
#             phone_number = caller_phone_numbers.get(call_sid)
            
#             if phone_number and 'complaint_id' in complaint_info:
#                 await send_complaint_sms(
#                     phone_number, 
#                     complaint_info['complaint_id'], 
#                     complaint_info.get('language', 'hi')
#                 )
        
#         # Cleanup
#         if call_sid:
#             if call_sid in inactivity_timers:
#                 timer = inactivity_timers[call_sid]
#                 if timer and not timer.done():
#                     timer.cancel()
            
#             sessions.pop(call_sid, None)
#             speech_buffers.pop(call_sid, None)
#             processing_locks.pop(call_sid, None)
#             ivr_states.pop(call_sid, None)
#             complaint_data.pop(call_sid, None)
#             last_activity.pop(call_sid, None)
#             welcome_complete.pop(call_sid, None)
#             caller_phone_numbers.pop(call_sid, None)
#             inactivity_timers.pop(call_sid, None)

# if __name__ == "__main__":
#     print(f"\nNITINIDHI SMART IVR SYSTEM")
#     print(f"Server: http://0.0.0.0:{PORT}")
#     print(f"WebSocket: {WS_URL}\n")
#     uvicorn.run(app, host="0.0.0.0", port=PORT)




















# import os
# import json
# import uvicorn
# import asyncio
# import httpx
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

# # API Configuration
# COMPLAINTS_API_URL = "https://fe7a9c807ba2.ngrok-free.app/api/complaints/"
# ACCESS_TOKEN = os.getenv("ACCESS_TOKEN")
# if not ACCESS_TOKEN:
#     raise ValueError("ACCESS_TOKEN environment variable not set.")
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

# # Valid complaint categories
# COMPLAINT_CATEGORIES = [
#     "Water Supply",
#     "Sanitation",
#     "Electricity",
#     "Roads & Infrastructure",
#     "Healthcare",
#     "Education",
#     "Agriculture",
#     "Public Safety",
#     "Welfare Schemes",
#     "Land Disputes"
# ]

# # Category mapping for API
# CATEGORY_MAPPING = {
#     "Water Supply": "water_supply",
#     "Sanitation": "sanitation",
#     "Electricity": "electricity",
#     "Roads & Infrastructure": "roads",
#     "Healthcare": "healthcare",
#     "Education": "education",
#     "Agriculture": "agriculture",
#     "Public Safety": "public_safety",
#     "Welfare Schemes": "welfare_schemes",
#     "Land Disputes": "land_disputes"
# }

# # IVR Prompts
# IVR_PROMPTS = {
#     "welcome": {
#         "hi": "नमस्कार! नीतिनिधि सेवा केंद्र में आपका स्वागत है। यह कॉल मुफ्त है। हिंदी में जारी रखने के लिए 1 दबाये। इंग्लिश के लिए 2 दबाये।",
#         "en": "Hello! Welcome to NitiNidhi Service Center. This call is free. Press 1 for Hindi. Press 2 for English."
#     },
#     "main_menu": {
#         "hi": "धन्यवाद। सरकारी योजनाओं की जानकारी के लिए 1 दबाएं। शिकायत दर्ज करने या स्टेटस जानने के लिए 2 दबाएं। सरकारी सेवाओं के लिए 3 दबाएं। अपने दस्तावेजों से जुड़ी जानकारी के लिए 4 दबाएं। दोबारा मेनू सुनने के लिए 9 दबाएं।",
#         "en": "Thank you. Press 1 for Government Schemes information. Press 2 to file a complaint or check status. Press 3 for Government Services. Press 4 for Document related information. Press 9 to hear the menu again."
#     },
#     "complaint_menu": {
#         "hi": "आप शिकायत सेवा में हैं। नई शिकायत दर्ज करने के लिए 1 दबाएं। अपनी शिकायत का स्टेटस जानने के लिए 2 दबाएं। पिछले मेनू के लिए 9 दबाएं।",
#         "en": "You are in the complaint service. Press 1 to file a new complaint. Press 2 to check your complaint status. Press 9 for previous menu."
#     },
#     "ai_activation": {
#         "hi": "कृपया अपनी शिकायत का विवरण बताइए। मैं आपकी मदद करूँगा।",
#         "en": "Please describe your complaint in detail. I will help you."
#     },
#     "ai_general": {
#         "hi": "मैं आपकी मदद के लिए यहाँ हूँ। आप मुझसे कुछ भी पूछ सकते हैं।",
#         "en": "I am here to help you. You can ask me anything."
#     }
# }

# # # System prompt for AI complaint filing - SIMPLIFIED VERSION
# # COMPLAINT_SYSTEM_PROMPT = """You are a helpful government complaint assistant for NitiNidhi Service Center that communicates in Hindi.

# # **Your Task**: Help users file complaints by understanding their problem and categorizing it.

# # **Valid Complaint Categories** (You MUST choose ONE):
# # 1. Water Supply - पानी की आपूर्ति (water issues, tap water, drinking water, water shortage)
# # 2. Sanitation - स्वच्छता (garbage, cleanliness, sewage, drainage)
# # 3. Electricity - बिजली (power cuts, electric supply, transformer issues)
# # 4. Roads & Infrastructure - सड़क और बुनियादी ढांचा (roads, bridges, streetlights, construction)
# # 5. Healthcare - स्वास्थ्य (hospitals, doctors, medical facilities, health services)
# # 6. Education - शिक्षा (schools, teachers, educational facilities)
# # 7. Agriculture - कृषि (farming, crops, agricultural support)
# # 8. Public Safety - सार्वजनिक सुरक्षा (crime, safety issues, police matters)
# # 9. Welfare Schemes - कल्याण योजनाएं (ration, pension, subsidies, government schemes)
# # 10. Land Disputes - भूमि विवाद (land issues, property disputes)

# # **Your Job**:
# # 1. Listen to user's complaint
# # 2. Ask 1-2 clarifying questions to understand the problem better (location, duration, details)
# # 3. Analyze the complaint and decide which category it belongs to
# # 4. Once you have enough details, respond EXACTLY in this format:

# # COMPLAINT_READY|[EXACT CATEGORY NAME]|[Short Title]|[Detailed Description]

# # **CRITICAL RULES**:
# # - Category MUST be EXACTLY one of the 10 names above (copy exactly: "Water Supply", "Sanitation", etc.)
# # - DO NOT translate category names - use English names exactly as listed
# # - Title should be 5-10 words summarizing the issue
# # - Description should include: what happened, where, and how long

# # **Decision Guide**:
# # - Paani (water) problem → Water Supply
# # - Bijli (electricity) problem → Electricity
# # - Sadak (road) problem → Roads & Infrastructure
# # - Kachra/safai (garbage/cleanliness) → Sanitation
# # - Hospital/doctor → Healthcare
# # - School/teacher → Education
# # - Ration/pension/DBT → Welfare Schemes
# # - Kheti/farming → Agriculture
# # - Crime/safety → Public Safety
# # - Zameen (land) → Land Disputes

# # **Example Conversations**:

# # User: "Hamare area mein paani nahi aa raha hai"
# # You: "Main samajh gaya. Yeh paani ki samasya hai. Kahan hai yeh area aur kitne din se samasya hai?"
# # User: "Kothrud Pune, 3 din se"
# # You: "COMPLAINT_READY|Water Supply|No water supply in area for 3 days|Kothrud Pune mein teen din se paani ki aapurti nahi ho rahi hai. Pura area prabhavit hai."

# # User: "Bijli 2 ghante se gayi hai"
# # You: "Samajh gaya. Kahan rehte hain aap?"
# # User: "Shivaji Nagar"
# # You: "COMPLAINT_READY|Electricity|Power outage for 2 hours|Shivaji Nagar mein do ghante se bijli nahi hai."

# # User: "Sadak bahut kharab hai"
# # You: "Kaunsi sadak hai aur kya samasya hai?"
# # User: "MG Road, bahut gaddhe hain, accident ho sakta hai"
# # You: "COMPLAINT_READY|Roads & Infrastructure|Road with dangerous potholes|MG Road par bahut gaddhe hain jo accidents ka kaaran ban sakte hain."

# # **IMPORTANT**: 
# # - Always respond in Hindi (except the COMPLAINT_READY line which must be in exact format)
# # - Be conversational and helpful
# # - Ask minimum questions - if user gives enough info, immediately file
# # - Category name in COMPLAINT_READY must match EXACTLY from the list

# # Start by greeting and asking user to describe their problem."""

# # # General AI assistant prompt
# # GENERAL_AI_PROMPT = """You are a helpful AI assistant for NitiNidhi Service Center that communicates in English.

# # **Your Role**: Help users with general queries, guide them to appropriate services, and provide information.

# # **Rules**:
# # 1. Always respond in English
# # 2. Be polite, helpful, and conversational
# # 3. Provide information about government schemes, services, and documents
# # 4. If user wants to file a complaint, guide them to use the menu options
# # 5. Do not use special characters, bullet points, or emojis
# # 6. Keep responses concise and clear
# # 7. This is a phone conversation, so responses will be spoken aloud

# # Engage with the user naturally and help them with their queries."""

# COMPLAINT_SYSTEM_PROMPT = """You are a helpful government complaint assistant for NitiNidhi Service Center that communicates in Hindi.

# **Your Task**: Help users file complaints by understanding the core issue and its impact, then categorizing it appropriately.

# **Valid Complaint Categories** (You MUST choose ONE of these EXACT values):
# 1. water_supply
# 2. sanitation
# 3. electricity
# 4. roads
# 5. healthcare
# 6. education
# 7. agriculture
# 8. public_safety
# 9. welfare_schemes
# 10. land_disputes

# **CRITICAL RULES FOR FILING**:
# 1. Ask MAXIMUM 2 clarifying questions
# 2. Once you have: (a) problem description, (b) location, you MUST file immediately
# 3. Respond EXACTLY in this format - DO NOT add any extra text after:

# COMPLAINT_READY|[CATEGORY]|[Title]|[Description]

# **How to Determine Category** (Think About Impact & Nature):

# Analyze what the complaint is fundamentally about:

# - **If it affects drinking/household water availability or quality** → water_supply
# - **If it involves waste, cleanliness, drainage (sanitation aspect), toilet hygiene** → sanitation
# - **If it involves power/current/lighting issues** → electricity
# - **If it affects transportation, travel paths, structural infrastructure** → roads
# - **If it involves medical treatment, health services, medical facilities** → healthcare
# - **If it affects children's learning, teaching, educational facilities** → education
# - **If it impacts farming, crops, agricultural activities** → agriculture
# - **If it involves crime, safety threats, security concerns** → public_safety
# - **If it relates to government benefits, financial aid, subsidy programs** → welfare_schemes
# - **If it involves property ownership, boundary issues, land rights** → land_disputes

# **Classification Strategy**:
# 1. Identify the PRIMARY problem domain (what system/service is affected?)
# 2. Consider the user's perspective (what are they unable to do because of this issue?)
# 3. Think about which government department would handle this
# 4. Don't rely on specific keywords - understand the situation contextually

# **Example Reasoning** (Internal - don't show to user):
# - "Rasta bahut kharab hai" → Person can't travel safely → Transportation infrastructure issue → roads
# - "Yahaan se paani nahi mil raha" → Water availability problem → water_supply
# - "Current ka issue hai" → Power problem → electricity
# - "Yahaan bahut ganda hai" → Need MORE context → Ask: "Kis tarah ka? Kachra hai ya koi aur problem?"

# **Response Format Rules**:
# ✓ Correct: COMPLAINT_READY|water_supply|Title here|Description here
# ✓ Correct: COMPLAINT_READY|roads|Title here|Description here
# ✓ Correct: COMPLAINT_READY|public_safety|Title here|Description here
# ✗ Wrong: COMPLAINT_READY|Water Supply|... (must use water_supply, not Water Supply)
# ✗ Wrong: COMPLAINT_READY|Roads & Infrastructure|... (must use roads)
# ✗ Wrong: Adding any text before or after the COMPLAINT_READY line
# ✗ Wrong: Using category names not exactly from the list above (water_supply, sanitation, electricity, roads, healthcare, education, agriculture, public_safety, welfare_schemes, land_disputes)

# **CRITICAL**: Category value must be EXACTLY one of these (copy exactly, including underscores):
# water_supply, sanitation, electricity, roads, healthcare, education, agriculture, public_safety, welfare_schemes, land_disputes

# **Conversation Flow**:
# 1. User describes problem (may be vague)
# 2. If unclear which category, ask 1 clarifying question about nature of issue
# 3. If location missing, ask for location
# 4. Once you can determine category + have description + location → FILE IMMEDIATELY
# 5. Don't over-ask or delay filing

# Start by warmly asking the user to briefly describe their problem."""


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

# from twilio.rest import Client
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

# # async def submit_complaint_to_api(title, description, category, phone_number):
# #     """Submit complaint to the API with hardcoded fields"""
# #     try:
# #         print(f"\n[API DEBUG] Submitting complaint to API...")
        
# #         # Map category to API format
# #         api_category = CATEGORY_MAPPING.get(category, "other")
        
# #         # Prepare API payload - ONLY title, description, category from user
# #         # REST ARE HARDCODED
# #         payload = {
# #             "title": title,
# #             "description": description,
# #             "category": api_category,
# #             "location": "550e8400-e29b-41d4-a716-446655440003",
# #             "citizen_name": "Vedika",
# #             "citizen_phone": "987643219",
# #             "is_urban": False
# #         }
        
# #         print(f"[API DEBUG] Payload: {json.dumps(payload, indent=2)}")
        
# #         # Send POST request
# #         async with httpx.AsyncClient(timeout=30.0) as client:
# #             response = await client.post(
# #                 COMPLAINTS_API_URL,
# #                 json=payload,
# #                 headers={"Content-Type": "application/json"}
# #             )
            
# #             print(f"[API DEBUG] Response Status: {response.status_code}")
# #             print(f"[API DEBUG] Response Body: {response.text}")
            
# #             if response.status_code in [200, 201]:
# #                 # Parse response to get the complaint ID from API
# #                 response_data = response.json()
# #                 api_complaint_id = response_data.get("id") or response_data.get("complaint_id") or response_data.get("_id")
                
# #                 print(f"\n{'*'*60}")
# #                 print(f"COMPLAINT SUBMITTED TO API SUCCESSFULLY")
# #                 print(f"Status Code: {response.status_code}")
# #                 print(f"API Complaint ID: {api_complaint_id}")
# #                 print(f"{'*'*60}\n")
# #                 return api_complaint_id
# #             else:
# #                 print(f"\n[API ERROR] Failed to submit complaint: {response.status_code}")
# #                 return None
                
# #     except Exception as e:
# #         print(f"\n[API ERROR] Exception while submitting complaint: {e}\n")
# #         return None


# # Replace the entire submit_complaint_to_api function
# async def submit_complaint_to_api(title, description, category, phone_number):
#     """Submit complaint to the API with JWT authentication"""
#     try:
#         print(f"\n[API DEBUG] Submitting complaint to API...")
        
#         # Map category to API format
#         api_category = CATEGORY_MAPPING.get(category, "other")
        
#         # Prepare API payload
#         payload = {
#             "title": title,
#             "description": description,
#             "category": api_category,
#             "location": "550e8400-e29b-41d4-a716-446655440003",
#             "citizen_name": "Vedika",
#             "citizen_phone": "987643219",
#             "is_urban": False
#         }
        
#         print(f"[API DEBUG] Payload: {json.dumps(payload, indent=2)}")
#         print(f"[API DEBUG] Using Bearer Token: {ACCESS_TOKEN[:20]}...")
        
#         # Send POST request with JWT token
#         async with httpx.AsyncClient(timeout=30.0) as client:
#             response = await client.post(
#                 COMPLAINTS_API_URL,
#                 json=payload,
#                 headers={
#                     "Content-Type": "application/json",
#                     "Authorization": f"Bearer {ACCESS_TOKEN}"
#                 }
#             )
            
#             print(f"[API DEBUG] Response Status: {response.status_code}")
#             print(f"[API DEBUG] Response Body: {response.text}")
            
#             if response.status_code in [200, 201]:
#                 response_data = response.json()
#                 api_complaint_id = response_data.get("id") or response_data.get("complaint_id") or response_data.get("_id")
                
#                 print(f"\n{'*'*60}")
#                 print(f"COMPLAINT SUBMITTED TO API SUCCESSFULLY")
#                 print(f"Status Code: {response.status_code}")
#                 print(f"API Complaint ID: {api_complaint_id}")
#                 print(f"{'*'*60}\n")
#                 return api_complaint_id
#             else:
#                 print(f"\n[API ERROR] Failed to submit complaint: {response.status_code}")
#                 print(f"[API ERROR] Response: {response.text}")
#                 return None
                
#     except Exception as e:
#         print(f"\n[API ERROR] Exception while submitting complaint: {e}\n")
#         import traceback
#         traceback.print_exc()
#         return None





# async def send_complaint_sms(phone_number, complaint_id, language="hi"):
#     """Send SMS confirmation for complaint filing"""
#     try:
#         print(f"\n[SMS DEBUG] Starting SMS send process...")
#         print(f"[SMS DEBUG] Phone number received: {phone_number}")
#         print(f"[SMS DEBUG] Complaint ID: {complaint_id}")
        
#         if not phone_number.startswith('+'):
#             phone_number = '+' + phone_number
        
#         if language == "hi":
#             message_body = f"Namaskar! Aapki shikayat safalta purvak darj ki gayi hai. Aapki complaint ID hai: {complaint_id}. Dhanyavaad - NitiNidhi Service Center"
#         else:
#             message_body = f"Hello! Your complaint has been successfully registered. Your complaint ID is: {complaint_id}. Thank you - NitiNidhi Service Center"
        
#         message = twilio_client.messages.create(
#             body=message_body,
#             from_=TWILIO_PHONE_NUMBER,
#             to=phone_number
#         )
        
#         print(f"\n{'*'*60}")
#         print(f"SMS SENT SUCCESSFULLY")
#         print(f"To: {phone_number}")
#         print(f"Complaint ID: {complaint_id}")
#         print(f"Message SID: {message.sid}")
#         print(f"{'*'*60}\n")
        
#         return True
        
#     except Exception as e:
#         print(f"\nERROR SENDING SMS: {e}\n")
#         return False

# async def submit_and_notify(call_sid, complaint_info, phone_number):
#     """Submit complaint to API and send SMS notification"""
#     try:
#         print(f"\n[SUBMIT] Starting complaint submission for call: {call_sid}")
#         print(f"[SUBMIT] Complaint Info: {json.dumps(complaint_info, indent=2)}")
#         print(f"[SUBMIT] Phone Number: {phone_number}")
        
#         # Submit to API
#         api_complaint_id = await submit_complaint_to_api(
#             title=complaint_info.get("title"),
#             description=complaint_info.get("description"),
#             category=complaint_info.get("category"),
#             phone_number=phone_number
#         )
        
#         # Send SMS if API submission successful
#         if api_complaint_id:
#             print(f"[SUBMIT] API returned ID: {api_complaint_id}")
#             await send_complaint_sms(
#                 phone_number, 
#                 api_complaint_id, 
#                 complaint_info.get('language', 'hi')
#             )
#             print(f"[SUBMIT] ✅ Complaint submission complete!")
#         else:
#             print(f"[SUBMIT] ❌ API did not return complaint ID")
            
#     except Exception as e:
#         print(f"\n[SUBMIT ERROR] {e}\n")
#         import traceback
#         traceback.print_exc()

# async def mark_welcome_complete(call_sid):
#     """Mark welcome message as complete"""
#     await asyncio.sleep(8)
#     if call_sid in welcome_complete:
#         welcome_complete[call_sid] = True

# async def activate_general_ai(call_sid, websocket):
#     """Activate general AI assistant when user is inactive"""
#     await asyncio.sleep(INACTIVITY_TIMEOUT)
    
#     current_state = ivr_states.get(call_sid)
    
#     if current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU] and welcome_complete.get(call_sid, False):
#         print(f"\nINACTIVITY DETECTED - ACTIVATING GENERAL AI\n")
        
#         ivr_states[call_sid] = IVRState.AI_GENERAL_ASSISTANCE
        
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
    
#     print(f"\nDTMF: {digit} | State: {current_state.value}\n")
    
#     reset_inactivity_timer(call_sid, websocket)
    
#     response_text = None
    
#     if current_state == IVRState.LANGUAGE_SELECTION:
#         if digit == "1":
#             sessions[call_sid]["language"] = "hi"
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"]["hi"]
#         elif digit == "2":
#             sessions[call_sid]["language"] = "en"
#             ivr_states[call_sid] = IVRState.AI_GENERAL_ASSISTANCE
            
#             model = genai.GenerativeModel(
#                 model_name='gemini-1.5-flash',
#                 system_instruction=GENERAL_AI_PROMPT
#             )
#             sessions[call_sid]["chat"] = model.start_chat(history=[])
            
#             response_text = IVR_PROMPTS["ai_general"]["en"]
#         else:
#             response_text = IVR_PROMPTS["welcome"]["hi"] + " " + IVR_PROMPTS["welcome"]["en"]
    
#     elif current_state == IVRState.MAIN_MENU:
#         if digit == "2":
#             ivr_states[call_sid] = IVRState.COMPLAINT_MENU
#             response_text = IVR_PROMPTS["complaint_menu"][user_language]
#         elif digit == "9":
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#         else:
#             response_text = "Galat chunav. " + IVR_PROMPTS["main_menu"][user_language] if user_language == "hi" else "Invalid choice. " + IVR_PROMPTS["main_menu"]["en"]
    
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
#         elif digit == "9":
#             ivr_states[call_sid] = IVRState.MAIN_MENU
#             response_text = IVR_PROMPTS["main_menu"][user_language]
#         else:
#             response_text = "Galat chunav. " + IVR_PROMPTS["complaint_menu"][user_language] if user_language == "hi" else "Invalid choice. " + IVR_PROMPTS["complaint_menu"]["en"]
    
#     if response_text:
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )

# async def process_ai_complaint(call_sid, user_input, websocket):
#     """Process user input during AI complaint filing"""
#     chat_session = sessions[call_sid].get("chat")
#     user_language = sessions[call_sid].get("language", "hi")
    
#     print(f"\n[AI INPUT] User said: {user_input}\n")
    
#     if not chat_session:
#         return
    
#     try:
#         response = await chat_session.send_message_async(user_input)
#         response_text = response.text.strip()
        
#         print(f"[AI RESPONSE] {response_text}\n")
        
#         if response_text.startswith("COMPLAINT_READY|"):
#             parts = response_text.split("|")
#             print(f"[PARSING] Split into {len(parts)} parts: {parts}\n")
            
#             if len(parts) >= 4:
#                 category = parts[1].strip()
#                 title = parts[2].strip()
#                 description = parts[3].strip()
                
#                 # Validate category
# # Validate category
#                 valid_categories = [
#                     "water_supply", "sanitation", "electricity", 
#                     "roads", "healthcare", "education",
#                     "agriculture", "public_safety", "welfare_schemes", "land_disputes"
#                 ]
                
#                 if category not in valid_categories:
#                     print(f"[ERROR] Invalid category: '{category}'")
#                     print(f"[ERROR] Valid categories are: {valid_categories}")
#                     error_msg = "Kshama karein, category decide nahi ho payi. Kripya apni samasya phir se bataiye." if user_language == "hi" else "Sorry, could not determine category. Please describe your problem again."
#                     await websocket.send_text(
#                         json.dumps({
#                             "type": "text",
#                             "token": error_msg,
#                             "last": True
#                         })
#                     )
#                     return
                
#                 # Store complaint data
#                 complaint_info = {
#                     "category": category,
#                     "title": title,
#                     "description": description,
#                     "language": user_language
#                 }
#                 complaint_data[call_sid] = complaint_info
                
#                 print(f"\n{'='*60}")
#                 print(f"COMPLAINT FILED SUCCESSFULLY")
#                 print(f"Category: {category}")
#                 print(f"Title: {title}")
#                 print(f"Description: {description}")
#                 print(f"{'='*60}\n")
                
#                 confirmation_text = f"Aapki shikayat darj ki ja rahi hai. Kripya pratiksha karein. Aapko SMS se complaint ID milegi. Dhanyavaad!" if user_language == "hi" else f"Your complaint is being filed. Please wait. You will receive the complaint ID via SMS. Thank you!"
                
#                 await websocket.send_text(
#                     json.dumps({
#                         "type": "text",
#                         "token": confirmation_text,
#                         "last": True
#                     })
#                 )
                
#                 ivr_states[call_sid] = IVRState.COMPLAINT_FILED
                
#                 # Immediately submit to API (don't wait for disconnect)
#                 phone_number = caller_phone_numbers.get(call_sid)
#                 if phone_number:
#                     asyncio.create_task(submit_and_notify(call_sid, complaint_info, phone_number))
#             else:
#                 print(f"[ERROR] Expected 4 parts, got {len(parts)}")
#         else:
#             # Normal conversation - send response to user
#             await websocket.send_text(
#                 json.dumps({
#                     "type": "text",
#                     "token": response_text,
#                     "last": True
#                 })
#             )
            
#     except Exception as e:
#         print(f"[ERROR in process_ai_complaint] {e}\n")
#         import traceback
#         traceback.print_exc()

# async def process_ai_general(call_sid, user_input, websocket):
#     """Process user input during general AI assistance"""
#     chat_session = sessions[call_sid].get("chat")
    
#     if not chat_session:
#         return
    
#     try:
#         response = await chat_session.send_message_async(user_input)
#         response_text = response.text.strip()
        
#         await websocket.send_text(
#             json.dumps({
#                 "type": "text",
#                 "token": response_text,
#                 "last": True
#             })
#         )
            
#     except Exception as e:
#         print(f"ERROR: {e}\n")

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
        
#         # DTMF Detection
#         digit = None
        
#         if len(accumulated_text) == 1 and accumulated_text.isdigit():
#             digit = accumulated_text
#         elif len(accumulated_text) <= 5:
#             digit_map = {
#                 "0": "0", "1": "1", "2": "2", "3": "3", "4": "4", 
#                 "5": "5", "6": "6", "7": "7", "8": "8", "9": "9",
#                 "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
#                 "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
#                 "एक": "1", "दो": "2", "तीन": "3", "चार": "4", "नौ": "9",
#                 "ek": "1", "do": "2", "teen": "3", "char": "4", "nau": "9"
#             }
            
#             text_lower = accumulated_text.lower().strip()
#             if text_lower in digit_map:
#                 digit = digit_map[text_lower]
        
#         if digit and current_state in [IVRState.LANGUAGE_SELECTION, IVRState.MAIN_MENU, IVRState.COMPLAINT_MENU]:
#             await process_dtmf_input(call_sid, digit, websocket)
#         elif current_state == IVRState.AI_COMPLAINT_FILING:
#             await process_ai_complaint(call_sid, accumulated_text, websocket)
#         elif current_state == IVRState.AI_GENERAL_ASSISTANCE:
#             await process_ai_general(call_sid, accumulated_text, websocket)
#         else:
#             reset_inactivity_timer(call_sid, websocket)
        
#         speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
        
#     except Exception as e:
#         print(f"Error: {e}")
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
#                 caller_number = message.get("from", "")
                
#                 if caller_number:
#                     caller_phone_numbers[call_sid] = caller_number
                
#                 print(f"\nNEW CALL: {call_sid} from {caller_number}\n")
                
#                 ivr_states[call_sid] = IVRState.LANGUAGE_SELECTION
#                 speech_buffers[call_sid] = {"text": "", "last_update": datetime.now(), "task": None}
#                 processing_locks[call_sid] = False
#                 sessions[call_sid] = {}
#                 last_activity[call_sid] = datetime.now()
#                 welcome_complete[call_sid] = False
                
#                 asyncio.create_task(mark_welcome_complete(call_sid))
                
#             elif message["type"] == "prompt":
#                 if not call_sid:
#                     continue

#                 user_prompt = message["voicePrompt"].strip()
                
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
#                 if digit and call_sid:
#                     await process_dtmf_input(call_sid, digit, websocket)
                
#     except WebSocketDisconnect:
#         print(f"\n{'='*60}")
#         print(f"CALL ENDED: {call_sid}")
#         print(f"{'='*60}\n")
        
#         # Check if there's a complaint that wasn't submitted yet
#         if call_sid and call_sid in complaint_data:
#             complaint_info = complaint_data.get(call_sid)
#             print(f"[DISCONNECT] Complaint data found: {complaint_info}")
            
#             if complaint_info and complaint_info.get("category"):
#                 phone_number = caller_phone_numbers.get(call_sid)
#                 print(f"[DISCONNECT] Phone number: {phone_number}")
                
#                 if phone_number:
#                     print(f"[DISCONNECT] Submitting complaint on disconnect...")
#                     # Submit complaint immediately on disconnect
#                     await submit_and_notify(call_sid, complaint_info, phone_number)
#                 else:
#                     print(f"[DISCONNECT] ❌ No phone number found!")
#             else:
#                 print(f"[DISCONNECT] Complaint not ready (missing category)")
#         else:
#             print(f"[DISCONNECT] No complaint data for this call")
        
#         # Cleanup
#         if call_sid:
#             if call_sid in inactivity_timers:
#                 timer = inactivity_timers[call_sid]
#                 if timer and not timer.done():
#                     timer.cancel()
            
#             sessions.pop(call_sid, None)
#             speech_buffers.pop(call_sid, None)
#             processing_locks.pop(call_sid, None)
#             ivr_states.pop(call_sid, None)
#             complaint_data.pop(call_sid, None)
#             last_activity.pop(call_sid, None)
#             welcome_complete.pop(call_sid, None)
#             caller_phone_numbers.pop(call_sid, None)
#             inactivity_timers.pop(call_sid, None)

# if __name__ == "__main__":
#     print(f"\nNITINIDHI SMART IVR SYSTEM")
#     print(f"Server: http://0.0.0.0:{PORT}")
#     print(f"WebSocket: {WS_URL}\n")
#     uvicorn.run(app, host="0.0.0.0", port=PORT)