from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from llama_cpp import Llama
import sqlite3
import json
import difflib

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

llm = Llama(
    model_path="models/qwen2.5.gguf",
    n_ctx=4096,
    verbose=False
)

DB_PATH = "hotel.db"

# ---- Simple in-memory session state (single-user demo) ----
session_state = {
    "last_room_number": None,
    "last_room_type": None,
    "last_guest_name": None,
}


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def fuzzy_match_room(room_number: str, valid_rooms: list):
    if not room_number:
        return room_number
    room_number = str(room_number).upper().replace(" ", "")
    if room_number in valid_rooms:
        return room_number
    matches = difflib.get_close_matches(room_number, valid_rooms, n=1, cutoff=0.4)
    if matches:
        return matches[0]
    digits = ''.join(filter(str.isdigit, room_number))
    for r in valid_rooms:
        if digits and digits in r:
            return r
    return room_number


# ---- Tool functions ----
def check_availability(room_type: str = None):
    conn = get_db()
    cur = conn.cursor()
    if room_type:
        cur.execute("SELECT * FROM rooms WHERE available = 1 AND type = ?", (room_type,))
    else:
        cur.execute("SELECT * FROM rooms WHERE available = 1")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def book_room(room_number: str, guest_name: str):
    conn = get_db()
    cur = conn.cursor()
    room_number = fuzzy_match_room(room_number, get_room_numbers())
    cur.execute("SELECT * FROM rooms WHERE room_number = ?", (room_number,))
    room = cur.fetchone()

    if not room:
        conn.close()
        return {"error": "Room does not exist"}
    if room["available"] == 0:
        conn.close()
        return {"error": "Room not available"}

    cur.execute("UPDATE rooms SET available = 0 WHERE room_number = ?", (room_number,))
    cur.execute("""
        CREATE TABLE IF NOT EXISTS guest_bookings (
            room_number TEXT,
            guest_name TEXT
        )
    """)
    cur.execute("INSERT INTO guest_bookings (room_number, guest_name) VALUES (?, ?)", (room_number, guest_name))
    conn.commit()
    conn.close()
    return {"success": True, "room": room_number, "guest": guest_name}


def cancel_booking(room_number: str):
    conn = get_db()
    cur = conn.cursor()
    room_number = fuzzy_match_room(room_number, get_room_numbers())
    cur.execute("SELECT * FROM rooms WHERE room_number = ?", (room_number,))
    room = cur.fetchone()

    if not room:
        conn.close()
        return {"error": "Room does not exist"}
    if room["available"] == 1:
        conn.close()
        return {"error": "This room is not currently booked"}

    cur.execute("UPDATE rooms SET available = 1 WHERE room_number = ?", (room_number,))
    cur.execute("DELETE FROM guest_bookings WHERE room_number = ?", (room_number,))
    conn.commit()
    conn.close()
    return {"success": True, "room": room_number, "status": "cancelled"}


room_service_orders = []

def order_room_service(room_number: str, item: str):
    room_number = fuzzy_match_room(room_number, get_room_numbers())
    order = {"room_number": room_number, "item": item, "status": "preparing"}
    room_service_orders.append(order)
    return order


HOTEL_INFO = {
    "checkin": "2:00 PM",
    "checkout": "11:00 AM",
    "wifi": "Network: HotelGuest, Password: welcome123",
    "breakfast": "7:00 AM to 10:30 AM in the main restaurant",
    "pool_hours": "6:00 AM to 9:00 PM"
}

def get_hotel_info(topic: str):
    return HOTEL_INFO.get(topic.lower(), "Sorry, I don't have information on that.")


def get_room_types():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT type FROM rooms")
    types = [r["type"] for r in cur.fetchall()]
    conn.close()
    return types


def get_room_numbers():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT room_number FROM rooms")
    nums = [r["room_number"] for r in cur.fetchall()]
    conn.close()
    return nums


def get_room_price(room_type: str = None):
    conn = get_db()
    cur = conn.cursor()
    if room_type:
        cur.execute("SELECT DISTINCT type, price FROM rooms WHERE type = ?", (room_type,))
    else:
        cur.execute("SELECT DISTINCT type, price FROM rooms")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


