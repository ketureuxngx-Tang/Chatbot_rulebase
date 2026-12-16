# 🤖 น้องบอทช่วยเหลือ

แชทบอทตอบคำถามแบบ rule-based (จับคำสำคัญ) สร้างด้วย Python และ Streamlit

## ความสามารถ
- ตอบคำถาม 14 หมวด เช่น ราคา เวลาทำการ การชำระเงิน ลืมรหัสผ่าน
- ถามหลายเรื่องในข้อความเดียวได้ (ตอบสูงสุด 3 เรื่อง)
- ปุ่มคำถามด่วน เมนูหัวข้อด้านข้าง และปุ่มล้างแชท
- ฟอร์มส่งข้อความหาเจ้าหน้าที่ทางอีเมล (`apirak.gatruang@baycoms.com`)

## ไฟล์ในโปรเจกต์
```
helpbot/
├── app.py                    # โค้ดทั้งหมด
├── requirements.txt          # ไลบรารีที่ต้องติดตั้ง
├── secrets.toml.example      # ตัวอย่างการตั้งค่าอีเมล
└── .streamlit/
    └── secrets.toml          # ค่าจริง (สร้างเอง เฉพาะเมื่อต้องการส่งเมลจากหน้าเว็บ)
```

## วิธีรัน
ต้องมี Python 3.10 ขึ้นไป เปิด Terminal ในโฟลเดอร์โปรเจกต์

**Windows (PowerShell หรือ Command Prompt)**
```bash
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m streamlit run app.py
```

**macOS / Linux**
```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py
```

จากนั้นเปิด http://localhost:8501 (ปกติเบราว์เซอร์จะเปิดให้เอง) และหยุดโปรแกรมด้วย `Ctrl + C`

ครั้งต่อไปรันเฉพาะคำสั่งบรรทัดสุดท้าย

## ตั้งค่าการส่งอีเมล (ไม่บังคับ)
ถ้าไม่ตั้งค่า ฟอร์มจะเปิดโปรแกรมอีเมลของผู้ใช้ให้กดส่งเอง

ถ้าต้องการส่งจากหน้าเว็บ ให้สร้างไฟล์ `.streamlit/secrets.toml`

```toml
[smtp]
host = "smtp.example.com"    # ถามฝ่าย IT
port = 587                   # 587 = STARTTLS, 465 = SSL
user = "sender@example.com"  # บัญชีที่ใช้ส่ง
password = "your-password"
```

- ห้าม commit ไฟล์นี้ขึ้น git ให้เพิ่ม `.streamlit/secrets.toml` ใน `.gitignore`
- ถ้าเป็น Microsoft 365 ให้แจ้ง IT ว่าใช้ SMTP AUTH แบบรหัสผ่าน ซึ่ง Microsoft จะปิดเป็นค่าเริ่มต้นสิ้นเดือนธันวาคม 2026

## การแก้ไขข้อมูล (ใน `app.py`)
| ต้องการแก้ | ตำแหน่ง |
|---|---|
| คำถามและคำตอบ | `RULES` |
| ปุ่มคำถามด่วน | `QUICK_TOPICS` |
| อีเมลปลายทาง | `CONTACT_EMAIL` |
| ข้อความทักทาย / ตอบไม่ได้ | `GREETING` / `FALLBACK` |

เพิ่มหมวดใหม่โดยคัดลอกรูปแบบนี้ไปใส่ใน `RULES`

```python
"จัดส่ง": {
    "icon": "🚚",
    "question": "ส่งกี่วัน",
    "keywords": ["จัดส่ง", "ส่งของ", "กี่วัน"],
    "answer": "จัดส่งภายใน 3 วันทำการครับ",
},
```

## ก่อนใช้งานจริง
ราคา โปรโมชัน เงื่อนไขคืนเงิน เบอร์โทร LINE และที่อยู่ใน `RULES` **เป็นข้อมูลตัวอย่าง** ต้องแก้ให้ตรงกับของจริง
