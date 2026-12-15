import re
import smtplib
import ssl
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from urllib.parse import quote

import streamlit as st

st.set_page_config(page_title="น้องบอทช่วยเหลือ", page_icon="🤖", layout="centered")

# อีเมลปลายทางของฟอร์ม "ส่งข้อความหาเจ้าหน้าที่"
CONTACT_EMAIL = "apirak.gatruang@baycoms.com"

# ─────────────────────────────────────────────
# 1. ฐานความรู้ (แก้ข้อมูลในนี้ให้ตรงกับร้าน/บริการจริง)
#    ชื่อหมวด: icon, คำถามตัวอย่าง (ปุ่มด่วน), keywords, คำตอบ
# ─────────────────────────────────────────────
RULES = {
    "ทักทาย": {
        "icon": "👋",
        "question": "สวัสดี",
        "keywords": ["สวัสดี", "หวัดดี", "ดีครับ", "ดีค่ะ", "hello", "hi", "hey"],
        "answer": "สวัสดีครับ 😊 มีอะไรให้น้องบอทช่วยไหมครับ?",
    },
    "ราคาและแพ็กเกจ": {
        "icon": "💰",
        "question": "ราคาเท่าไหร่",
        "keywords": ["ราคา", "กี่บาท", "แพ็กเกจ", "แพคเกจ", "ค่าบริการ", "เท่าไหร่", "เท่าไร", "price", "package"],
        "answer": (
            "**แพ็กเกจของเรา**\n\n"
            "| แพ็กเกจ | ราคา/เดือน | เหมาะกับ |\n"
            "|---|---|---|\n"
            "| Basic | 299 บาท | ใช้งานส่วนตัว |\n"
            "| Pro | 599 บาท | ร้านค้าขนาดเล็ก |\n"
            "| Business | 1,290 บาท | ทีมและองค์กร |"
        ),
    },
    "เวลาทำการ": {
        "icon": "🕘",
        "question": "เปิดกี่โมง",
        "keywords": ["เวลาทำการ", "เวลาเปิด", "เปิดกี่โมง", "ปิดกี่โมง", "กี่โมง", "เปิดไหม", "วันหยุด", "open"],
        "answer": "เปิดให้บริการทุกวัน **09:00 - 18:00 น.** ครับ",
    },
    "ติดต่อเจ้าหน้าที่": {
        "icon": "📞",
        "question": "ติดต่อเจ้าหน้าที่",
        "keywords": ["ติดต่อ", "เบอร์", "โทร", "เจ้าหน้าที่", "แอดมิน", "อีเมล", "แอดไลน์", "ไอดีไลน์", "line", "email", "contact"],
        "answer": "📞 โทร: **02-123-4567**\n\n💬 LINE: **@helpbot**\n\n✉️ อีเมล: **" + CONTACT_EMAIL + "**\n\nหรือส่งข้อความได้ที่กล่อง **ส่งข้อความหาเจ้าหน้าที่** ด้านล่างครับ",
    },
    "สมัครใช้งาน": {
        "icon": "📝",
        "question": "สมัครยังไง",
        "keywords": ["สมัคร", "ลงทะเบียน", "เปิดบัญชี", "register", "sign up", "signup"],
        "answer": "1. กดปุ่ม **สมัครสมาชิก** บนเว็บไซต์\n2. กรอกอีเมลและตั้งรหัสผ่าน\n3. ยืนยันอีเมล\n4. เลือกแพ็กเกจแล้วเริ่มใช้งานได้เลยครับ",
    },
    "การชำระเงิน": {
        "icon": "💳",
        "question": "จ่ายเงินยังไง",
        "keywords": ["ชำระ", "จ่าย", "โอน", "บัตรเครดิต", "พร้อมเพย์", "payment", "pay"],
        "answer": "รองรับ **พร้อมเพย์**, **โอนผ่านธนาคาร** และ **บัตรเครดิต/เดบิต** ครับ",
    },
    "ใบเสร็จ": {
        "icon": "🧾",
        "question": "ขอใบเสร็จ",
        "keywords": ["ใบเสร็จ", "ใบกำกับ", "invoice", "receipt"],
        "answer": "ดาวน์โหลดใบเสร็จได้ที่เมนู **บัญชีของฉัน > ประวัติการชำระเงิน** ครับ ถ้าต้องการใบกำกับภาษีเต็มรูป กรุณาแจ้งเจ้าหน้าที่",
    },
    "โปรโมชัน": {
        "icon": "🎁",
        "question": "มีโปรโมชันไหม",
        "keywords": ["โปรโมชัน", "โปรโมชั่น", "ส่วนลด", "ลดราคา", "มีโปร", "คูปอง", "promotion", "discount"],
        "answer": "🎉 สมัครรายปีรับส่วนลด **2 เดือนฟรี** และสมาชิกใหม่ทดลองใช้ฟรี **14 วัน** ครับ",
    },
    "ยกเลิกและคืนเงิน": {
        "icon": "↩️",
        "question": "ยกเลิกยังไง",
        "keywords": ["ยกเลิก", "คืนเงิน", "รีฟันด์", "refund", "cancel"],
        "answer": "ยกเลิกได้ที่ **บัญชีของฉัน > แพ็กเกจ > ยกเลิก** ได้ตลอดเวลา ส่วนการคืนเงินทำได้ภายใน **7 วัน** หลังชำระครับ",
    },
    "ลืมรหัสผ่าน": {
        "icon": "🔑",
        "question": "ลืมรหัสผ่าน",
        "keywords": ["รหัสผ่าน", "พาสเวิร์ด", "ลืมรหัส", "เข้าระบบไม่ได้", "ล็อกอินไม่ได้", "password", "login"],
        "answer": "กด **ลืมรหัสผ่าน** ที่หน้าเข้าสู่ระบบ แล้วเช็กลิงก์รีเซ็ตในอีเมล (ดูในกล่องจดหมายขยะด้วยนะครับ)",
    },
    "แจ้งปัญหา": {
        "icon": "🛠️",
        "question": "ใช้งานไม่ได้",
        "keywords": ["ใช้งานไม่ได้", "ใช้ไม่ได้", "เข้าไม่ได้", "ปัญหา", "เว็บเสีย", "ระบบเสีย", "ค้าง", "error", "bug"],
        "answer": "ขออภัยในความไม่สะดวกครับ ลองตามนี้ก่อน\n1. รีเฟรชหน้าเว็บ\n2. ล้างแคชเบราว์เซอร์\n3. ลองเบราว์เซอร์อื่น\n\nถ้ายังไม่หาย โทร **02-123-4567** ได้เลยครับ",
    },
    "ที่อยู่": {
        "icon": "📍",
        "question": "ร้านอยู่ที่ไหน",
        "keywords": ["ที่อยู่", "อยู่ที่ไหน", "อยู่ไหน", "แผนที่", "สาขา", "location", "address"],
        "answer": "สำนักงานของเราอยู่ที่ **123 ถนนตัวอย่าง กรุงเทพฯ 10110** ครับ",
    },
    "ขอบคุณ": {
        "icon": "🙏",
        "question": "ขอบคุณ",
        "keywords": ["ขอบคุณ", "ขอบใจ", "thank", "thanks"],
        "answer": "ยินดีให้บริการครับ 🙏",
    },
    "ลาก่อน": {
        "icon": "👋",
        "question": "บาย",
        "keywords": ["ลาก่อน", "บาย", "bye", "goodbye"],
        "answer": "แล้วพบกันใหม่ครับ ขอให้เป็นวันที่ดีนะครับ ✨",
    },
}

