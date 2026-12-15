import csv
import hmac
import io
import re
import smtplib
import sqlite3
import ssl
import time
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import quote

import streamlit as st
import yaml
from pythainlp.corpus import thai_words
from pythainlp.tokenize import word_tokenize
from pythainlp.util import dict_trie
from rapidfuzz import fuzz

st.set_page_config(page_title="น้องบอทช่วยเหลือ", page_icon="🤖", layout="centered")

# อีเมลปลายทางของฟอร์ม "ส่งข้อความหาเจ้าหน้าที่"
CONTACT_EMAIL = "apirak.gatruang@baycoms.com"
RULES_FILE = Path(__file__).with_name("rules.yaml")
DB_FILE = Path(__file__).with_name("helpbot.db")

GREETING = "สวัสดีครับ! ผม **น้องบอท** 🤖 พิมพ์คำถาม หรือกดปุ่มคำถามด่วนด้านล่างได้เลยครับ"
FALLBACK = "ขออภัยครับ ผมยังไม่เข้าใจคำถาม 😅 ลองกดปุ่มคำถามด่วน หรือส่งข้อความหาเจ้าหน้าที่ได้ครับ"


# ─────────────────────────────────────────────
# 1. ฐานความรู้ (อยู่ในไฟล์ rules.yaml)
# ─────────────────────────────────────────────
@st.cache_data
def load_knowledge(mtime: float) -> dict:  # mtime ทำให้โหลดใหม่เมื่อไฟล์ถูกแก้
    return yaml.safe_load(RULES_FILE.read_text(encoding="utf-8"))


try:
    DATA = load_knowledge(RULES_FILE.stat().st_mtime)
    RULES = DATA["rules"]
    PACKAGES = DATA.get("packages", [])
except (OSError, yaml.YAMLError, KeyError, TypeError) as exc:
    st.error(f"อ่านไฟล์ rules.yaml ไม่ได้: {exc}")
    st.stop()

SMALL_TALK = {n for n, r in RULES.items() if r.get("small_talk")}
QUICK_TOPICS = [n for n, r in RULES.items() if r.get("quick")]


def label(name: str) -> str:
    return f"{RULES[name]['icon']} {name}"


# ─────────────────────────────────────────────
# 2. ตรรกะการตอบ
# ─────────────────────────────────────────────
@st.cache_resource
def build_trie(keywords: tuple):
    return dict_trie(set(thai_words()) | set(keywords))


def token_edges(text: str) -> set:
    """ตำแหน่งรอยต่อของคำ เช่น 'อธิบาย' เป็นคำเดียว จึงไม่นับว่ามีคำว่า 'บาย'"""
    keywords = tuple(str(k).lower() for r in RULES.values() for k in r["keywords"])
    edges, pos = {0}, 0
    for token in word_tokenize(text, custom_dict=build_trie(keywords), engine="newmm"):
        pos += len(token)
        edges.add(pos)
    return edges


def has_keyword(text: str, edges: set, keyword: str) -> bool:
    if keyword.isascii():  # คำอังกฤษต้องตรงทั้งคำ
        return re.search(rf"(?<![a-z]){re.escape(keyword)}(?![a-z])", text) is not None
    return any(
        m.start() in edges and m.start() + len(keyword) in edges
        for m in re.finditer(re.escape(keyword), text)
    )


def guess_topic(text: str):
    """เดาหัวข้อจากคำที่พิมพ์ผิด คืนชื่อหมวด หรือ None"""
    best_name, best_score = None, 80  # เกณฑ์ขั้นต่ำ: เพิ่มถ้าเดามั่ว ลดถ้าเดาน้อยไป
    for name, rule in RULES.items():
        if name in SMALL_TALK:
            continue
        for keyword in (str(k).lower() for k in rule["keywords"]):
            size = len(keyword)
            if size < 5:  # คำสั้นเกินไปเดาแล้วผิดง่าย
                continue
            for width in (size - 1, size, size + 1):
                for i in range(max(len(text) - width, 0) + 1):
                    score = fuzz.ratio(keyword, text[i:i + width])
                    if score > best_score:
                        best_name, best_score = name, score
    return best_name


