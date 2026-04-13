import sqlite3, qrcode, random, os, threading
from io import BytesIO
from datetime import datetime
from flask import Flask
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler

# ========== CONFIG ==========
BOT_TOKEN = "8627133333:AAEZt7gk-IaVYx2Rv1hqaqemTY07z89g1mY"
OWNER_ID = 8651588471
SUPPORT1 = "@sexyyboyhere"
SUPPORT2 = "@TITANXSELLER"

# ========== DATABASE ==========
conn = sqlite3.connect('/tmp/escrow.db', check_same_thread=False)
conn.execute('''CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, user TEXT, name TEXT, upi TEXT)''')
conn.execute('''CREATE TABLE IF NOT EXISTS deals (
    did TEXT PRIMARY KEY, seller_user TEXT, seller_id INTEGER, seller_name TEXT,
    buyer_id INTEGER, buyer_name TEXT, buyer_user TEXT,
    amt REAL, fee REAL, total REAL, product TEXT,
    admin_id INTEGER, admin_name TEXT, admin_upi TEXT, status TEXT
)''')
conn.execute('''CREATE TABLE IF NOT EXISTS admins (aid INTEGER PRIMARY KEY, upi TEXT, name TEXT)''')
conn.execute('''CREATE TABLE IF NOT EXISTS release_req (did TEXT PRIMARY KEY, upi TEXT, amt REAL)''')
conn.commit()

def save_user(uid, user, name):
    conn.execute('INSERT OR IGNORE INTO users VALUES (?,?,?,NULL)', (uid, user, name))
    conn.commit()
def set_upi(uid, upi):
    conn.execute('UPDATE users SET upi=? WHERE id=?', (upi, uid))
    conn.commit()
def get_upi(uid):
    r = conn.execute('SELECT upi FROM users WHERE id=?', (uid,)).fetchone()
    return r[0] if r else None
def calc_fee(amt):
    if amt <= 400: return 10
    elif amt <= 2000: return round(amt * 0.03)
    elif amt <= 5000: return round(amt * 0.035)
    else: return round(amt * 0.03)
def get_admin():
    a = conn.execute('SELECT aid, upi, name FROM admins ORDER BY RANDOM() LIMIT 1').fetchone()
    if not a:
        conn.execute('INSERT INTO admins VALUES (?,?,?)', (OWNER_ID, "owner@upi", "Owner"))
        conn.commit()
        return (OWNER_ID, "owner@upi", "Owner")
    return a
def make_qr(upi, name, amt):
    qr = qrcode.make(f"upi://pay?pa={upi}&pn={name}&am={amt}&cu=INR")
    bio = BytesIO()
    qr.save(bio, 'PNG')
    bio.seek(0)
    return bio

app = Application.builder().token(BOT_TOKEN).build()

async def start(update, context):
    uid = update.effective_user.id
    save_user(uid, update.effective_user.username, update.effective_user.first_name)
    msg = f"""🔥 TITAN X ESCROW

Welcome {update.effective_user.first_name}!

/deal @s amt product - Create
/claim ID - Claim
/accept - Accept
/reject - Reject
/paid - Paid
/delivered - Delivered
/confirm - Confirm
/release - Get paid
/mydeals - Your deals
/fees - Fee chart
/setupi UPI - Set UPI

📞 {SUPPORT1} | {SUPPORT2}"""
    if uid == OWNER_ID:
        msg += "\n\n👑 /owner , /stats , /broadcast , /addadmin"
    await update.message.reply_text(msg)

async def fees(update, context):
    await update.message.reply_text("💰 FEES: ₹1-400=₹10 | ₹401-2000=3% | ₹2001-5000=3.5% | ₹5000+=3%")

async def setupi(update, context):
    if len(context.args)<1: return await update.message.reply_text("/setupi your@upi")
    set_upi(update.effective_user.id, context.args[0])
    await update.message.reply_text(f"✅ UPI set: {context.args[0]}")

