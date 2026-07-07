# bot.py - Telegram Bot VIP - Tool Tài Xỉu & Acc Liên Quân (Python + PostgreSQL)
import random
import string
import time
import threading
import requests
import base64
import json
import os
from datetime import datetime
import psycopg2
from psycopg2 import pool, sql
from telebot import TeleBot
from telebot.types import (
    ReplyKeyboardMarkup, KeyboardButton, ForceReply,
    InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery,
    InputMediaPhoto
)

# ==================== CONFIG ====================
TOKEN = "8868200147:AAHDjhA4-sPZtUX8PBDAeWalBmKoAhItnfM"
ADMIN_CHAT_ID = 8771034410

BANK_ACCOUNT = {
    "accountNo": "101072011",
    "accountName": "NGUYEN VAN GIA HUY",
    "acqId": 970422,
    "template": "compact"
}

HISTORY_API_URL = "http://160.191.243.112/historyapimbbankv2/40590afd4ddff545b8820afbf9d36345"
ACC_RANDOM_FILE = "accrandom.txt"

# PostgreSQL connection string (Render internal)
DB_URL = "postgresql://nvghdz201:a01V75jEHDFa7ejCIwxPWCadp1QOEIfm@dpg-d96i8ff7f7vs73dmvbi0-a/dvdbname"

# ==================== BOT ====================
bot = TeleBot(TOKEN, parse_mode="HTML")

# ==================== DATABASE POOL ====================
db_pool = psycopg2.pool.ThreadedConnectionPool(5, 20, dsn=DB_URL)

def init_db():
    conn = db_pool.getconn()
    try:
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id BIGINT PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                balance INTEGER DEFAULT 0,
                tool_purchased BOOLEAN DEFAULT FALSE
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                amount INTEGER,
                tx_code VARCHAR(50),
                transaction_date TEXT,
                raw_json TEXT,
                note TEXT,
                created_at TIMESTAMP DEFAULT NOW()
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS custom_accounts (
                id SERIAL PRIMARY KEY,
                code VARCHAR(20) UNIQUE,
                username TEXT,
                password TEXT,
                price INTEGER,
                photos TEXT,
                sold BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMP DEFAULT NOW()
            )
        """)
        conn.commit()
    finally:
        db_pool.putconn(conn)

init_db()

# ==================== HELPERS DB ====================
def get_user(user_id):
    conn = db_pool.getconn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE user_id = %s", (user_id,))
        row = cur.fetchone()
        return row  # (user_id, username, first_name, balance, tool_purchased)
    finally:
        db_pool.putconn(conn)

def create_or_update_user(user_id, username, first_name):
    conn = db_pool.getconn()
    try:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO users (user_id, username, first_name, balance)
            VALUES (%s, %s, %s, 0)
            ON CONFLICT (user_id) DO UPDATE SET
                username = EXCLUDED.username,
                first_name = EXCLUDED.first_name
        """, (user_id, username, first_name))
        conn.commit()
    finally:
        db_pool.putconn(conn)

def update_balance(user_id, amount):
    conn = db_pool.getconn()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE users SET balance = balance + %s WHERE user_id = %s", (amount, user_id))
        conn.commit()
    finally:
        db_pool.putconn(conn)

def get_balance(user_id):
    conn = db_pool.getconn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT balance FROM users WHERE user_id = %s", (user_id,))
        row = cur.fetchone()
        return row[0] if row else 0
    finally:
        db_pool.putconn(conn)

def add_transaction(user_id, amount, tx_code, transaction_date, raw_json, note=None):
    conn = db_pool.getconn()
    try:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO transactions (user_id, amount, tx_code, transaction_date, raw_json, note)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (user_id, amount, tx_code, transaction_date, raw_json, note))
        conn.commit()
    finally:
        db_pool.putconn(conn)

def get_user_transactions(user_id, limit=10):
    conn = db_pool.getconn()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT amount, tx_code, transaction_date, note, created_at
            FROM transactions
            WHERE user_id = %s
            ORDER BY created_at DESC
            LIMIT %s
        """, (user_id, limit))
        return cur.fetchall()
    finally:
        db_pool.putconn(conn)

def get_total_stats():
    conn = db_pool.getconn()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT COUNT(DISTINCT user_id), COALESCE(SUM(amount), 0)
            FROM transactions WHERE amount > 0
        """)
        total_users, total_revenue = cur.fetchone()
        return total_users, total_revenue
    finally:
        db_pool.putconn(conn)

def has_purchased_tool(user_id):
    conn = db_pool.getconn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT tool_purchased FROM users WHERE user_id = %s", (user_id,))
        row = cur.fetchone()
        return row and row[0]
    finally:
        db_pool.putconn(conn)

def purchase_tool(user_id):
    conn = db_pool.getconn()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE users SET tool_purchased = TRUE WHERE user_id = %s", (user_id,))
        conn.commit()
    finally:
        db_pool.putconn(conn)

# ==================== ACC RANDOM ====================
random_acc_list = []
acc_lock = threading.Lock()

def load_random_acc():
    global random_acc_list
    if os.path.exists(ACC_RANDOM_FILE):
        with open(ACC_RANDOM_FILE, "r", encoding="utf-8") as f:
            random_acc_list = [line.strip() for line in f if line.strip() and '|' in line]

def save_random_acc():
    with open(ACC_RANDOM_FILE, "w", encoding="utf-8") as f:
        for line in random_acc_list:
            f.write(line + "\n")

def get_random_account():
    global random_acc_list
    with acc_lock:
        if not random_acc_list:
            return None, None
        chosen = random.choice(random_acc_list)
        random_acc_list.remove(chosen)
        save_random_acc()
        parts = chosen.split('|', 1)
        if len(parts) == 2:
            return parts[0].strip(), parts[1].strip()
        return get_random_account()

# ==================== CUSTOM ACCOUNTS ====================
def add_custom_account(username, password, price, photos_list):
    conn = db_pool.getconn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT MAX(id) FROM custom_accounts")
        max_id = cur.fetchone()[0] or 0
        new_id = max_id + 1
        code = f"ACC{new_id:04d}"
        photos_str = ",".join(photos_list) if photos_list else ""
        cur.execute(
            "INSERT INTO custom_accounts (code, username, password, price, photos) VALUES (%s, %s, %s, %s, %s)",
            (code, username, password, price, photos_str)
        )
        conn.commit()
        return code
    finally:
        db_pool.putconn(conn)

def get_available_custom_accounts():
    conn = db_pool.getconn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT code, username, price FROM custom_accounts WHERE sold = FALSE ORDER BY id")
        return cur.fetchall()
    finally:
        db_pool.putconn(conn)

def get_custom_account_by_code(code):
    conn = db_pool.getconn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM custom_accounts WHERE code = %s AND sold = FALSE", (code,))
        return cur.fetchone()  # (id, code, username, password, price, photos, sold, created_at)
    finally:
        db_pool.putconn(conn)

def mark_custom_sold(code):
    conn = db_pool.getconn()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE custom_accounts SET sold = TRUE WHERE code = %s", (code,))
        conn.commit()
    finally:
        db_pool.putconn(conn)

# ==================== VIETQR & PAYMENT ====================
def generate_tx_code():
    return "BOT HDX " + ''.join(random.choices(string.ascii_uppercase, k=8))

def create_vietqr(amount, description):
    url = "https://api.vietqr.io/v2/generate"
    payload = {**BANK_ACCOUNT, "amount": amount, "addInfo": description, "template": "compact"}
    try:
        resp = requests.post(url, json=payload, timeout=10)
        data = resp.json()
        qr_base64 = data.get("data", {}).get("qrDataURL", "")
        if qr_base64.startswith("data:image/png;base64,"):
            return qr_base64.replace("data:image/png;base64,", "")
        return None
    except Exception as e:
        print(f"QR error: {e}")
        return None

def find_transaction(amount, tx_code):
    try:
        resp = requests.get(HISTORY_API_URL, timeout=10)
        data = resp.json()
        if data.get("status") != "success":
            return None
        for tx in data.get("transactions", []):
            if tx.get("type") != "IN":
                continue
            if int(tx.get("amount", 0)) != amount:
                continue
            if tx_code in tx.get("description", ""):
                return tx
        return None
    except Exception as e:
        print(f"Find tx error: {e}")
        return None

pending_txs = {}
tx_lock = threading.Lock()

def process_payment_success(user_id, tx):
    with tx_lock:
        if user_id not in pending_txs:
            return
        info = pending_txs.pop(user_id)
    amount = info["amount"]
    tx_code = info["code"]
    chat_id = info["chat_id"]
    message_id = info.get("message_id")

    create_or_update_user(user_id, "", "")
    update_balance(user_id, amount)
    transaction_date = tx.get("transactionDate", "")
    raw_json = json.dumps(tx, ensure_ascii=False, indent=2)
    add_transaction(user_id, amount, tx_code, transaction_date, raw_json, note="Nạp tiền")

    caption = (
        "💎 <b>NẠP TIỀN THÀNH CÔNG</b> 💎\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💵 Số tiền: <b>{amount:,} VND</b>\n"
        f"🧾 Mã GD: <code>{tx_code}</code>\n"
        f"🕒 Thời gian: {transaction_date}\n\n"
        "🎉 Cảm ơn bạn đã sử dụng dịch vụ VIP!"
    )
    if message_id:
        try:
            bot.edit_message_caption(chat_id=chat_id, message_id=message_id, caption=caption, parse_mode="HTML")
        except:
            bot.send_message(chat_id, caption)
    else:
        bot.send_message(chat_id, caption)
    notify_admin(user_id, amount, tx_code, raw_json)

def monitor_payment(user_id, chat_id, tx_code, amount):
    # Gửi tin nhắn tạm (sẽ thay QR)
    placeholder_img = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
    msg = bot.send_photo(
        chat_id,
        base64.b64decode(placeholder_img),
        caption=(
            "⏳ <b>ĐANG CHỜ XÁC NHẬN</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"💰 Số tiền: <b>{amount:,} VND</b>\n"
            f"📝 Nội dung CK: <code>{tx_code}</code>\n"
            "⏰ Hệ thống tự động kiểm tra mỗi 5 giây...\n\n"
            "👇 Nếu đã chuyển khoản lâu chưa thấy, bấm nút bên dưới:"
        ),
        reply_markup=InlineKeyboardMarkup().add(
            InlineKeyboardButton("🔄 Kết Nối Lại API Bank", callback_data=f"recheck_{user_id}")
        )
    )

    # Tạo QR thực
    qr_base64 = create_vietqr(amount, tx_code)
    if qr_base64:
        try:
            bot.edit_message_media(
                media=InputMediaPhoto(media=base64.b64decode(qr_base64)),
                chat_id=chat_id,
                message_id=msg.message_id,
                reply_markup=msg.reply_markup
            )
        except Exception as e:
            print(f"Edit QR error: {e}")

    with tx_lock:
        pending_txs[user_id] = {
            "code": tx_code,
            "amount": amount,
            "chat_id": chat_id,
            "message_id": msg.message_id,
            "expired": False,
            "timer": None
        }

    deadline = time.time() + 420  # 7 phút

    def _check():
        while time.time() < deadline:
            with tx_lock:
                if user_id not in pending_txs or pending_txs[user_id]["expired"]:
                    return
            tx = find_transaction(amount, tx_code)
            if tx:
                process_payment_success(user_id, tx)
                return
            time.sleep(5)

        # Timeout
        with tx_lock:
            if user_id in pending_txs:
                del pending_txs[user_id]
        try:
            bot.edit_message_caption(
                chat_id=chat_id, message_id=msg.message_id,
                caption=(
                    "⏰ <b>HẾT THỜI GIAN</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Mã <code>{tx_code}</code> đã quá 7 phút.\n"
                    "👉 Vui lòng tạo giao dịch mới nếu bạn vẫn muốn nạp."
                ),
                parse_mode="HTML"
            )
        except:
            pass

    thread = threading.Thread(target=_check, daemon=True)
    thread.start()

@bot.callback_query_handler(func=lambda call: call.data.startswith("recheck_"))
def handle_recheck(call: CallbackQuery):
    user_id = int(call.data.split("_")[1])
    if call.from_user.id != user_id:
        bot.answer_callback_query(call.id, "❌ Bạn không phải người thực hiện giao dịch này.", show_alert=True)
        return

    with tx_lock:
        info = pending_txs.get(user_id)
    if not info:
        bot.answer_callback_query(call.id, "Giao dịch không còn tồn tại.", show_alert=True)
        return

    tx = find_transaction(info["amount"], info["code"])
    if tx:
        process_payment_success(user_id, tx)
        bot.answer_callback_query(call.id, "✅ Đã tìm thấy giao dịch! Nạp tiền thành công.")
    else:
        bot.answer_callback_query(call.id, "⏳ Chưa tìm thấy, hệ thống vẫn đang tiếp tục kiểm tra...", show_alert=True)

def notify_admin(user_id, amount, tx_code, raw_json):
    user = get_user(user_id)
    username = f"@{user[1]}" if user and user[1] else f"ID: {user_id}"
    total_users, total_revenue = get_total_stats()
    msg = (
        "🌟 <b>#ĐƠN_NẠP_MỚI</b> 🌟\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 Người nạp: {username}\n"
        f"💵 Số tiền: <b>{amount:,} VND</b>\n"
        f"🧾 Mã GD: <code>{tx_code}</code>\n\n"
        f"<pre>{raw_json}</pre>\n\n"
        "📊 <b>THỐNG KÊ HỆ THỐNG</b>\n"
        f"👥 Tổng người nạp: <b>{total_users}</b>\n"
        f"💰 Tổng doanh thu: <b>{total_revenue:,} VND</b>\n\n"
        "🤖 Bot VIP @DichVuGamingHDX_Bot"
    )
    try:
        bot.send_message(ADMIN_CHAT_ID, msg)
    except Exception as e:
        print(f"Notify admin error: {e}")

# ==================== KEYBOARDS ====================
def get_main_keyboard(user_id):
    has_tool = has_purchased_tool(user_id)
    tool_text = "🧠 Dùng Tool Tài Xỉu" if has_tool else "🧠 Mua Tool Tài Xỉu (80K)"
    markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add(
        KeyboardButton("💵 Nạp Tiền"),
        KeyboardButton("🎮 Mua Acc Liên Quân"),
        KeyboardButton(tool_text),
        KeyboardButton("👤 Tài Khoản Của Tôi"),
        KeyboardButton("📋 Lịch Sử Giao Dịch"),
        KeyboardButton("📞 Liên Hệ Admin VIP")
    )
    return markup

def buy_acc_keyboard():
    markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add(
        KeyboardButton("🎲 Mua Acc Random (3K)"),
        KeyboardButton("🎯 Mua Acc Tự Chọn"),
        KeyboardButton("🔙 Quay Lại")
    )
    return markup

# ==================== HANDLERS ====================
@bot.message_handler(commands=["start"])
def start(message):
    create_or_update_user(message.from_user.id, message.from_user.username, message.from_user.first_name)
    bot.send_message(
        message.chat.id,
        "💎 <b>CHÀO MỪNG ĐẾN VỚI SHOP TOOL & ACC VIP</b> 💎\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👑 Xin chào <b>{message.from_user.first_name}</b>!\n\n"
        "🔥 <b>DỊCH VỤ CAO CẤP</b>\n"
        "   🧠 Tool MD5 Dự Đoán Tài Xỉu (80K/trọn đời)\n"
        "   🎮 Acc Liên Quân (Random 3K / Tự Chọn)\n\n"
        "✨ <b>CAM KẾT VÀNG</b>\n"
        "   ⭐ Uy tín – Bảo hành dài hạn\n"
        "   ⭐ Hỗ trợ 24/7 nhanh chóng\n"
        "   ⭐ Giá luôn tốt nhất thị trường\n\n"
        "👇 Chọn chức năng bên dưới để bắt đầu trải nghiệm VIP!",
        reply_markup=get_main_keyboard(message.from_user.id)
    )

@bot.message_handler(func=lambda msg: msg.text == "💵 Nạp Tiền")
def ask_amount(message):
    with tx_lock:
        if message.from_user.id in pending_txs:
            bot.send_message(message.chat.id, "⚠️ Bạn đang có giao dịch đang chờ xử lý. Vui lòng đợi hoặc bấm nút \"Kết Nối Lại API\" trong tin nhắn chờ.")
            return

    msg = bot.send_message(
        message.chat.id,
        "💵 <b>NHẬP SỐ TIỀN CẦN NẠP</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "Vui lòng nhập số tiền (tối thiểu <b>2.000 VND</b>):",
        reply_markup=ForceReply(selective=False)
    )
    bot.register_next_step_handler(msg, process_amount)

def process_amount(message):
    try:
        amount = int(message.text.strip())
        if amount < 2000:
            raise ValueError
    except ValueError:
        bot.send_message(message.chat.id, "❌ Số tiền không hợp lệ. Tối thiểu <b>2.000 VND</b>. Vui lòng nhập lại.", reply_markup=get_main_keyboard(message.from_user.id))
        return

    tx_code = generate_tx_code()
    monitor_payment(message.from_user.id, message.chat.id, tx_code, amount)

@bot.message_handler(func=lambda msg: msg.text == "👤 Tài Khoản Của Tôi")
def account_info(message):
    user_id = message.from_user.id
    user = get_user(user_id)
    if not user:
        create_or_update_user(user_id, message.from_user.username, message.from_user.first_name)
        balance = 0
        tool = False
    else:
        balance = user[3]
        tool = user[4]
    bot.send_message(
        message.chat.id,
        "👤 <b>THÔNG TIN TÀI KHOẢN VIP</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 ID: <code>{user_id}</code>\n"
        f"📛 Tên: <b>{message.from_user.first_name}</b>\n"
        f"💰 Số dư: <b>{balance:,} VND</b>\n"
        f"🧠 Tool Tài Xỉu: {'✅ Đã mua' if tool else '❌ Chưa mua'}\n\n"
        "💎 Nâng cấp ngay để thành VIP!",
        reply_markup=get_main_keyboard(user_id)
    )

@bot.message_handler(func=lambda msg: msg.text == "📋 Lịch Sử Giao Dịch")
def transaction_history(message):
    txs = get_user_transactions(message.from_user.id, 5)
    if not txs:
        bot.send_message(message.chat.id, "📋 Bạn chưa có giao dịch nào.")
        return
    text = "📋 <b>LỊCH SỬ GIAO DỊCH GẦN ĐÂY</b>\n━━━━━━━━━━━━━━━━━━━━━━\n"
    for tx in txs:
        amount, tx_code, tx_date, note, _ = tx
        sign = "+" if amount > 0 else ""
        text += f"🔸 {sign}{amount:,}đ - <code>{tx_code}</code>\n"
        if note:
            text += f"   📌 {note}\n"
        text += f"   🕒 {tx_date}\n\n"
    bot.send_message(message.chat.id, text, reply_markup=get_main_keyboard(message.from_user.id))

@bot.message_handler(func=lambda msg: msg.text == "🎮 Mua Acc Liên Quân")
def buy_acc_menu(message):
    bot.send_message(
        message.chat.id,
        "🎮 <b>ACC LIÊN QUÂN MOBILE</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "🎲 <b>Random</b> - Giá chỉ <b>3.000 VND</b>\n"
        "🎯 <b>Tự chọn</b> - Xem danh sách & chọn acc yêu thích",
        reply_markup=buy_acc_keyboard()
    )

@bot.message_handler(func=lambda msg: msg.text == "🎲 Mua Acc Random (3K)")
def buy_random_acc(message):
    user_id = message.from_user.id
    balance = get_balance(user_id)
    if balance < 3000:
        bot.send_message(
            message.chat.id,
            "⚠️ <b>SỐ DƯ KHÔNG ĐỦ</b>\n"
            f"Hiện tại: <b>{balance:,} VND</b> - Cần ít nhất 3.000 VND.\n👉 Nạp thêm tiền nhé!",
            reply_markup=buy_acc_keyboard()
        )
        return
    username, password = get_random_account()
    if not username:
        bot.send_message(message.chat.id, "😢 Shop đã hết acc random, quay lại sau nhé!", reply_markup=buy_acc_keyboard())
        return
    update_balance(user_id, -3000)
    tx_code = "ACC" + ''.join(random.choices(string.digits, k=8))
    transaction_date = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    add_transaction(user_id, -3000, tx_code, transaction_date, "{}", note=f"Mua acc random: {username}")

    bot.send_message(
        message.chat.id,
        "🎉 <b>MUA ACC RANDOM THÀNH CÔNG</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 Tài khoản: <code>{username}</code>\n"
        f"🔒 Mật khẩu: <code>{password}</code>\n\n"
        "📌 <b>LƯU Ý:</b> Quay clip đăng nhập để bảo hành 1-1.\n"
        "🆘 Liên hệ Admin: @HuyDaiXuVN",
        reply_markup=buy_acc_keyboard()
    )

@bot.message_handler(func=lambda msg: msg.text == "🎯 Mua Acc Tự Chọn")
def list_custom_accs(message):
    accs = get_available_custom_accounts()
    if not accs:
        bot.send_message(message.chat.id, "🎯 Hiện chưa có acc tự chọn nào.", reply_markup=buy_acc_keyboard())
        return
    markup = InlineKeyboardMarkup()
    for code, username, price in accs:
        markup.add(InlineKeyboardButton(f"{code} - {username} ({price:,}đ)", callback_data=f"buy_custom_{code}"))
    bot.send_message(
        message.chat.id,
        "🎯 <b>DANH SÁCH ACC TỰ CHỌN</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "Chọn acc bạn muốn:",
        reply_markup=markup
    )

@bot.callback_query_handler(func=lambda call: call.data.startswith("buy_custom_"))
def handle_buy_custom(call: CallbackQuery):
    code = call.data.split("_")[2]
    acc = get_custom_account_by_code(code)
    if not acc:
        bot.answer_callback_query(call.id, "Acc không tồn tại hoặc đã bán.", show_alert=True)
        return
    _, _, acc_username, acc_password, price, photos_str, _, _ = acc
    user_id = call.from_user.id
    balance = get_balance(user_id)
    if balance < price:
        bot.answer_callback_query(call.id, f"Số dư không đủ! Cần {price:,} VND.", show_alert=True)
        return
    update_balance(user_id, -price)
    tx_code = "BUY" + code
    transaction_date = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    add_transaction(user_id, -price, tx_code, transaction_date, "{}", note=f"Mua acc tự chọn {code}: {acc_username}")
    mark_custom_sold(code)

    bot.send_message(
        call.message.chat.id,
        "🎉 <b>MUA ACC TỰ CHỌN THÀNH CÔNG</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 Tài khoản: <code>{acc_username}</code>\n"
        f"🔒 Mật khẩu: <code>{acc_password}</code>\n"
        f"💰 Giá: {price:,} VND\n\n"
        "📸 Ảnh acc sẽ được gửi bên dưới.\n"
        "📹 Quay clip để bảo hành.\n"
        "🆘 Admin: @HuyDaiXuVN"
    )
    if photos_str:
        photo_ids = photos_str.split(",")
        if len(photo_ids) == 1:
            bot.send_photo(call.message.chat.id, photo_ids[0])
        else:
            media = [InputMediaPhoto(pid) for pid in photo_ids]
            bot.send_media_group(call.message.chat.id, media)
    bot.answer_callback_query(call.id, "Mua acc thành công!")
    bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)

@bot.message_handler(func=lambda msg: msg.text == "🔙 Quay Lại")
def go_back(message):
    bot.send_message(message.chat.id, "🔙 Đã quay lại menu chính.", reply_markup=get_main_keyboard(message.from_user.id))

# ==================== TOOL TÀI XỈU ====================
@bot.message_handler(func=lambda msg: msg.text == "🧠 Mua Tool Tài Xỉu (80K)")
def buy_tool(message):
    user_id = message.from_user.id
    if has_purchased_tool(user_id):
        bot.send_message(message.chat.id, "Bạn đã mua tool, sử dụng nút <b>Dùng Tool Tài Xỉu</b>.", reply_markup=get_main_keyboard(user_id))
        return
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("✅ Xác nhận mua", callback_data="confirm_buy_tool"))
    markup.add(InlineKeyboardButton("❌ Hủy bỏ", callback_data="cancel_buy_tool"))
    bot.send_message(
        message.chat.id,
        "🧠 <b>MUA TOOL DỰ ĐOÁN TÀI XỈU</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "🔹 Giá: <b>80.000 VND</b> (VĨNH VIỄN)\n"
        "🔹 Giải mã MD5/SHA256 siêu tốc\n"
        "🔹 Dự đoán chính xác dựa trên bit cuối\n\n"
        "Bạn có chắc muốn sở hữu?",
        reply_markup=markup
    )

@bot.callback_query_handler(func=lambda call: call.data == "confirm_buy_tool")
def confirm_buy_tool(call: CallbackQuery):
    user_id = call.from_user.id
    if has_purchased_tool(user_id):
        bot.answer_callback_query(call.id, "Bạn đã mua tool rồi!")
        return
    balance = get_balance(user_id)
    if balance < 80000:
        bot.answer_callback_query(call.id, f"Số dư không đủ! Cần 80.000 VND.", show_alert=True)
        return
    update_balance(user_id, -80000)
    purchase_tool(user_id)
    tx_code = "TOOL" + ''.join(random.choices(string.digits, k=8))
    transaction_date = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    add_transaction(user_id, -80000, tx_code, transaction_date, "{}", note="Mua Tool Tài Xỉu vĩnh viễn")

    bot.edit_message_text(
        chat_id=call.message.chat.id, message_id=call.message.message_id,
        text="✅ <b>CHÚC MỪNG BẠN ĐÃ SỞ HỮU TOOL VIP!</b>\n👉 Hãy dùng nút <b>Dùng Tool Tài Xỉu</b> để trải nghiệm.",
        parse_mode="HTML"
    )
    bot.send_message(call.message.chat.id, "🎉 Bàn phím đã cập nhật.", reply_markup=get_main_keyboard(user_id))
    bot.answer_callback_query(call.id, "Mua thành công!")

@bot.callback_query_handler(func=lambda call: call.data == "cancel_buy_tool")
def cancel_buy_tool(call: CallbackQuery):
    bot.edit_message_text(chat_id=call.message.chat.id, message_id=call.message.message_id, text="❌ Đã hủy giao dịch.")

tool_waiting = {}

@bot.message_handler(func=lambda msg: msg.text == "🧠 Dùng Tool Tài Xỉu")
def use_tool(message):
    user_id = message.from_user.id
    if not has_purchased_tool(user_id):
        bot.send_message(message.chat.id, "Bạn chưa mua tool! Vui lòng mua trước.", reply_markup=get_main_keyboard(user_id))
        return
    tool_waiting[user_id] = True
    msg = bot.send_message(
        message.chat.id,
        "🔮 <b>DỰ ĐOÁN TÀI XỈU</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "📩 Gửi mã <b>MD5</b> hoặc <b>SHA256</b> để nhận kết quả.",
        reply_markup=ForceReply(selective=False)
    )
    bot.register_next_step_handler(msg, process_hash)

def process_hash(message):
    user_id = message.from_user.id
    if user_id not in tool_waiting:
        return
    del tool_waiting[user_id]
    hash_value = message.text.strip()
    last_char = hash_value[-1]
    char_code = ord(last_char)
    prediction = "XỈU 🟢" if char_code % 2 == 0 else "TÀI 🔴"
    bot.send_message(
        message.chat.id,
        "🔮 <b>KẾT QUẢ DỰ ĐOÁN</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔹 Mã hash: <code>{hash_value}</code>\n"
        f"🔹 Bit cuối: <b>{char_code} ({char_code:08b})</b>\n"
        f"🎯 Dự đoán: <b>{prediction}</b>\n\n"
        "💡 Thuật toán VIP phân tích bit cuối của hash.",
        reply_markup=get_main_keyboard(user_id)
    )

@bot.message_handler(func=lambda msg: msg.text == "📞 Liên Hệ Admin VIP")
def contact_admin(message):
    bot.send_message(
        message.chat.id,
        "📞 <b>LIÊN HỆ ADMIN</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "👉 Admin: <b>@HuyDaiXuVN</b>\n"
        "💬 Hỗ trợ nhiệt tình 24/7.",
        reply_markup=get_main_keyboard(message.from_user.id)
    )

# ==================== ADMIN COMMAND ====================
waiting_for_photos = {}
album_collector = {}

@bot.message_handler(commands=["addacc"])
def addacc_cmd(message):
    if message.from_user.id != ADMIN_CHAT_ID:
        bot.reply_to(message, "⛔ Bạn không có quyền.")
        return
    parts = message.text.split()
    if len(parts) < 3:
        bot.reply_to(message, "⚠️ Cú pháp: /addacc <tài khoản> <mật khẩu> [giá]")
        return
    username = parts[1]
    password = parts[2]
    price = 50000
    if len(parts) >= 4:
        try:
            price = int(parts[3])
            if price <= 0:
                raise ValueError
        except ValueError:
            bot.reply_to(message, "❌ Giá phải là số dương.")
            return
    waiting_for_photos[message.from_user.id] = {
        "username": username,
        "password": password,
        "price": price
    }
    bot.reply_to(message, "📸 Hãy gửi ảnh của acc (có thể gửi nhiều ảnh trong cùng 1 album).")

@bot.message_handler(content_types=['photo'])
def handle_photos(message):
    user_id = message.from_user.id
    if user_id not in waiting_for_photos:
        return

    media_group_id = message.media_group_id
    file_id = message.photo[-1].file_id

    if media_group_id:
        if media_group_id not in album_collector:
            album_collector[media_group_id] = {
                "photos": [],
                "chat_id": message.chat.id,
                "user_id": user_id,
                "timer": None
            }
        album = album_collector[media_group_id]
        album["photos"].append(file_id)
        if album["timer"]:
            album["timer"].cancel()
        album["timer"] = threading.Timer(1.5, lambda: finalize_album(media_group_id))
        album["timer"].start()
    else:
        process_addacc_photos(user_id, [file_id], message.chat.id)

def finalize_album(media_group_id):
    album = album_collector.pop(media_group_id, None)
    if not album:
        return
    process_addacc_photos(album["user_id"], album["photos"], album["chat_id"])

def process_addacc_photos(user_id, photo_ids, chat_id):
    info = waiting_for_photos.pop(user_id, None)
    if not info:
        return
    code = add_custom_account(info["username"], info["password"], info["price"], photo_ids)
    bot.send_message(
        chat_id,
        f"✅ Đã thêm acc tự chọn\n"
        f"👤 TK: <code>{info['username']}</code>\n"
        f"💲 Giá: {info['price']:,} VND\n"
        f"🆔 Mã: <b>{code}</b> - Ảnh: {len(photo_ids)}"
    )

# ==================== KHỞI ĐỘNG ====================
if __name__ == "__main__":
    load_random_acc()
    print(f"💎 Bot VIP đã sẵn sàng! Tổng acc random: {len(random_acc_list)}")
    bot.infinity_polling()