def get_bot_reply(user_input: str) -> dict:
    text = user_input.lower().strip()[:500]
    edges = token_edges(text)
    matched = [
        name for name, rule in RULES.items()
        if any(has_keyword(text, edges, str(k).lower()) for k in rule["keywords"])
    ]
    if matched:
        # ถ้าถามหลายเรื่อง ตอบให้ครบ (สูงสุด 3 เรื่อง)
        topics = [n for n in matched if n not in SMALL_TALK] or matched[:1]
        topics = topics[:3]
        followups = []
        for name in topics:
            for nxt in RULES[name].get("followups", []):
                if nxt in RULES and nxt not in topics and nxt not in followups:
                    followups.append(nxt)
        return {
            "content": "\n\n---\n\n".join(RULES[n]["answer"] for n in topics),
            "topics": topics,
            "followups": followups[:3],
        }

    guess = guess_topic(text)
    if guess:
        return {"content": f"หมายถึงเรื่อง **{guess}** ใช่ไหมครับ? กดปุ่มด้านล่างได้เลย",
                "topics": [], "followups": [guess]}
    return {"content": FALLBACK, "topics": [], "followups": ["ติดต่อเจ้าหน้าที่"] if "ติดต่อเจ้าหน้าที่" in RULES else []}


# ─────────────────────────────────────────────
# 3. บันทึกคำถามลง SQLite (ใช้ดูในหน้าแอดมิน)
# ─────────────────────────────────────────────
def db(sql: str, args: tuple = ()) -> list:
    try:
        with closing(sqlite3.connect(DB_FILE, timeout=5)) as con, con:
            con.execute(
                "CREATE TABLE IF NOT EXISTS logs ("
                "id TEXT PRIMARY KEY, ts TEXT, question TEXT, topics TEXT, rating INTEGER)"
            )
            return con.execute(sql, args).fetchall()
    except sqlite3.Error as err:  # ฐานข้อมูลมีปัญหา แชทต้องยังใช้ได้
        print(f"ฐานข้อมูลผิดพลาด: {err!r}")
        return []


def now() -> datetime:
    return datetime.now(timezone(timedelta(hours=7)))


def message(role: str, content: str, **extra) -> dict:
    return {"id": uuid.uuid4().hex, "role": role, "content": content,
            "time": now().strftime("%H:%M"), **extra}


def new_chat() -> None:
    st.session_state.messages = [message("assistant", GREETING)]
    st.session_state.pop("stream_id", None)


def send(text: str) -> None:
    reply = get_bot_reply(text)
    bot = message("assistant", reply["content"], topics=reply["topics"],
                  followups=reply["followups"], rateable=True)
    st.session_state.messages += [message("user", text), bot]
    st.session_state.stream_id = bot["id"]
    db("INSERT INTO logs (id, ts, question, topics) VALUES (?, ?, ?, ?)",
       (bot["id"], now().isoformat(timespec="seconds"), text[:500], ", ".join(reply["topics"])))


def send_from_input() -> None:
    text = st.session_state.chat_text
    if text and text.strip():
        send(text.strip())


def send_from_pills(key: str) -> None:
    name = st.session_state.get(key)
    if name:
        st.session_state[key] = None  # ล้างตัวเลือก จะได้กดซ้ำได้
        send(RULES[name]["question"])


def save_rating(msg_id: str) -> None:
    value = st.session_state.get(f"fb_{msg_id}")  # 1 = 👍, 0 = 👎
    db("UPDATE logs SET rating = ? WHERE id = ?", (value, msg_id))


def history_text() -> str:
    lines = []
    for m in st.session_state.messages:
        who = "ผู้ใช้" if m["role"] == "user" else "บอท"
        content = m["content"]
        if any(RULES.get(t, {}).get("cards") for t in m.get("topics", [])):
            content += "".join(f"\n- {p['name']}: {p['price']} บาท/เดือน ({p['note']})" for p in PACKAGES)
        lines.append(f"[{m['time']}] {who}: {content}")
    return "\n".join(lines)


if "messages" not in st.session_state:
    new_chat()


# ─────────────────────────────────────────────
# 4. ส่งอีเมลหาเจ้าหน้าที่ (ตั้งค่า SMTP ในไฟล์ .streamlit/secrets.toml)
# ─────────────────────────────────────────────
def secret(section: str) -> dict:
    try:
        return dict(st.secrets[section])
    except (KeyError, FileNotFoundError):
        return {}