async def deal(update, context):
    args = context.args
    if len(args)<3: return await update.message.reply_text("/deal @seller amount product")
    seller = args[0].replace('@','').lower()
    try: amt = float(args[1])
    except: return await update.message.reply_text("Invalid amount")
    product = ' '.join(args[2:])
    if amt<10: return await update.message.reply_text("Min ₹10")
    fee = calc_fee(amt)
    total = amt + fee
    admin = get_admin()
    did = f"D{int(datetime.now().timestamp())}{random.randint(10,99)}"
    conn.execute('INSERT INTO deals VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                 (did, seller, None, None, update.effective_user.id,
                  update.effective_user.first_name, update.effective_user.username,
                  amt, fee, total, product, admin[0], admin[2], admin[1], 'pending'))
    conn.commit()
    await update.message.reply_text(f"✅ DEAL CREATED!\nID: {did}\nProduct: {product}\nAmount: ₹{amt}\nTotal: ₹{total}\n\nShare ID: {did}")

async def claim(update, context):
    if len(context.args)<1: return await update.message.reply_text("/claim DEAL_ID")
    did = context.args[0]
    d = conn.execute('SELECT * FROM deals WHERE did=?', (did,)).fetchone()
    if not d: return await update.message.reply_text("Invalid ID")
    if d[14]!='pending': return await update.message.reply_text(f"Deal already {d[14]}")
    uname = update.effective_user.username or ""
    if d[1]!=uname.lower(): return await update.message.reply_text(f"For @{d[1]}")
    context.user_data['claim_did'] = did
    await update.message.reply_text(f"📋 DEAL\nBuyer: {d[5]} (@{d[6]})\nProduct: {d[11]}\nAmount: ₹{d[7]}\nTotal: ₹{d[9]}\n\n/accept or /reject")

async def accept(update, context):
    did = context.user_data.get('claim_did')
    if not did:
        uname = update.effective_user.username or ""
        d = conn.execute('SELECT did FROM deals WHERE seller_user=? AND status="pending"', (uname,)).fetchone()
        if d: did = d[0]
        else: return await update.message.reply_text("Use /claim first")
    d = conn.execute('SELECT * FROM deals WHERE did=?', (did,)).fetchone()
    if not d or d[14]!='pending': return await update.message.reply_text("Invalid")
    conn.execute('UPDATE deals SET seller_id=?, seller_name=?, status=? WHERE did=?',
                 (update.effective_user.id, update.effective_user.first_name, 'pay_pending', did))
    conn.commit()
    d = conn.execute('SELECT * FROM deals WHERE did=?', (did,)).fetchone()
    qr = make_qr(d[13], d[12], d[9])
    await update.message.bot.send_photo(d[4], qr, caption=f"Pay ₹{d[9]} to {d[12]}\nUPI: {d[13]}\nAfter payment: /paid")
    await update.message.reply_text("Accepted! Waiting for payment.")

async def reject(update, context):
    did = context.user_data.get('claim_did')
    if not did:
        uname = update.effective_user.username or ""
        d = conn.execute('SELECT did FROM deals WHERE seller_user=? AND status="pending"', (uname,)).fetchone()
        if d: did = d[0]
        else: return await update.message.reply_text("No deal")
    conn.execute('UPDATE deals SET status=? WHERE did=?', ('rejected', did))
    conn.commit()
    context.user_data.pop('claim_did', None)
    await update.message.reply_text("Deal rejected!")

async def paid(update, context):
    context.user_data['wait_photo'] = True
    await update.message.reply_text("Send screenshot")

async def photo_handler(update, context):
    if not context.user_data.get('wait_photo'): return
    d = conn.execute('SELECT * FROM deals WHERE buyer_id=? AND status="pay_pending"', (update.effective_user.id,)).fetchone()
    if not d: return await update.message.reply_text("No pending deal")
    photo = await update.message.photo[-1].get_file()
    img = await photo.download_as_bytearray()
    await update.message.bot.send_photo(OWNER_ID, img, caption=f"PAYMENT\n{d[0]}\n₹{d[9]}\nBuyer: {d[5]}\n/verify {d[0]} accept/reject")
    await update.message.reply_text("Sent to admin!")
    context.user_data.pop('wait_photo', None)

