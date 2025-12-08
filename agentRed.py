import streamlit as st
import google.generativeai as genai
from PIL import Image, ImageDraw, ImageFont
import json
import datetime
import io
import os
import uuid
from streamlit_calendar import calendar

# --- 1. CONFIGURATION & CSS ---
st.set_page_config(page_title="Modern Task Manager", page_icon="📆", layout="wide")

st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
    
    html, body, [class*="css"] {
        font-family: 'Inter', sans-serif;
        background-color: #F8F9FC;
        color: #1F2937;
    }
    
    /* Hide Default Sidebar */
    [data-testid="stSidebar"] { display: none; }

    /* --- TOP SECTION GRID --- */
    /* We style the buttons in the top section to look like Cards */
    div[data-testid="column"] button {
        background-color: white;
        border: 1px solid #E5E7EB;
        border-left: 5px solid #6366F1; /* Default accent */
        border-radius: 12px;
        padding: 15px;
        box-shadow: 0 2px 4px rgba(0,0,0,0.05);
        text-align: left;
        height: auto;
        min-height: 100px;
        transition: transform 0.2s;
        width: 100%;
    }
    div[data-testid="column"] button:hover {
        transform: translateY(-2px);
        box-shadow: 0 8px 15px rgba(0,0,0,0.1);
        border-color: #6366F1;
    }
    div[data-testid="column"] button p {
        font-size: 14px;
        color: #1F2937;
    }

    /* --- "JUST CHILL" CARD --- */
    .chill-card {
        width: 100%;
        background: linear-gradient(135deg, #a8edea 0%, #fed6e3 100%);
        border-radius: 20px;
        padding: 40px;
        text-align: center;
        color: #4A5568;
        box-shadow: 0 4px 15px rgba(0,0,0,0.05);
    }
    .chill-emoji { font-size: 40px; margin-bottom: 10px; display: block; }
    .chill-text { font-size: 24px; font-weight: 700; color: #2D3748; }

    /* --- CALENDAR --- */
    #calendar { background: white; border-radius: 20px; padding: 20px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); margin-bottom: 50px; }
    .fc-event-title, .fc-event-time { display: none; }
    .fc-daygrid-event { height: 10px !important; width: 10px !important; border-radius: 50% !important; margin: 2px auto !important; cursor: pointer; }
    .fc-daygrid-day-frame { min-height: 80px !important; cursor: pointer; }
    
    /* Custom Button Styling */
    .stButton>button {
        border-radius: 12px;
        font-weight: 600;
        min-height: 45px;
    }
</style>
""", unsafe_allow_html=True)

# --- 2. DATA PERSISTENCE ---
DB_FILE = "events.json"

def load_data():
    if os.path.exists(DB_FILE):
        with open(DB_FILE, "r") as f:
            try: return json.load(f)
            except: return []
    return []

def save_data(events):
    with open(DB_FILE, "w") as f: json.dump(events, f)

# Initialize State
if "events" not in st.session_state: st.session_state.events = load_data()
if "selected_date" not in st.session_state: st.session_state.selected_date = datetime.date.today().isoformat()
# Ensure every event has an ID (migration for old data)
for e in st.session_state.events:
    if "id" not in e: e["id"] = str(uuid.uuid4())

# API Key
if "api_key" not in st.session_state:
    st.session_state.api_key = st.secrets.get("GOOGLE_API_KEY", "")

# --- 3. HELPER FUNCTIONS ---

def delete_task_callback(event_id):
    """Callback to delete task securely before rerun"""
    st.session_state.events = [e for e in st.session_state.events if e.get("id") != event_id]
    save_data(st.session_state.events)
    st.toast("Task Deleted!")

def check_conflict(new_start, new_end, current_events):
    ns = datetime.datetime.fromisoformat(new_start)
    ne = datetime.datetime.fromisoformat(new_end)
    for event in current_events:
        es = datetime.datetime.fromisoformat(event['start'])
        ee = datetime.datetime.fromisoformat(event['end'])
        # Overlap Logic
        if ns < ee and ne > es:
            return f"⚠️ Conflict with: {event['title']}"
    return None

def get_schedule_from_ai(image_data, key):
    try:
        genai.configure(api_key=key)
        model = genai.GenerativeModel("gemini-2.5-flash") 
        prompt = "Analyze this schedule image. Extract class name, day, start time (24h), and end time (24h). Return ONLY valid JSON list. Example: [{'title': 'Math', 'day': 'Monday', 'start': '10:00', 'end': '11:30'}]"
        response = model.generate_content([prompt, image_data])
        text = response.text.replace("```json", "").replace("```", "").strip()
        return json.loads(text)
    except Exception as e:
        st.error(f"AI Error: {e}")
        return []

def add_recurring_classes(class_data):
    new_events = []
    today = datetime.date.today()
    days_map = {"Monday": 0, "Tuesday": 1, "Wednesday": 2, "Thursday": 3, "Friday": 4, "Saturday": 5, "Sunday": 6}
    colors = ["#6366F1", "#EC4899", "#10B981", "#F59E0B"]
    for week in range(4):
        for i, item in enumerate(class_data):
            try:
                target_day_num = days_map.get(item['day'])
                if target_day_num is None: continue
                current_week_start = today + datetime.timedelta(weeks=week) - datetime.timedelta(days=today.weekday())
                class_date = current_week_start + datetime.timedelta(days=target_day_num)
                color = colors[i % len(colors)]
                new_events.append({
                    "id": str(uuid.uuid4()),
                    "title": item['title'],
                    "start": f"{class_date}T{item['start']}:00",
                    "end": f"{class_date}T{item['end']}:00",
                    "color": color, 
                    "extendedProps": {"description": item.get('description', 'AI Generated'), "color": color}
                })
            except: pass
    return new_events

def generate_daily_image(events, target_date_str):
    W, H = 600, 800
    img = Image.new('RGB', (W, H), color='#FFFFFF')
    draw = ImageDraw.Draw(img)
    try:
        font_header = ImageFont.truetype("arial.ttf", 40)
        font_title = ImageFont.truetype("arial.ttf", 28)
        font_time = ImageFont.truetype("arial.ttf", 18)
    except:
        font_header = ImageFont.load_default()
        font_title = ImageFont.load_default()
        font_time = ImageFont.load_default()
    draw.rectangle([0, 0, W, 120], fill="#F8F9FC")
    date_obj = datetime.date.fromisoformat(target_date_str)
    draw.text((40, 40), date_obj.strftime("%A, %b %d"), fill='#1F2937', font=font_header)
    todays_events = [e for e in events if e['start'].split('T')[0] == target_date_str]
    todays_events.sort(key=lambda x: x['start'])
    y = 150
    if not todays_events: draw.text((40, y), "No tasks today! Just chill.", fill="#64748B", font=font_title)
    for event in todays_events:
        color = event.get('extendedProps', {}).get('color', '#6366F1')
        start = event['start'].split('T')[1][:5]
        end = event['end'].split('T')[1][:5]
        draw.rectangle([40, y, W-40, y+100], fill="#FFFFFF", outline="#E5E7EB", width=2)
        draw.rectangle([40, y, 50, y+100], fill=color)
        draw.text((65, y+15), f"{start} - {end}", fill="#64748B", font=font_time)
        draw.text((65, y+45), event['title'], fill="#1F2937", font=font_title)
        y += 120
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

# --- 4. DIALOGS (MODALS) ---

@st.dialog("📤 Upload Schedule")
def open_upload_modal():
    if not st.session_state.api_key:
        st.session_state.api_key = st.text_input("Gemini API Key", type="password")
    uploaded_file = st.file_uploader("Select Image", type=["png", "jpg"])
    if st.button("✨ Generate Calendar"):
        if not st.session_state.api_key or not uploaded_file:
            st.error("Missing Info")
        else:
            with st.spinner("Processing..."):
                img = Image.open(uploaded_file)
                data = get_schedule_from_ai(img, st.session_state.api_key)
                if data:
                    new_events = add_recurring_classes(data)
                    st.session_state.events.extend(new_events)
                    save_data(st.session_state.events)
                    st.success("Events Added!")
                    st.rerun()

@st.dialog("➕ Add New Task")
def open_add_task_modal():
    t_title = st.text_input("Task Title")
    t_desc = st.text_area("Description")
    col_d1, col_d2 = st.columns(2)
    with col_d1: t_date = st.date_input("Date", value=datetime.date.fromisoformat(st.session_state.selected_date))
    with col_d2: t_start = st.time_input("Start Time", value=datetime.time(9, 0))
    t_duration = st.number_input("Duration (hours)", min_value=0.5, value=1.0, step=0.5)
    
    if st.button("Save Task"):
        start_dt = datetime.datetime.combine(t_date, t_start)
        end_dt = start_dt + datetime.timedelta(hours=t_duration)
        conflict = check_conflict(start_dt.isoformat(), end_dt.isoformat(), st.session_state.events)
        
        if conflict:
            st.warning(conflict)
            st.caption("Click 'Save Task' again to force add.")
        
        # We allow adding even if conflict (User choice)
        new_event = {
            "id": str(uuid.uuid4()),
            "title": t_title,
            "start": start_dt.isoformat(),
            "end": end_dt.isoformat(),
            "color": "#10B981",
            "extendedProps": {"description": t_desc, "color": "#10B981"}
        }
        st.session_state.events.append(new_event)
        save_data(st.session_state.events)
        st.session_state.selected_date = str(t_date)
        st.rerun()

@st.dialog("🗑️ Manage Task")
def open_task_details(event_data):
    st.subheader(f"📌 {event_data['title']}")
    try:
        s_dt = datetime.datetime.fromisoformat(event_data['start'])
        st.write(f"**Time:** {s_dt.strftime('%I:%M %p')}")
    except: pass
    
    desc = event_data.get("extendedProps", {}).get("description", "No details")
    st.info(f"Note: {desc}")
    
    # THE FIX: Use on_click callback so deletion happens BEFORE rerun
    st.button("🗑️ Delete Task", type="primary", on_click=delete_task_callback, args=(event_data['id'],))

# --- 5. MAIN UI ---

# A. Header
try: current_view_date = datetime.date.fromisoformat(st.session_state.selected_date)
except: current_view_date = datetime.date.today()

c1, c2, c3 = st.columns([2, 1, 1])
with c1: st.markdown(f"### 📅 {current_view_date.strftime('%A, %b %d')}")
with c2: 
    if st.button("⬅️ Today"):
        st.session_state.selected_date = datetime.date.today().isoformat()
        st.rerun()
with c3:
    if st.session_state.events:
        img_data = generate_daily_image(st.session_state.events, st.session_state.selected_date)
        st.download_button("⬇️ Image", data=img_data, file_name=f"schedule.png", mime="image/png")

# B. Top Section: Clickable Buttons (Instead of HTML Slider)
days_events = [e for e in st.session_state.events if e['start'].split('T')[0] == st.session_state.selected_date]
days_events.sort(key=lambda x: x['start'])

if not days_events:
    st.markdown("""<div class="chill-card"><span class="chill-emoji">😎</span><div class="chill-text">No tasks! Just chill.</div></div>""", unsafe_allow_html=True)
else:
    # Use Columns to make "Cards" Clickable
    # We display up to 4 per row, then wrap
    cols = st.columns(4)
    for i, event in enumerate(days_events):
        start_t = event['start'].split('T')[1][:5]
        col_idx = i % 4
        # We format the button text to look like a card content
        label = f"{start_t}\n{event['title']}"
        with cols[col_idx]:
            # This button acts as the clickable card
            if st.button(label, key=f"card_{event['id']}", use_container_width=True):
                open_task_details(event)

st.write("---")

# C. Floating Action Buttons (Top of Calendar)
col_btn1, col_btn2 = st.columns([1, 1])
with col_btn1:
    if st.button("📤 Upload Schedule", use_container_width=True):
        open_upload_modal()
with col_btn2:
    if st.button("➕ Add Task", type="primary", use_container_width=True):
        open_add_task_modal()

# D. Calendar
calendar_options = {
    "headerToolbar": {"left": "prev,next", "center": "title", "right": "today"},
    "initialView": "dayGridMonth",
    "height": 500,
    "selectable": True,
    "dateClick": True, 
    "initialDate": st.session_state.selected_date
}

calendar_state = calendar(
    events=st.session_state.events, 
    options=calendar_options, 
    callbacks=['dateClick', 'eventClick', 'select'],
    key="main_calendar"
)

# Interactions
if calendar_state.get("dateClick"):
    clicked = calendar_state["dateClick"]["date"].split("T")[0]
    if clicked != st.session_state.selected_date:
        st.session_state.selected_date = clicked
        st.rerun()

if calendar_state.get("select"):
    # Fix for empty day clicking sometimes registering as select
    clicked = calendar_state["select"]["start"].split("T")[0]
    if clicked != st.session_state.selected_date:
        st.session_state.selected_date = clicked
        st.rerun()

if calendar_state.get("eventClick"):
    event_payload = calendar_state["eventClick"]["event"]
    # We need to find the full event data including ID
    full_event = next((e for e in st.session_state.events if e.get("id") == event_payload.get("id")), None)
    
    # Fallback matching if ID missing (legacy data)
    if not full_event:
        full_event = next((e for e in st.session_state.events if e['title'] == event_payload['title'] and e['start'] == event_payload['start']), None)
        
    if full_event:
        open_task_details(full_event)