def send_email(cfg: dict, subject: str, body: str, reply_to: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg["user"]
    msg["To"] = CONTACT_EMAIL
    msg["Reply-To"] = reply_to  # กดตอบกลับแล้วส่งถึงผู้ถามทันที
    msg.set_content(body)

    port = int(cfg.get("port", 587))
    context = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(cfg["host"], port, context=context, timeout=20) as server:
            server.login(cfg["user"], cfg["password"])
            server.send_message(msg)
    else:
        with smtplib.SMTP(cfg["host"], port, timeout=20) as server:
            server.starttls(context=context)
            server.login(cfg["user"], cfg["password"])
            server.send_message(msg)


@st.dialog("✉️ ส่งข้อความหาเจ้าหน้าที่")
def contact_dialog() -> None:
    cfg = secret("smtp")
    if not all(cfg.get(k) for k in ("host", "user", "password")):
        cfg = None

    with st.form("contact_form"):
        name = st.text_input("ชื่อของคุณ", max_chars=80)
        email = st.text_input("อีเมลสำหรับติดต่อกลับ", max_chars=120)
        subject = st.text_input("เรื่อง", max_chars=120)
        detail = st.text_area("ข้อความ", height=120, max_chars=2000)
        attach = st.checkbox("แนบประวัติแชทไปด้วย", value=True) if cfg else False
        submitted = st.form_submit_button("📨 ส่งข้อความ" if cfg else "📨 เตรียมอีเมล")

    if not submitted:
        return

    name = " ".join(name.split())
    subject = " ".join(subject.split()) or "ข้อความจากแชทบอท"
    email = email.strip()
    if not name or not detail.strip():
        st.warning("กรุณากรอกชื่อและข้อความครับ")
        return
    if not re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", email):
        st.warning("กรุณากรอกอีเมลให้ถูกต้องครับ")
        return

    full_subject = f"[น้องบอท] {subject}"
    body = f"จาก: {name}\nอีเมล: {email}\n\n{detail.strip()}"

    # ยังไม่ได้ตั้งค่า SMTP: เปิดโปรแกรมอีเมลของผู้ใช้แทน
    if not cfg:
        url = f"mailto:{CONTACT_EMAIL}?subject={quote(full_subject)}&body={quote(body)}"
        st.info("กดปุ่มด้านล่างเพื่อเปิดโปรแกรมอีเมล แล้วกด **ส่ง** อีกครั้งครับ")
        st.link_button("📧 เปิดอีเมลเพื่อส่ง", url)
        return

    # กันกดส่งรัว ๆ
    if time.time() - st.session_state.get("last_sent", 0) < 60:
        st.warning("เพิ่งส่งไปเมื่อสักครู่ กรุณารอ 1 นาทีครับ")
        return

    if attach:
        body += f"\n\n----- ประวัติแชท -----\n{history_text()}"

    try:
        with st.spinner("กำลังส่ง..."):
            send_email(cfg, full_subject, body, email)
    except (smtplib.SMTPException, OSError) as err:
        print(f"ส่งอีเมลไม่สำเร็จ: {err!r}")
        st.error(f"ส่งไม่สำเร็จครับ กรุณาส่งอีเมลเองที่ {CONTACT_EMAIL}")
    else:
        st.session_state.last_sent = time.time()
        st.success("ส่งข้อความเรียบร้อยแล้วครับ ✅ เจ้าหน้าที่จะติดต่อกลับทางอีเมล")


# ─────────────────────────────────────────────
# 5. หน้าแอดมิน
# ─────────────────────────────────────────────
def to_csv(rows: list) -> bytes:
    def safe(v):  # กันสูตรแปลกปลอมทำงานตอนเปิดใน Excel
        return f"'{v}" if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["เวลา", "คำถาม", "หัวข้อที่ตอบ", "คะแนน (1=ดี 0=ไม่ดี)"])
    writer.writerows([safe(v) for v in row] for row in rows)
    return buf.getvalue().encode("utf-8-sig")