async def verify(update, context):
    if update.effective_user.id!=OWNER_ID and not conn.execute('SELECT 1 FROM admins WHERE aid=?', (update.effective_user.id,)).fetchone():
        return await update.message.reply_text("Only admin")
    if len(context.args)<2: return await update.message.reply_text("/verify ID accept/reject")
    did, action = context.args[0], context.args[1].lower()
    d = conn.execute('SELECT * FROM deals WHERE did=?', (did,)).fetchone()
    if not d: return await update.message.reply_text("Not found")
    if action=='accept':
        conn.execute('UPDATE deals SET status=? WHERE did=?', ('verified', did))
        conn.commit()
        await update.message.bot.send_message(d[2], f"✅ Payment verified! Deliver product.\n/delivered")
        await update.message.reply_text(f"Verified {did}")
    else:
        conn.execute('UPDATE deals SET status=? WHERE did=?', ('pay_rejected', did))
        conn.commit()
        await update.message.bot.send_message(d[4], f"Payment rejected! Contact {SUPPORT1}")
        await update.message.reply_text(f"Rejected {did}")

async def delivered(update, context):
    d = conn.execute('SELECT * FROM deals WHERE seller_id=? AND status="verified"', (update.effective_user.id,)).fetchone()
    if not d: return await update.message.reply_text("No verified deal")
    conn.execute('UPDATE deals SET status=? WHERE did=?', ('delivered', d[0]))
    conn.commit()
    await update.message.bot.send_message(d[4], f"📦 Seller delivered!\n/confirm if received, /dispute if issue")
    await update.message.reply_text("Marked delivered!")

async def confirm(update, context):
    d = conn.execute('SELECT * FROM deals WHERE buyer_id=? AND status="delivered"', (update.effective_user.id,)).fetchone()
    if not d: return await update.message.reply_text("No delivered deal")
    conn.execute('UPDATE deals SET status=? WHERE did=?', ('wait_upi', d[0]))
    conn.commit()
    await update.message.bot.send_message(d[2], f"Buyer confirmed! Use /release")
    await update.message.reply_text("Confirmed!")

async def release(update, context):
    d = conn.execute('SELECT * FROM deals WHERE seller_id=? AND status="wait_upi"', (update.effective_user.id,)).fetchone()
    if not d: return await update.message.reply_text("No deal")
    upi = get_upi(update.effective_user.id)
    if not upi: return await update.message.reply_text("Set UPI: /setupi")
    conn.execute('INSERT OR REPLACE INTO release_req VALUES (?,?,?)', (d[0], upi, d[9]))
    conn.execute('UPDATE deals SET status=? WHERE did=?', ('release_req', d[0]))
    conn.commit()
    await update.message.bot.send_message(OWNER_ID, f"RELEASE\n{d[0]}\nUPI: {upi}\n₹{d[9]}\n/release_pay {d[0]}")
    await update.message.reply_text(f"Request sent! UPI: {upi}\n₹{d[9]}")

async def release_pay(update, context):
    if update.effective_user.id!=OWNER_ID: return await update.message.reply_text("Only owner")
    if len(context.args)<1: return await update.message.reply_text("/release_pay ID")
    did = context.args[0]
    req = conn.execute('SELECT * FROM release_req WHERE did=?', (did,)).fetchone()
    if not req: return await update.message.reply_text("No request")
    d = conn.execute('SELECT * FROM deals WHERE did=?', (did,)).fetchone()
    conn.execute('UPDATE deals SET status=? WHERE did=?', ('completed', did))
    conn.execute('DELETE FROM release_req WHERE did=?', (did,))
    conn.commit()
    await update.message.bot.send_message(d[2], f"🎉 Payment released! ₹{d[9]} sent")
    await update.message.bot.send_message(d[4], f"🎉 Deal completed! Thank you!")
    await update.message.reply_text(f"Released {did}")

async def dispute(update, context):
    d = conn.execute('SELECT * FROM deals WHERE (buyer_id=? OR seller_id=?) AND status="delivered"', (update.effective_user.id, update.effective_user.id)).fetchone()
    if not d: return await update.message.reply_text("No deal")
    conn.execute('UPDATE deals SET status=? WHERE did=?', ('disputed', d[0]))
    conn.commit()
    await update.message.reply_text(f"Dispute raised! Contact {SUPPORT1}")

async def mydeals(update, context):
    uid = update.effective_user.id
    d = conn.execute('SELECT did, product, amt, status FROM deals WHERE buyer_id=? OR seller_id=?', (uid, uid)).fetchall()
    if not d: return await update.message.reply_text("No deals")
    msg = "YOUR DEALS:\n"
    for i in d: msg += f"• {i[0]} | {i[1][:20]} | ₹{i[2]} | {i[3]}\n"
    await update.message.reply_text(msg)

