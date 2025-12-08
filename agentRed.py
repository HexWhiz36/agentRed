import streamlit as st
import google.generativeai as genai
from PIL import Image, ImageDraw, ImageFont
import json
import datetime
import io
import os
from streamlit_calendar import calendar

# --- 1. CONFIGURATION & CSS ---
st.set_page_config(page_title="Task Slider App", page_icon="📆", layout="wide")

st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
    
    html, body, [class*="css"] {
        font-family: 'Inter', sans-serif;
        background-color: #F8F9FC;
        color: #1F2937;
    }

    /* --- HORIZONTAL SLIDER --- */
    .slider-container {
        display: flex;
        flex-direction: row;
        overflow-x: auto;
        gap: 20px;
        padding: 10px 5px 20px 5px;
        margin-bottom: 20px;
        align-items: stretch;
    }
    .slider-container::-webkit-scrollbar { height: 8px; }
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
    .task-card:hover { transform: translateY(-5px); }
    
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
    #calendar { background: white; border-radius: 20px; padding: 20px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
    .fc-event-title, .fc-event-time { display: none; }
    .fc-daygrid-event { height: 8px !important; width: 8px !important; border-radius: 50% !important; margin: 2px auto !important; }
    .fc-daygrid-day-frame { min-height: 80px !important; cursor: pointer; }
    .stButton>button { border-radius: 12px; font-weight: 600; }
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

if "events" not in st.session_state: st.session_state.events = load_data()
if "selected_date" not in st.session_state: st.session_state.selected_date = datetime.date.today().isoformat()

# API Key Logic
if "api_key" not in st.session_state:
    if "GOOGLE_API_KEY" in st.secrets:
        st.session_state.api_key = st.secrets["GOOGLE_API_KEY"]
    else:
        st.session_state.api_key = ""

# --- 3. HELPER FUNCTIONS ---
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
                    "title": item['title'],
                    "start": f"{class_date}T{item['start']}:00",
                    "end": f"{class_date}T{item['end']}:00",
                    "color": color, 
                    "extendedProps": {"description": item.get('description', 'No details'), "color": color}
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

# --- 4. TOP SECTION: SLIDER ---
try: current_view_date = datetime.date.fromisoformat(st.session_state.selected_date)
except: current_view_date = datetime.date.today()

col1, col2, col3 = st.columns([2, 1, 1])
with col1: st.markdown(f"### 📅 {current_view_date.strftime('%A, %b %d')}")
with col2:
    if st.button("⬅️ Today"):
        st.session_state.selected_date = datetime.date.today().isoformat()
        st.rerun()
with col3:
    if st.session_state.events:
        img_data = generate_daily_image(st.session_state.events, st.session_state.selected_date)
        st.download_button("⬇️ Download Img", data=img_data, file_name=f"schedule_{st.session_state.selected_date}.png", mime="image/png")

days_events = [e for e in st.session_state.events if e['start'].split('T')[0] == st.session_state.selected_date]
days_events.sort(key=lambda x: x['start'])

# RENDER TASKS OR "CHILL" MESSAGE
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

st.markdown("---")

# --- 5. SIDEBAR ---
with st.sidebar:
    st.header("⚙️ Settings")
    if not st.session_state.api_key:
        st.warning("⚠️ No API Key found.")
        st.session_state.api_key = st.text_input("Enter Gemini API Key", type="password")
    else:
        st.success("✅ API Key Ready")

    with st.expander("🔑 Upload Schedule", expanded=True):
        uploaded_file = st.file_uploader("Upload Image", type=["png", "jpg"])
        if st.button("Generate from Image"):
            if not st.session_state.api_key: st.error("❌ No API Key.")
            elif not uploaded_file: st.error("❌ No Image.")
            else:
                with st.spinner("Analyzing..."):
                    img = Image.open(uploaded_file)
                    data = get_schedule_from_ai(img, st.session_state.api_key)
                    if data:
                        new_events = add_recurring_classes(data)
                        st.session_state.events = new_events
                        save_data(st.session_state.events)
                        st.success("✅ Saved.")
                        st.rerun()

    with st.expander("➕ Add Task"):
        t_name = st.text_input("Title")
        t_desc = st.text_input("Note")
        t_date = st.date_input("Date", value=current_view_date)
        t_time = st.time_input("Start Time")
        if st.button("Save Task"):
            s_dt = f"{t_date}T{t_time}:00"
            st.session_state.events.append({"title": t_name, "start": s_dt, "end": s_dt, "color": "#10B981", "extendedProps": {"description": t_desc, "color": "#10B981"}})
            save_data(st.session_state.events)
            st.session_state.selected_date = str(t_date)
            st.rerun()
            
    if st.button("🗑️ Reset All"):
        st.session_state.events = []
        save_data([])
        st.rerun()

# --- 6. IMPROVED CALENDAR INTERACTION ---
calendar_options = {
    "headerToolbar": {"left": "prev,next", "center": "title", "right": "today"},
    "initialView": "dayGridMonth",
    "height": 400,
    "selectable": True, # Allows selecting empty days
    "dateClick": True,  # Allows clicking empty days
    "fixedWeekCount": False,
    "showNonCurrentDates": False,
    # Force the calendar to stay on the selected month
    "initialDate": st.session_state.selected_date
}

# We listen for 'select' AND 'dateClick' AND 'eventClick'
calendar_state = calendar(events=st.session_state.events, options=calendar_options, callbacks=['dateClick', 'eventClick', 'select'], key="my_calendar")

# Logic: Check which event fired and update selected_date
new_date = None

if calendar_state.get("dateClick"):
    new_date = calendar_state["dateClick"]["date"].split("T")[0]

if calendar_state.get("select"):
    # 'select' returns start/end range. We just take the start date.
    new_date = calendar_state["select"]["start"].split("T")[0]

if calendar_state.get("eventClick"):
    new_date = calendar_state["eventClick"]["event"]["start"].split("T")[0]

# If a date was clicked/selected and it's different from current, update and rerun
if new_date and new_date != st.session_state.selected_date:
    st.session_state.selected_date = new_date
    st.rerun()