def admin_page() -> None:
    st.subheader("📊 หน้าแอดมิน")
    total, unanswered, up, down = (db(
        "SELECT COUNT(*), SUM(topics = ''), SUM(rating = 1), SUM(rating = 0) FROM logs"
    ) or [(0, 0, 0, 0)])[0]
    for col, title, value in zip(st.columns(4), ["คำถามทั้งหมด", "ตอบไม่ได้", "👍", "👎"],
                                 [total, unanswered, up, down]):
        col.metric(title, value or 0)

    st.markdown("**คำถามที่บอทตอบไม่ได้** (ควรเพิ่มกฎ)")
    rows = db("SELECT question, COUNT(*), MAX(ts) FROM logs WHERE topics = '' "
              "GROUP BY question ORDER BY COUNT(*) DESC, MAX(ts) DESC LIMIT 100")
    if rows:
        st.dataframe([{"คำถาม": q, "จำนวน": n, "ล่าสุด": t} for q, n, t in rows], hide_index=True)
    else:
        st.caption("ยังไม่มีครับ")

    st.markdown("**คำตอบที่ได้ 👎**")
    rows = db("SELECT question, topics, ts FROM logs WHERE rating = 0 ORDER BY ts DESC LIMIT 100")
    if rows:
        st.dataframe([{"คำถาม": q, "หัวข้อ": p, "เวลา": t} for q, p, t in rows], hide_index=True)
    else:
        st.caption("ยังไม่มีครับ")

    st.download_button(
        "⬇️ ดาวน์โหลดบันทึกทั้งหมด (CSV)",
        to_csv(db("SELECT ts, question, topics, rating FROM logs ORDER BY ts")),
        file_name="helpbot_logs.csv", mime="text/csv",
    )


# ─────────────────────────────────────────────
# 6. ตกแต่งหน้าเว็บ (ใช้สีโปร่งแสง จึงอ่านได้ทั้งธีมสว่างและมืด)
# ─────────────────────────────────────────────
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Prompt:wght@300;400;500;600&display=swap');

html, body, .stApp, .stApp p, .stApp li, .stApp button, .stApp input, .stApp textarea, .stApp td, .stApp th {
    font-family: 'Prompt', sans-serif;
}
.block-container { padding-top: 3.5rem; max-width: 760px; }