# หมวดที่เป็นการพูดคุยทั่วไป ถ้าถามเรื่องอื่นมาด้วยจะตอบเรื่องนั้นก่อน
SMALL_TALK = {"ทักทาย", "ขอบคุณ", "ลาก่อน"}
# หมวดที่ขึ้นเป็นปุ่มคำถามด่วน
QUICK_TOPICS = ["ราคาและแพ็กเกจ", "โปรโมชัน", "เวลาทำการ", "สมัครใช้งาน", "การชำระเงิน", "ติดต่อเจ้าหน้าที่"]

GREETING = "สวัสดีครับ! ผม **น้องบอท** 🤖 พิมพ์คำถาม หรือกดปุ่มคำถามด่วนด้านล่างได้เลยครับ"
FALLBACK = "ขออภัยครับ ผมยังไม่เข้าใจคำถาม 😅 ลองกดปุ่มคำถามด่วน หรือดูหัวข้อทั้งหมดที่เมนูด้านซ้ายได้ครับ"


# ─────────────────────────────────────────────
# 2. ตรรกะการตอบ
# ─────────────────────────────────────────────
def has_keyword(text: str, keyword: str) -> bool:
    # คำอังกฤษต้องตรงทั้งคำ (กัน "hi" ไปตรงกับ "this") ส่วนภาษาไทยไม่มีเว้นวรรคจึงหาแบบบางส่วน
    if keyword.isascii():
        return re.search(rf"(?<![a-z]){re.escape(keyword)}(?![a-z])", text) is not None
    return keyword in text