# ---- Multi-language response templates ----
TEMPLATES = {
    "English": {
        "price": "The {type} type room costs ₹{price} per night.",
        "no_price": "Sorry, I don't have pricing for that room type.",
        "availability": "Yes, room {room} of type {type} is available at ₹{price} per night.",
        "no_availability": "Sorry, no rooms of that type are available right now.",
        "booked": "Great, room {room} has been booked for {guest}.",
        "book_error": "Sorry, I couldn't book that room: {error}",
        "cancelled": "Booking for room {room} has been cancelled.",
        "cancel_error": "Sorry: {error}",
        "order_placed": "Your order for {item} has been placed for room {room}. It's being prepared.",
        "need_room": "Sure, which room would you like to book?",
        "need_name": "What name should I book it under?",
        "not_understood": "Sorry, I didn't understand that. Could you say it differently?",
        "greeting": "Hello! How can I help you with your stay today?",
    },
    "Hindi": {
        "price": "{type} प्रकार के कमरे की कीमत ₹{price} प्रति रात है।",
        "no_price": "क्षमा करें, इस प्रकार के कमरे की कीमत उपलब्ध नहीं है।",
        "availability": "जी हाँ, {type} प्रकार का कमरा {room} ₹{price} प्रति रात उपलब्ध है।",
        "no_availability": "क्षमा करें, अभी इस प्रकार का कोई कमरा उपलब्ध नहीं है।",
        "booked": "बढ़िया, कमरा {room} {guest} के लिए बुक कर दिया गया है।",
        "book_error": "क्षमा करें, बुकिंग नहीं हो सकी: {error}",
        "cancelled": "कमरा {room} की बुकिंग रद्द कर दी गई है।",
        "cancel_error": "क्षमा करें: {error}",
        "order_placed": "{room} कमरे के लिए {item} का ऑर्डर दे दिया गया है। यह तैयार किया जा रहा है।",
        "need_room": "ठीक है, आप कौन सा कमरा बुक करना चाहेंगे?",
        "need_name": "किस नाम से बुक करूं?",
        "not_understood": "क्षमा करें, मुझे समझ नहीं आया। कृपया दोबारा बताएं।",
        "greeting": "नमस्ते! आज मैं आपकी कैसे मदद कर सकता हूँ?",
    },
    "Tamil": {
        "price": "{type} வகை அறையின் விலை ஒரு இரவுக்கு ₹{price}.",
        "no_price": "மன்னிக்கவும், இந்த வகை அறைக்கான விலை கிடைக்கவில்லை.",
        "availability": "ஆம், {type} வகை அறை {room} ஒரு இரவுக்கு ₹{price}க்கு கிடைக்கிறது.",
        "no_availability": "மன்னிக்கவும், இப்போது இந்த வகை அறைகள் எதுவும் இல்லை.",
        "booked": "சிறப்பு, அறை {room} {guest} பெயரில் பதிவு செய்யப்பட்டது.",
        "book_error": "மன்னிக்கவும், பதிவு செய்ய முடியவில்லை: {error}",
        "cancelled": "அறை {room} பதிவு ரத்து செய்யப்பட்டது.",
        "cancel_error": "மன்னிக்கவும்: {error}",
        "order_placed": "{room} அறைக்கு {item} ஆர்டர் செய்யப்பட்டது. தயார் செய்யப்படுகிறது.",
        "need_room": "சரி, எந்த அறையை பதிவு செய்ய விரும்புகிறீர்கள்?",
        "need_name": "எந்த பெயரில் பதிவு செய்யவேண்டும்?",
        "not_understood": "மன்னிக்கவும், எனக்கு புரியவில்லை. மீண்டும் சொல்ல முடியுமா?",
        "greeting": "வணக்கம்! இன்று நான் உங்களுக்கு எப்படி உதவலாம்?",
    },
}