.hero {
    display: flex; align-items: center; gap: 16px;
    padding: 20px 24px; margin-bottom: 12px; border-radius: 22px;
    background: linear-gradient(135deg, #6366f1 0%, #8b5cf6 55%, #ec4899 100%);
    box-shadow: 0 10px 30px rgba(99, 102, 241, .30);
    color: #fff;
}
.hero-avatar {
    width: 60px; height: 60px; flex: 0 0 60px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 32px; background: rgba(255,255,255,.22);
}
.hero-title { font-size: 1.5rem; font-weight: 600; line-height: 1.3; }
.hero-sub { font-size: .9rem; opacity: .92; }
.dot {
    display: inline-block; width: 9px; height: 9px; margin-right: 6px;
    border-radius: 50%; background: #4ade80; box-shadow: 0 0 8px #4ade80;
}

[data-testid="stChatMessage"] {
    border-radius: 18px; padding: 14px 16px; border: 1px solid rgba(139,92,246,.18);
    animation: rise .25s ease;
}
@keyframes rise { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }
[class*="st-key-bot_"] [data-testid="stChatMessage"] {
    background: rgba(139,92,246,.08); border-top-left-radius: 4px; margin-right: 8%;
}
[class*="st-key-user_"] [data-testid="stChatMessage"] {
    background: rgba(236,72,153,.10); border-top-right-radius: 4px; margin-left: 10%;
    flex-direction: row-reverse;
}
[class*="st-key-pkg_"] {
    border-radius: 16px; background: rgba(139,92,246,.10); text-align: center;
}
.pkg-name { font-weight: 600; }
.pkg-price { font-size: 1.6rem; font-weight: 600; color: #8b5cf6; line-height: 1.4; }
.pkg-note { font-size: .8rem; opacity: .75; }
[data-testid="stSidebar"] .stButton, [data-testid="stSidebar"] .stElementContainer:has(.stButton) { width: 100% !important; }
[data-testid="stSidebar"] .stButton > button { width: 100%; border-radius: 999px; }
[data-testid="stSidebar"] .stDownloadButton, [data-testid="stSidebar"] .stDownloadButton > button,
[data-testid="stSidebar"] .stElementContainer:has(.stDownloadButton) { width: 100% !important; }
[data-testid="stSidebar"] .stDownloadButton > button { border-radius: 999px; }
.stButton > button[kind="primary"] {
    border: 0; border-radius: 999px; color: #fff;
    background: linear-gradient(135deg, #6366f1, #ec4899);
}
</style>
<div class="hero">
  <div class="hero-avatar">🤖</div>
  <div>
    <div class="hero-title">น้องบอทช่วยเหลือ</div>
    <div class="hero-sub"><span class="dot"></span>ออนไลน์ พร้อมตอบคำถามของคุณ</div>
  </div>
</div>
""",
    unsafe_allow_html=True,
)

# ─────────────────────────────────────────────
# 7. แถบด้านข้าง
# ─────────────────────────────────────────────
with st.sidebar:
    st.subheader("📚 หัวข้อทั้งหมด")
    query = st.text_input("ค้นหาหัวข้อ", placeholder="เช่น ราคา, สมัคร, คืนเงิน").strip().casefold()

    found = [
        name for name, rule in RULES.items()
        if name not in SMALL_TALK
        and query in " ".join(map(str, [name, rule["question"], *rule["keywords"]])).casefold()
    ]
    for name in found:
        st.button(label(name), key=f"side_{name}", on_click=send, args=(RULES[name]["question"],))
    if not found:
        st.caption("ไม่พบหัวข้อที่ตรงกับคำค้นหา")

    st.divider()
    st.download_button("⬇️ ดาวน์โหลดประวัติแชท", history_text().encode("utf-8-sig"),
                       file_name="chat_history.txt", mime="text/plain")
    st.button("🗑️ ล้างประวัติแชท", on_click=new_chat)

    show_admin = False
    admin_password = str(secret("admin").get("password", ""))
    if admin_password:  # ไม่ได้ตั้งรหัส = ไม่มีเมนูแอดมิน
        with st.expander("🔐 แอดมิน"):
            typed = st.text_input("รหัสผ่าน", type="password", key="admin_pw")
            if typed:
                if hmac.compare_digest(typed.encode(), admin_password.encode()):
                    show_admin = st.toggle("เปิดหน้าแอดมิน")
                else:
                    st.error("รหัสผ่านไม่ถูกต้อง")

if show_admin:
    admin_page()
    st.stop()


# ─────────────────────────────────────────────
# 8. แสดงแชท
# ─────────────────────────────────────────────
def typing(text: str):
    for i in range(0, len(text), 4):
        yield text[i:i + 4]
        time.sleep(0.012)


def package_cards(msg_id: str) -> None:
    if not PACKAGES:
        return
    for i, (col, p) in enumerate(zip(st.columns(len(PACKAGES)), PACKAGES)):
        with col.container(border=True, key=f"pkg_{msg_id}_{i}"):
            st.markdown(
                f"<div class='pkg-name'>{p['name']}</div>"
                f"<div class='pkg-price'>{p['price']}฿</div>"
                f"<div class='pkg-note'>{p['note']}</div>",
                unsafe_allow_html=True,
            )


stream_id = st.session_state.pop("stream_id", None)  # พิมพ์ทีละนิดเฉพาะคำตอบล่าสุด ครั้งเดียว
for msg in st.session_state.messages:
    is_user = msg["role"] == "user"
    with st.container(key=f"{'user' if is_user else 'bot'}_{msg['id']}"):
        with st.chat_message(msg["role"], avatar="🧑" if is_user else "🤖"):
            if msg["id"] == stream_id:
                st.write_stream(typing(msg["content"]))
            else:
                st.markdown(msg["content"])
            if any(RULES.get(t, {}).get("cards") for t in msg.get("topics", [])):
                package_cards(msg["id"])
            st.caption(msg["time"])
            if msg.get("rateable"):
                st.feedback("thumbs", key=f"fb_{msg['id']}", on_change=save_rating, args=(msg["id"],))

last = st.session_state.messages[-1]
followups = [n for n in last.get("followups", []) if n in RULES]
if followups:
    key = f"next_{last['id']}"
    st.pills("ถามต่อ", followups, format_func=label, key=key, on_change=send_from_pills, args=(key,))

st.pills("⚡ คำถามด่วน", QUICK_TOPICS, format_func=label, key="quick",
         on_change=send_from_pills, args=("quick",))

if st.button("✉️ ส่งข้อความหาเจ้าหน้าที่", type="primary"):
    contact_dialog()

st.chat_input("พิมพ์ข้อความที่นี่...", key="chat_text", on_submit=send_from_input)