def get_bot_reply(user_input: str) -> str:
    text = user_input.lower().strip()
    matched = [
        name for name, rule in RULES.items()
        if any(has_keyword(text, k) for k in rule["keywords"])
    ]
    if not matched:
        return FALLBACK
    # ถ้าถามหลายเรื่องในข้อความเดียว ตอบให้ครบ (สูงสุด 3 เรื่อง)
    topics = [n for n in matched if n not in SMALL_TALK] or matched[:1]
    return "\n\n---\n\n".join(RULES[n]["answer"] for n in topics[:3])


def now_text() -> str:
    return datetime.now(timezone(timedelta(hours=7))).strftime("%H:%M")


def new_chat() -> None:
    st.session_state.messages = [{"role": "assistant", "content": GREETING, "time": now_text()}]


def send(text: str) -> None:
    st.session_state.messages.append({"role": "user", "content": text, "time": now_text()})
    st.session_state.messages.append({"role": "assistant", "content": get_bot_reply(text), "time": now_text()})


def send_from_input() -> None:
    text = st.session_state.chat_text
    if text and text.strip():
        send(text)


if "messages" not in st.session_state:
    new_chat()

# ─────────────────────────────────────────────
# ส่งอีเมลหาเจ้าหน้าที่ (ตั้งค่า SMTP ในไฟล์ .streamlit/secrets.toml)
# ─────────────────────────────────────────────
def smtp_config():
    try:
        cfg = dict(st.secrets["smtp"])
    except (KeyError, FileNotFoundError):
        return None
    return cfg if all(cfg.get(k) for k in ("host", "user", "password")) else None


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


def contact_form() -> None:
    cfg = smtp_config()
    with st.expander("✉️ ส่งข้อความหาเจ้าหน้าที่โดยตรง"):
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
            history = "\n".join(
                f"[{m['time']}] {'ผู้ใช้' if m['role'] == 'user' else 'บอท'}: {m['content']}"
                for m in st.session_state.messages
            )
            body += f"\n\n----- ประวัติแชท -----\n{history}"

        try:
            with st.spinner("กำลังส่ง..."):
                send_email(cfg, full_subject, body, email)
        except (smtplib.SMTPException, OSError) as exc:
            print(f"ส่งอีเมลไม่สำเร็จ: {exc!r}")
            st.error(f"ส่งไม่สำเร็จครับ กรุณาส่งอีเมลเองที่ {CONTACT_EMAIL}")
        else:
            st.session_state.last_sent = time.time()
            st.success("ส่งข้อความเรียบร้อยแล้วครับ ✅ เจ้าหน้าที่จะติดต่อกลับทางอีเมล")


# ─────────────────────────────────────────────
# 3. ตกแต่งหน้าเว็บ (ใช้สีโปร่งแสง จึงอ่านได้ทั้งธีมสว่างและมืด)
# ─────────────────────────────────────────────
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Prompt:wght@300;400;500;600&display=swap');

html, body, .stApp, .stApp p, .stApp li, .stApp button, .stApp textarea, .stApp td, .stApp th {
    font-family: 'Prompt', sans-serif;
}
.block-container { padding-top: 3.5rem; max-width: 760px; }

.hero {
    display: flex; align-items: center; gap: 16px;
    padding: 20px 24px; margin-bottom: 20px; border-radius: 22px;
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
}
[class*="st-key-bot_"] [data-testid="stChatMessage"] {
    background: rgba(139,92,246,.08); border-top-left-radius: 4px; margin-right: 10%;
}
[class*="st-key-user_"] [data-testid="stChatMessage"] {
    background: rgba(236,72,153,.10); border-top-right-radius: 4px; margin-left: 10%;
    flex-direction: row-reverse;
}

.stElementContainer:has(.stButton), .stButton { width: 100% !important; }
[data-testid="stExpander"] details { border-radius: 16px; border-color: rgba(139,92,246,.40); }
.stButton > button {
    width: 100%; border-radius: 999px; border: 1px solid rgba(139,92,246,.40);
    transition: all .15s ease;
}
.stButton > button:hover {
    border-color: #8b5cf6; background: rgba(139,92,246,.12);
    transform: translateY(-2px); box-shadow: 0 4px 14px rgba(139,92,246,.25);
}
</style>
""",
    unsafe_allow_html=True,
)

st.markdown(
    """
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
# 4. แถบด้านข้าง
# ─────────────────────────────────────────────
with st.sidebar:
    st.subheader("📚 หัวข้อทั้งหมด")

    # ช่องค้นหาหัวข้อ FAQ
    search_query = st.text_input(
        "ค้นหาหัวข้อ",
        placeholder="เช่น ราคา, สมัคร, คืนเงิน",
        key="faq_search"
    )

    query = search_query.strip().casefold()

    # ค้นหาจากชื่อหมวด คำถาม และ Keywords
    for name, rule in RULES.items():
        if name in SMALL_TALK:
            continue

        searchable_text = " ".join(
            [name, rule["question"], *rule["keywords"]]
        ).casefold()

        if query in searchable_text:
            st.button(
                f"{rule['icon']} {name}",
                key=f"side_{name}",
                on_click=send,
                args=(rule["question"],)
            )

    # แจ้งเตือนเมื่อไม่พบหัวข้อ
    if not any(
        name not in SMALL_TALK
        and query in " ".join(
            [name, rule["question"], *rule["keywords"]]
        ).casefold()
        for name, rule in RULES.items()
    ):
        st.caption("ไม่พบหัวข้อที่ตรงกับคำค้นหา")

    st.divider()
    st.button("🗑️ ล้างประวัติแชท", key="clear", on_click=new_chat)

# ─────────────────────────────────────────────
# 5. แสดงแชท ปุ่มด่วน และช่องพิมพ์
# ─────────────────────────────────────────────
for i, msg in enumerate(st.session_state.messages):
    is_user = msg["role"] == "user"
    with st.container(key=f"{'user' if is_user else 'bot'}_{i}"):
        with st.chat_message(msg["role"], avatar="🧑" if is_user else "🤖"):
            st.markdown(msg["content"])
            st.caption(msg["time"])

st.caption("⚡ คำถามด่วน")
cols = st.columns(3)
for i, name in enumerate(QUICK_TOPICS):
    rule = RULES[name]
    cols[i % 3].button(f"{rule['icon']} {name}", key=f"quick_{i}", on_click=send, args=(rule["question"],))

contact_form()

st.chat_input("พิมพ์ข้อความที่นี่...", key="chat_text", on_submit=send_from_input)