# ---- System prompt ----
SYSTEM_PROMPT = """You are a hotel assistant that ONLY responds with JSON. Never write explanations, sentences, or any text in Tamil/Hindi/English besides the JSON. ALWAYS output exactly one JSON object and nothing else.

Available room types: {room_types}
Available room numbers: {room_numbers}

Context: The last room shown/discussed with the guest was: {last_room}

Rules:
- Check availability: {{"action": "check_availability", "room_type": "TYPE or null"}}
- Check price: {{"action": "check_price", "room_type": "TYPE or null"}}
- Book a room: {{"action": "book_room", "room_number": "ROOM_NUMBER or null if not specified", "guest_name": "name or null if not specified"}}
- Cancel a booking: {{"action": "cancel_booking", "room_number": "ROOM_NUMBER"}}
- Order room service: {{"action": "room_service", "room_number": "ROOM_NUMBER", "item": "item name"}}
- Hotel info (checkin, checkout, wifi, breakfast, pool_hours): {{"action": "hotel_info", "topic": "checkin"}}
- Greeting (hello, hi, etc.): {{"action": "greeting"}}
- If you cannot confidently match the request to any action above: {{"action": "unclear"}}

Important rules:
- If the guest mentions a room number similar to one in "Available room numbers" (e.g. "100" might mean "A100"), use the closest match.
- If the guest says something like "book it", "book that one", "adha book pannu", "उसे बुक करो" (referring to a previously discussed room) without naming a room, use the room from Context as room_number, and set guest_name to null if not given.
- The guest may speak in English, Hindi, or Tamil. Understand intent regardless of language. Output field VALUES in English (e.g. room types as single letters like "B", room numbers like "A100").
- NEVER write Tamil, Hindi, or English sentences in your response. ONLY the JSON object.

Examples:
User: "What time is checkout?"
{{"action": "hotel_info", "topic": "checkout"}}

User: "How much does a Double room cost?"
{{"action": "check_price", "room_type": "B"}}

User: "Book it for Sarah" (Context last_room = A200)
{{"action": "book_room", "room_number": "A200", "guest_name": "Sarah"}}

User: "adha book pannu" (Context last_room = A200)
{{"action": "book_room", "room_number": "A200", "guest_name": null}}

User: "Hello"
{{"action": "greeting"}}

User: "asdkjfh random words"
{{"action": "unclear"}}

Output ONLY the JSON object. No extra text before or after."""


class ChatRequest(BaseModel):
    message: str
    language: str = "English"


@app.post("/chat")
def chat(req: ChatRequest):
    room_types = get_room_types()
    room_numbers = get_room_numbers()
    last_room = session_state["last_room_number"] or "none"

    prompt = SYSTEM_PROMPT.format(
        room_types=json.dumps(room_types),
        room_numbers=json.dumps(room_numbers),
        last_room=last_room
    )

    response = llm.create_chat_completion(
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": req.message}
        ],
        temperature=0.2
    )

    raw = response["choices"][0]["message"]["content"].strip()

    try:
        action = json.loads(raw)
    except json.JSONDecodeError:
        action = {"action": "unclear"}

    lang = req.language
    t = TEMPLATES.get(lang, TEMPLATES["English"])

    act = action.get("action")

    if act == "check_availability":
        result = check_availability(action.get("room_type"))
        if not result:
            return {"reply": t["no_availability"]}
        r = result[0]
        session_state["last_room_number"] = r["room_number"]
        session_state["last_room_type"] = r["type"]
        return {"reply": t["availability"].format(room=r["room_number"], type=r["type"], price=r["price"])}

    elif act == "check_price":
        result = get_room_price(action.get("room_type"))
        if not result:
            return {"reply": t["no_price"]}
        r = result[0]
        return {"reply": t["price"].format(type=r["type"], price=r["price"])}

    elif act == "book_room":
        room_number = action.get("room_number")
        guest_name = action.get("guest_name")

        if not room_number:
            return {"reply": t["need_room"]}
        if not guest_name:
            session_state["last_room_number"] = room_number
            return {"reply": t["need_name"]}

        result = book_room(room_number, guest_name)
        if "error" in result:
            return {"reply": t["book_error"].format(error=result["error"])}
        session_state["last_room_number"] = None
        return {"reply": t["booked"].format(room=result["room"], guest=result["guest"])}

    elif act == "cancel_booking":
        result = cancel_booking(action.get("room_number"))
        if "error" in result:
            return {"reply": t["cancel_error"].format(error=result["error"])}
        return {"reply": t["cancelled"].format(room=result["room"])}

    elif act == "room_service":
        result = order_room_service(action.get("room_number"), action.get("item"))
        return {"reply": t["order_placed"].format(room=result["room_number"], item=result["item"])}

    elif act == "hotel_info":
        result = get_hotel_info(action.get("topic", ""))
        return {"reply": result}

    elif act == "greeting":
        return {"reply": t["greeting"]}

    else:
        return {"reply": t["not_understood"]}


@app.get("/")
def root():
    return {"status": "Hotel agent running with SQLite"}


@app.get("/rooms")
def list_rooms():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT * FROM rooms")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows