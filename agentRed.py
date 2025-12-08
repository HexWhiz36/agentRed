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
st.set_page_config(page_title="Task Manager", page_icon="📆", layout="wide")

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

    /* --- HORIZONTAL SLIDER (Original) --- */
    .slider-container {
        display: flex;
        flex-direction: row;
        overflow-x: auto;
        gap: 20px;
        padding: 10px 5px 20px 5px;
        margin-bottom: 20px;
        align-items: stretch;
    }
    .slider-container::-webkit-scrollbar { height: 6px; }
    .slider-container::-webkit-scrollbar-thumb { background-color: #CBD5E1; border-radius: 10px; }

    /* --- TASK CARD --- */
    .task-card {
        flex: 0 0 auto;
        width: 300px;
        background: white;
        border-radius: 16px;
        padding: 20px;
        box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1);
        border-left-width: 5px;
        border-left-style: solid;
        transition: transform 0.2s;
    }
    .task-card:hover { transform: translateY(-3px); }
    
    .card-time { font-size: 13px; color: #64748B; font-weight: 600; margin-bottom: 8px; }
    .card-title { font-size: 18px; font-weight: 700; color: #1E293B; margin-bottom: 8px; line-height: 1.3; }
    .card-desc { font-size: 14px; color: #475569; background-color: #F1F5F9; padding: 8px; border-radius: 8px; }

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
        height: 3em;
        transition: all 0.2s;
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
# Ensure IDs exist for legacy data
for e in st.session_state.events:
    if "id" not in e: e["id"] = str(uuid.uuid4())

# API Key
if "api_key" not in st.session_state:
    st.session_state.api_key = st.secrets.get("GOOGLE_API_KEY", "")

# --- 3. HELPER FUNCTIONS ---

def delete_task_callback(event_id):
    """Deletes the task and updates state immediately."""
    # Filter out the task
    st.session_state.events = [e for e in st.session_state.events if e.get("id") != event_id]
    save_data(st.session_state.events)
    # Important: We don't need to rerun here, the callback handling does it naturally.
    st.toast("Task Deleted!")

def check_conflict(new_start, new_end, current_events):
    ns = datetime.datetime.fromisoformat(new_start)
    ne = datetime.datetime.fromisoformat(new_end)
    for event in current_events:
        es = datetime.datetime.fromisoformat(event['start'])
        ee = datetime.datetime.fromisoformat(event['end'])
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
    except: return []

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
    try: font_header = ImageFont.truetype("arial.ttf", 40)
    except: font_header = ImageFont.load_default()
    
    draw.rectangle([0, 0, W, 120], fill="#F8F9FC")
    date_obj = datetime.date.fromisoformat(target_date_str)
    draw.text((40, 40), date_obj.strftime("%A, %b %d"), fill='#1F2937', font=font_header)
    
    y = 150
    todays_events = [e for e in events if e['start'].split('T')[0] == target_date_str]
    todays_events.sort(key=lambda x: x['start'])
    
    for event in todays_events:
        start = event['start'].split('T')[1][:5]
        draw.text((40, y), f"{start} - {event['title']}", fill="#000000", font=font_header)
        y += 60
        
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

# --- 4. MODALS ---

@st.dialog("📤 Upload Schedule")
def open_upload_modal():
    if not st.session_state.api_key:
        st.session_state.api_key = st.text_input("Gemini API Key", type="password")
    uploaded_file = st.file_uploader("Select Image", type=["png", "jpg"])
    if st.button("✨ Generate"):
        if uploaded_file and st.session_state.api_key:
            with st.spinner("Processing..."):
                img = Image.open(uploaded_file)
                data = get_schedule_from_ai(img, st.session_state.api_key)
                if data:
                    st.session_state.events.extend(add_recurring_classes(data))
                    save_data(st.session_state.events)
                    st.rerun()

@st.dialog("➕ Add New Task")
def open_add_task_modal():
    t_title = st.text_input("Task Title")
    t_desc = st.text_area("Description")
    c1, c2 = st.columns(2)
    with c1: t_date = st.date_input("Date", value=datetime.date.fromisoformat(st.session_state.selected_date))
    with c2: t_start = st.time_input("Start Time", value=datetime.time(9, 0))
    t_dur = st.number_input("Duration (hrs)", 0.5, 24.0, 1.0)
    
    if st.button("Save"):
        start_dt = datetime.datetime.combine(t_date, t_start)
        end_dt = start_dt + datetime.timedelta(hours=t_dur)
        if check_conflict(start_dt.isoformat(), end_dt.isoformat(), st.session_state.events):
            st.warning("⚠️ Time Conflict! Click Save again to ignore.")
        
        st.session_state.events.append({
            "id": str(uuid.uuid4()),
            "title": t_title, "start": start_dt.isoformat(), "end": end_dt.isoformat(),
            "color": "#10B981", "extendedProps": {"description": t_desc, "color": "#10B981"}
        })
        save_data(st.session_state.events)
        st.session_state.selected_date = str(t_date)
        st.rerun()

@st.dialog("Task Details")
def open_task_details(event_id):
    # Retrieve the event fresh from state
    # This might return None if it was just deleted
    event = next((e for e in st.session_state.events if e["id"] == event_id), None)
    
    # CRITICAL FIX: If event is gone, close dialog immediately.
    if not event:
        st.rerun()
        return

    st.subheader(f"📌 {event['title']}")
    try:
        s_dt = datetime.datetime.fromisoformat(event['start'])
        time_display = s_dt.strftime("%I:%M %p")
        date_display = s_dt.strftime("%A, %b %d")
        st.write(f"**When:** {date_display} at {time_display}")
    except:
        st.write(f"**Start:** {event['start']}")
        
    desc = event['extendedProps'].get('description', 'No details')
    st.info(f"**Note:** {desc}")
    
    st.write("---")
    
    # Use callback to handle deletion safely
    st.button("🗑️ Delete Task", type="primary", on_click=delete_task_callback, args=(event_id,))

# --- 5. MAIN UI ---

# A. Header Section
try: current_view_date = datetime.date.fromisoformat(st.session_state.selected_date)
except: current_view_date = datetime.date.today()

c1, c2, c3 = st.columns([2, 1, 1])
with c1: st.markdown(f"### 📅 {current_view_date.strftime('%A, %b %d')}")
with c2: 
    if st.button("⬅️ Jump to Today"):
        st.session_state.selected_date = datetime.date.today().isoformat()
        st.rerun()
with c3:
    if st.session_state.events:
        img_data = generate_daily_image(st.session_state.events, st.session_state.selected_date)
        st.download_button("⬇️ Image", data=img_data, file_name=f"schedule.png", mime="image/png")

# B. Slider Section (Original HTML Cards)
days_events = [e for e in st.session_state.events if e['start'].split('T')[0] == st.session_state.selected_date]
days_events.sort(key=lambda x: x['start'])

if not days_events:
    st.markdown("""
    <div class="chill-card">
        <span class="chill-emoji">😎</span>
        <div class="chill-text">No tasks! Just chill.</div>
    </div>
    """, unsafe_allow_html=True)
else:
    html_content = '<div class="slider-container">'
    for event in days_events:
        start = event['start'].split('T')[1][:5]
        end = event['end'].split('T')[1][:5]
        title = event['title']
        desc = event['extendedProps'].get('description', '')
        color = event.get('extendedProps', {}).get('color', '#6366F1')
        card = f'<div class="task-card" style="border-left-color: {color};"><div class="card-time">⏰ {start} - {end}</div><div class="card-title">{title}</div><div class="card-desc">{desc}</div></div>'
        html_content += card
    html_content += '</div>'
    st.markdown(html_content, unsafe_allow_html=True)

st.write("---")

# C. BUTTONS SECTION
col_btn1, col_btn2 = st.columns([1, 1])

with col_btn1:
    if st.button("📤 Upload Schedule", use_container_width=True):
        open_upload_modal()

with col_btn2:
    if st.button("➕ Add Task", type="primary", use_container_width=True):
        open_add_task_modal()

# D. Calendar Section (Middle)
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

# Handle Calendar Interactions
if calendar_state.get("dateClick"):
    clicked = calendar_state["dateClick"]["date"].split("T")[0]
    if clicked != st.session_state.selected_date:
        st.session_state.selected_date = clicked
        st.rerun()

if calendar_state.get("select"):
    clicked = calendar_state["select"]["start"].split("T")[0]
    if clicked != st.session_state.selected_date:
        st.session_state.selected_date = clicked
        st.rerun()

if calendar_state.get("eventClick"):
    event_payload = calendar_state["eventClick"]["event"]
    
    # Identify the event ID
    found_id = None
    if "id" in event_payload:
        found_id = event_payload["id"]
    else:
        # Fallback for old events without IDs
        match = next((e for e in st.session_state.events if e['title'] == event_payload['title'] and e['start'] == event_payload['start']), None)
        if match: found_id = match["id"]
    
    # CRITICAL CHECK: Does this event actually exist in the DB?
    # This prevents the "White Screen Loop" when the calendar thinks an event exists 
    # but it was just deleted.
    exists = any(e['id'] == found_id for e in st.session_state.events)
    
    if found_id and exists:
        open_task_details(found_id)