async def status(update, context):
    if len(context.args)<1: return await update.message.reply_text("/status ID")
    d = conn.execute('SELECT did, product, amt, status FROM deals WHERE did=?', (context.args[0],)).fetchone()
    if not d: return await update.message.reply_text("Not found")
    await update.message.reply_text(f"ID: {d[0]}\nProduct: {d[1]}\nAmount: ₹{d[2]}\nStatus: {d[3]}")

async def owner(update, context):
    if update.effective_user.id!=OWNER_ID: return await update.message.reply_text("Only owner")
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 STATS", callback_data='stats')],
        [InlineKeyboardButton("📢 BROADCAST", callback_data='broadcast')],
        [InlineKeyboardButton("➕ ADD ADMIN", callback_data='addadmin')]
    ])
    await update.message.reply_text("👑 OWNER PANEL", reply_markup=kb)

async def stats(update, context):
    if update.effective_user.id!=OWNER_ID: return
    users = conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]
    deals = conn.execute('SELECT COUNT(*) FROM deals').fetchone()[0]
    comp = conn.execute('SELECT COUNT(*) FROM deals WHERE status="completed"').fetchone()[0]
    amt = conn.execute('SELECT SUM(amt) FROM deals WHERE status="completed"').fetchone()[0] or 0
    await update.message.reply_text(f"USERS: {users}\nDEALS: {deals}\nCOMPLETED: {comp}\nVOLUME: ₹{amt:,.0f}")

async def broadcast(update, context):
    if update.effective_user.id!=OWNER_ID: return
    if len(context.args)<1: return await update.message.reply_text("/broadcast message")
    msg = ' '.join(context.args)
    users = conn.execute('SELECT id FROM users').fetchall()
    s=0
    for u in users:
        try:
            await update.message.bot.send_message(u[0], f"📢 {msg}")
            s+=1
        except: pass
    await update.message.reply_text(f"Sent to {s} users")

async def addadmin(update, context):
    if update.effective_user.id!=OWNER_ID: return
    if len(context.args)<3: return await update.message.reply_text("/addadmin id upi name")
    conn.execute('INSERT OR REPLACE INTO admins VALUES (?,?,?)', (int(context.args[0]), context.args[1], ' '.join(context.args[2:])))
    conn.commit()
    await update.message.reply_text("Admin added")

async def callback(update, context):
    q = update.callback_query
    await q.answer()
    data = q.data
    if data == 'stats': await stats(update, context)
    elif data == 'broadcast': await q.edit_message_text("Send: /broadcast message")
    elif data == 'addadmin': await q.edit_message_text("/addadmin id upi name")

# ========== REGISTER ==========
app.add_handler(CommandHandler('start', start))
app.add_handler(CommandHandler('fees', fees))
app.add_handler(CommandHandler('setupi', setupi))
app.add_handler(CommandHandler('deal', deal))
app.add_handler(CommandHandler('claim', claim))
app.add_handler(CommandHandler('accept', accept))
app.add_handler(CommandHandler('reject', reject))
app.add_handler(CommandHandler('paid', paid))
app.add_handler(CommandHandler('delivered', delivered))
app.add_handler(CommandHandler('confirm', confirm))
app.add_handler(CommandHandler('release', release))
app.add_handler(CommandHandler('release_pay', release_pay))
app.add_handler(CommandHandler('dispute', dispute))
app.add_handler(CommandHandler('mydeals', mydeals))
app.add_handler(CommandHandler('status', status))
app.add_handler(CommandHandler('verify', verify))
app.add_handler(CommandHandler('owner', owner))
app.add_handler(CommandHandler('broadcast', broadcast))
app.add_handler(CommandHandler('addadmin', addadmin))
app.add_handler(CommandHandler('stats', stats))
app.add_handler(CallbackQueryHandler(callback))
app.add_handler(MessageHandler(filters.PHOTO, photo_handler))

# ========== FLASK ==========
flask_app = Flask(__name__)
@flask_app.route('/')
def home(): return "Bot Running", 200
def run_flask():
    flask_app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 10000)))
threading.Thread(target=run_flask, daemon=True).start()

if __name__ == '__main__':
    print("🤖 TITAN X STARTED!")
    app.run_polling()