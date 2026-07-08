# bot.py - Bot Telegram VIP + Flask keep-alive (API Web PHP, tối ưu tốc độ)
import random
import string
import time
import threading
import requests
import base64
import json
import os
from datetime import datetime
import tempfile

from telebot import TeleBot, apihelper
from telebot.types import (
    ReplyKeyboardMarkup, KeyboardButton, ForceReply,
    InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery,
    InputMediaPhoto
)

# ---------- Flask web server ----------
from flask import Flask

flask_app = Flask(__name__)

@flask_app.route('/')
def home():
    return 'Bot is alive!'

@flask_app.route('/ping')
def ping():
    return 'pong'

def run_flask():
    port = int(os.environ.get('PORT', 5000))
    flask_app.run(host='0.0.0.0', port=port, debug=False, use_reloader=False)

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
API_URL = "https://data.phammemtaixiu.site"   # Web PHP của bạn
API_KEY = "supersecretkey123"                  # Phải khớp API_SECRET trong PHP
HEADERS = {"X-API-Key": API_KEY, "Content-Type": "application/json"}

# Tối ưu Telebot: giảm timeout, tăng luồng
apihelper.SESSION_TIME_TO_LIVE = 5  # giây
bot = TeleBot(TOKEN, parse_mode="HTML", num_threads=8, threaded=True)

# ==================== API HELPERS (có retry) ====================
def api_call(method, url, **kwargs):
    """Gọi API với retry đơn giản, trả về response hoặc None."""
    max_retries = 3
    for attempt in range(max_retries):
        try:
            if method == 'GET':
                resp = requests.get(url, headers=HEADERS, timeout=10, **kwargs)
            elif method == 'POST':
                resp = requests.post(url, headers=HEADERS, timeout=10, **kwargs)
            else:
                return None
            if resp.status_code < 500:
                return resp
            # Lỗi server 5xx, thử lại
            time.sleep(1)
        except Exception as e:
            if attempt == max_retries - 1:
                print(f"API call failed after {max_retries} attempts: {url} - {e}")
                return None
            time.sleep(1)
    return None

def get_user(user_id):
    resp = api_call('GET', f"{API_URL}/api/user/{user_id}")
    if resp and resp.status_code == 200:
        data = resp.json()
        return (data["user_id"], data.get("username"), data.get("first_name"), data["balance"], data["tool_purchased"])
    return None

def create_or_update_user(user_id, username, first_name):
    api_call('POST', f"{API_URL}/api/user", json={
        "user_id": user_id,
        "username": username,
        "first_name": first_name
    })

def update_balance(user_id, amount):
    resp = api_call('POST', f"{API_URL}/api/user/{user_id}/balance", json={"amount": amount})
    if resp and resp.status_code == 200:
        return resp.json()["balance"]
    return None

def get_balance(user_id):
    user = get_user(user_id)
    return user[3] if user else 0

def add_transaction(user_id, amount, tx_code, transaction_date, raw_json, note=None):
    api_call('POST', f"{API_URL}/api/transaction", json={
        "user_id": user_id,
        "amount": amount,
        "tx_code": tx_code,
        "transaction_date": transaction_date,
        "raw_json": raw_json,
        "note": note
    })

def get_user_transactions(user_id, limit=10):
    resp = api_call('GET', f"{API_URL}/api/transactions/{user_id}?limit={limit}")
    if resp and resp.status_code == 200:
        txs = resp.json()
        return [(tx["amount"], tx["tx_code"], tx["transaction_date"], tx.get("note"), tx["created_at"]) for tx in txs]
    return []

def get_total_stats():
    resp = api_call('GET', f"{API_URL}/api/stats")
    if resp and resp.status_code == 200:
        data = resp.json()
        return data["total_users"], data["total_revenue"]
    return 0, 0

def has_purchased_tool(user_id):
    resp = api_call('GET', f"{API_URL}/api/user/{user_id}/tool")
    if resp and resp.status_code == 200:
        return resp.json()["tool_purchased"]
    return False

def purchase_tool(user_id):
    api_call('POST', f"{API_URL}/api/user/{user_id}/tool/purchase")

def get_random_account():
    resp = api_call('POST', f"{API_URL}/api/account/random")
    if resp and resp.status_code == 200:
        data = resp.json()
        return data["username"], data["password"]
    return None, None

def add_custom_account(username, password, price, photos_list):
    files = [("photos", (f"photo_{i}.jpg", open(p, "rb"), "image/jpeg")) for i, p in enumerate(photos_list)]
    resp = api_call('POST', f"{API_URL}/api/account/custom",
                    data={"username": username, "password": password, "price": price},
                    files=files)
    for _, (_, f, _) in files:
        f.close()
    if resp and resp.status_code == 200:
        return resp.json()["code"]
    return None

def get_available_custom_accounts():
    resp = api_call('GET', f"{API_URL}/api/accounts/custom")
    if resp and resp.status_code == 200:
        return resp.json()
    return []

def buy_custom_account(code, user_id):
    resp = api_call('POST', f"{API_URL}/api/account/custom/buy",
                    json={"code": code, "user_id": user_id})
    if resp and resp.status_code == 200:
        return resp.json()
    return None

# ==================== VIETQR & PAYMENT (giữ nguyên) ====================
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
        f"💰 Số tiền: <b>{amount:,} VND</b>\n"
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
    placeholder = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
    msg = bot.send_photo(
        chat_id,
        base64.b64decode(placeholder),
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

    deadline = time.time() + 420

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
    text = "📋 <b>LỊCH SỬ GIAO DỊCH GẦN ĐÂY</b>\n" + "━"*30 + "\n"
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
    for acc in accs:
        code = acc["code"]
        username = acc["username"]
        price = acc["price"]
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
    user_id = call.from_user.id

    result = buy_custom_account(code, user_id)
    if not result:
        bot.answer_callback_query(call.id, "Acc không tồn tại, đã bán hoặc số dư không đủ.", show_alert=True)
        return

    username = result["username"]
    password = result["password"]
    photos = result["photos"]  # list filenames
    price = result["price"]

    bot.send_message(
        call.message.chat.id,
        "🎉 <b>MUA ACC TỰ CHỌN THÀNH CÔNG</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👤 Tài khoản: <code>{username}</code>\n"
        f"🔒 Mật khẩu: <code>{password}</code>\n"
        f"💰 Giá: {price:,} VND\n\n"
        "📸 Ảnh acc sẽ được gửi bên dưới.\n"
        "📹 Quay clip để bảo hành.\n"
        "🆘 Admin: @HuyDaiXuVN"
    )

    # Gửi ảnh từ server
    if photos:
        media_urls = [f"{API_URL}/uploads/{p}" for p in photos]
        if len(media_urls) == 1:
            bot.send_photo(call.message.chat.id, media_urls[0])
        else:
            media_group = [InputMediaPhoto(url) for url in media_urls]
            bot.send_media_group(call.message.chat.id, media_group)

    bot.answer_callback_query(call.id, "Mua acc thành công!")
    bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)

@bot.message_handler(func=lambda msg: msg.text == "🔙 Quay Lại")
def go_back(message):
    bot.send_message(message.chat.id, "🔙 Đã quay lại menu chính.", reply_markup=get_main_keyboard(message.from_user.id))

# ==================== TOOL TÀI XỈU ====================
tool_waiting = {}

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

# ==================== ADMIN COMMANDS ====================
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

    # Tải ảnh từ Telegram về file tạm
    temp_files = []
    for file_id in photo_ids:
        try:
            file_info = bot.get_file(file_id)
            downloaded = bot.download_file(file_info.file_path)
            fd, tmp_path = tempfile.mkstemp(suffix=".jpg")
            with os.fdopen(fd, 'wb') as f:
                f.write(downloaded)
            temp_files.append(tmp_path)
        except Exception as e:
            print(f"Download photo error: {e}")

    code = add_custom_account(info["username"], info["password"], info["price"], temp_files)

    for f in temp_files:
        try:
            os.remove(f)
        except:
            pass

    if code:
        bot.send_message(chat_id, f"✅ Đã thêm acc tự chọn\n👤 TK: <code>{info['username']}</code>\n💲 Giá: {info['price']:,} VND\n🆔 Mã: <b>{code}</b> - Ảnh: {len(photo_ids)}")
    else:
        bot.send_message(chat_id, "❌ Lỗi khi thêm acc lên server.")

@bot.message_handler(commands=["lenhadmin"])
def lenhadmin_cmd(message):
    if message.from_user.id != ADMIN_CHAT_ID:
        bot.reply_to(message, "⛔ Bạn không có quyền.")
        return
    text = (
        "🔑 <b>DANH SÁCH LỆNH ADMIN</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "📌 /addacc &lt;tk&gt; &lt;mk&gt; [giá] - Thêm acc tự chọn kèm ảnh\n"
        "📌 /addmoney &lt;user_id&gt; &lt;số tiền&gt; - Cộng tiền cho user\n"
        "📌 /stats - Xem thống kê hệ thống\n"
        "📌 /lenhadmin - Xem danh sách lệnh này\n\n"
        "💡 Gửi ảnh sau lệnh /addacc để hoàn tất."
    )
    bot.reply_to(message, text)

@bot.message_handler(commands=["addmoney"])
def addmoney_cmd(message):
    if message.from_user.id != ADMIN_CHAT_ID:
        bot.reply_to(message, "⛔ Bạn không có quyền.")
        return
    parts = message.text.split()
    if len(parts) < 3:
        bot.reply_to(message, "⚠️ Cú pháp: /addmoney <user_id> <số tiền>")
        return
    try:
        user_id = int(parts[1])
        amount = int(parts[2])
    except ValueError:
        bot.reply_to(message, "❌ ID và số tiền phải là số.")
        return

    if amount <= 0:
        bot.reply_to(message, "❌ Số tiền phải dương.")
        return

    user = get_user(user_id)
    if not user:
        bot.reply_to(message, "❌ User không tồn tại trong hệ thống.")
        return

    new_balance = update_balance(user_id, amount)
    if new_balance is None:
        bot.reply_to(message, "❌ Lỗi cập nhật số dư.")
        return

    tx_code = "ADMIN" + ''.join(random.choices(string.digits, k=6))
    transaction_date = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    add_transaction(user_id, amount, tx_code, transaction_date, "{}", note=f"Admin thêm tiền: +{amount:,} VND")

    notify_msg = (
        f"✅ <b>Đã cộng {amount:,} VND</b> cho user <code>{user_id}</code>\n"
        f"💰 Số dư mới: <b>{new_balance:,} VND</b>\n"
        f"🧾 Mã giao dịch: <code>{tx_code}</code>"
    )
    bot.reply_to(message, notify_msg)

@bot.message_handler(commands=["stats"])
def stats_cmd(message):
    if message.from_user.id != ADMIN_CHAT_ID:
        bot.reply_to(message, "⛔ Bạn không có quyền.")
        return
    total_users, total_revenue = get_total_stats()
    text = (
        "📊 <b>THỐNG KÊ HỆ THỐNG</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 Tổng người đã nạp: <b>{total_users}</b>\n"
        f"💰 Tổng doanh thu: <b>{total_revenue:,} VND</b>\n\n"
        "🤖 Bot VIP @DichVuGamingHDX_Bot"
    )
    bot.reply_to(message, text)

# ==================== KHỞI ĐỘNG BOT & FLASK ====================
if __name__ == "__main__":
    # Khởi động Flask web server trong thread riêng
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()
    print("🌐 Flask keep-alive server started on port", os.environ.get('PORT', 5000))

    print("💎 Bot VIP đã sẵn sàng (API mode, tích hợp Flask)!")
    # Bắt đầu polling Telegram (chặn main thread)
    bot.infinity_polling(timeout=60, long_polling_timeout=30)