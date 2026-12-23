import io, hashlib, secrets, sqlite3, time, datetime as dt
import streamlit as st, qrcode, numpy as np, cv2
from PIL import Image
import verify

st.set_page_config(page_title="Smart Travel Pass", page_icon="🛂", layout="wide")
st.markdown("""<style>
.block-container{max-width:900px}
.stButton button,.stFormSubmitButton button,.stDownloadButton button{width:100%;border-radius:8px}
.card{background:linear-gradient(135deg,#0b2545,#1d4e89);color:#fff;border-radius:14px;padding:26px;text-align:center;margin-bottom:14px}
.card h1,.card h2{color:#fff;margin:0;padding:4px}
</style>""", unsafe_allow_html=True)

db = sqlite3.connect("travelpass.db", timeout=20)
db.row_factory = sqlite3.Row
db.executescript("""
create table if not exists users(id integer primary key,email text unique,pw blob,salt blob,pass_id text,pin text,made int default 0);
create table if not exists members(id integer primary key,uid int,name text,dob text,gender text,relation text,active int default 1);
create table if not exists docs(id integer primary key,uid int,mid int,kind text,fname text,data blob,expiry text,at text,active int default 1);
create table if not exists trips(id integer primary key,uid int,src text,dst text,start text,back text,mids text,visa int,pass_id text,pin text);
create table if not exists chain(id integer primary key,uid int,at text,action text,prev text,hash text);
create table if not exists locks(pass_id text primary key,n int,until real);
""")
S = st.session_state

def run(q, *a):
    with db:
        return db.execute(q, a).lastrowid
def rows(q, *a): return db.execute(q, a).fetchall()
def one(q, *a): return db.execute(q, a).fetchone()
def digest(*a): return hashlib.sha256("|".join(map(str, a)).encode()).hexdigest()
def log(uid, action):
    with db:
        db.execute("begin immediate")
        last = one("select hash from chain order by id desc limit 1")
        prev, at = last["hash"] if last else "0" * 64, dt.datetime.now().isoformat(" ", "seconds")
        db.execute("insert into chain(uid,at,action,prev,hash) values(?,?,?,?,?)", (uid, at, action, prev, digest(uid, at, action, prev)))
def new_pass(): return "STP-" + secrets.token_hex(5).upper()
def new_pin(): return f"{secrets.randbelow(10**6):06d}"
def age(dob):
    b, t = dt.date.fromisoformat(dob), dt.date.today()
    return t.year - b.year - ((t.month, t.day) < (b.month, b.day))
def go(p):
    S.page = p
def card(title, big, small):
    safe = lambda x: str(x).replace("&", "&amp;").replace("<", "&lt;")
    st.markdown(f'<div class="card"><small>{safe(title)}</small><h2>{safe(big)}</h2>{safe(small)}</div>', unsafe_allow_html=True)
def members(uid): return [dict(r) for r in rows("select * from members where uid=? and active=1", uid)]
def docs(mid): return rows("select * from docs where mid=? and active=1 order by kind", mid)

def show_docs(items, where):
    for d in items:
        with st.container(border=True):
            expired = d["expiry"] and d["expiry"] < dt.date.today().isoformat()
            st.write(f"**{d['kind']}** · {d['fname']}" + (" · ⚠️ Expired" if expired else " · ✅ uploaded"))
            a, b = st.columns(2)
            view = a.toggle("View", key=f"v{where}{d['id']}")
            b.download_button("Download", d["data"], d["fname"], key=f"d{where}{d['id']}")
            if view:
                for img in (verify.pages(d["data"]) if d["data"][:4] == b"%PDF" else [Image.open(io.BytesIO(d["data"]))]):
                    st.image(img)

def required(trip):
    if trip["dst"].strip().lower() == "india": return ["ID Proof"]
    return ["Passport", "Visa"] if trip["visa"] else ["Passport"]

def readiness(trip):
    ready, out = True, []
    for mid in map(int, trip["mids"].split(",")):
        m = one("select * from members where id=? and active=1", mid)
        if not m:
            return False, [("A traveller was removed. Create the trip again.", [])]
        have = {d["kind"]: d for d in docs(mid)}
        notes = []
        for k in required(trip):
            d = have.get(k)
            if not d:
                notes.append(f"❌ {k} missing"); ready = False
            elif d["expiry"] and d["expiry"] < trip["back"]:
                notes.append(f"❌ {k} expires before you return"); ready = False
            else:
                notes.append(f"✅ {k}")
                limit = dt.date.fromisoformat(trip["back"]) + dt.timedelta(days=180)
                if k == "Passport" and d["expiry"] < limit.isoformat():
                    notes.append("⚠️ Under 6 months validity, please confirm the country's rule")
        out.append((m["name"], notes))
    return ready, out

def open_pass(pass_id):
    pass_id = pass_id.strip().upper()
    u = one("select * from users where pass_id=? and made=1", pass_id)
    trip = one("select * from trips where pass_id=?", pass_id)
    owner = u or trip
    if not owner:
        return st.error("Travel Pass not found.")
    if trip and trip["back"] < dt.date.today().isoformat():
        return st.error("This Trip Pass has expired.")
    uid = u["id"] if u else trip["uid"]
    lock = one("select * from locks where pass_id=?", pass_id)
    if lock and lock["n"] >= 5 and lock["until"] > time.time():
        return st.error("Too many wrong PINs. Try again after 10 minutes.")
    if S.get("open") != pass_id:
        pin = st.text_input("Ask the owner for the 6-digit PIN", type="password", max_chars=6, key="pin" + pass_id)
        if st.button("Open Pass"):
            if pin == owner["pin"]:
                run("delete from locks where pass_id=?", pass_id)
                log(uid, "QR accessed"); S.open = pass_id; st.rerun()
            n = (lock["n"] if lock and lock["until"] > time.time() else 0) + 1
            run("replace into locks values(?,?,?)", pass_id, n, time.time() + 600)
            st.error("Wrong PIN.")
        return
    if trip:
        card("FAMILY TRIP PASS", f"{trip['src']} → {trip['dst']}", f"{trip['start']} to {trip['back']}")
        for mid in trip["mids"].split(","):
            m = one("select * from members where id=? and active=1", int(mid))
            if m:
                st.subheader(m["name"])
                show_docs([d for d in docs(m["id"]) if d["kind"] in required(trip)], "s")
    else:
        m = one("select * from members where uid=? and relation='Self'", uid)
        card("SMART TRAVEL PASS", m["name"], pass_id)
        show_docs(docs(m["id"]), "s")

def show_qr(pass_id, pin):
    base = st.context.url.split("?")[0].rstrip("/") if st.context.url else "http://localhost:8501"
    buf = io.BytesIO()
    qrcode.make(f"{base}/?pass={pass_id}").save(buf, format="PNG")
    a, b, c = st.columns([1, 1, 1])
    b.image(buf.getvalue())
    b.download_button("Download QR", buf.getvalue(), f"{pass_id}.png", key="q" + pass_id)
    st.info(f"Pass ID: **{pass_id}** · PIN: **{pin}** (share the PIN only with someone you approve)")

def auth():
    card("WELCOME TO", "🛂 Smart Travel Pass", "One Pass. Multiple Documents. Smarter Travel.")
    login, reg = st.tabs(["Login", "Create account"])
    with login, st.form("login"):
        e = st.text_input("Email").strip().lower()
        p = st.text_input("Password", type="password")
        if st.form_submit_button("Login", type="primary"):
            u = one("select * from users where email=?", e)
            if u and hashlib.pbkdf2_hmac("sha256", p.encode(), u["salt"], 200000) == u["pw"]:
                S.uid, S.page = u["id"], "Dashboard"; st.rerun()
            st.error("Wrong email or password.")
    with reg, st.form("reg"):
        n = st.text_input("Full name (as on passport)").strip()
        e2 = st.text_input("Email ").strip().lower()
        dob = st.date_input("Date of birth", dt.date(2000, 1, 1), dt.date(1900, 1, 1), dt.date.today())
        g = st.selectbox("Gender", ["Female", "Male", "Other"])
        p1 = st.text_input("Password ", type="password")
        p2 = st.text_input("Confirm password", type="password")
        if st.form_submit_button("Register", type="primary"):
            if not n or "@" not in e2 or len(p1) < 6 or p1 != p2:
                st.error("Enter name, a valid email and matching passwords (6+ characters).")
            elif one("select 1 from users where email=?", e2):
                st.error("This email is already registered.")
            else:
                salt = secrets.token_bytes(16)
                uid = run("insert into users(email,pw,salt,pass_id,pin) values(?,?,?,?,?)", e2,
                          hashlib.pbkdf2_hmac("sha256", p1.encode(), salt, 200000), salt, new_pass(), new_pin())
                run("insert into members(uid,name,dob,gender,relation) values(?,?,?,?,'Self')", uid, n, dob.isoformat(), g)
                log(uid, "Account created")
                st.success("Account created. Please log in.")

if "pass" in st.query_params:
    st.title("🛂 Smart Travel Pass")
    open_pass(st.query_params["pass"])
    st.stop()
if "uid" not in S:
    auth(); st.stop()

uid = S.uid
user = one("select * from users where id=?", uid)
if not user:
    S.clear(); st.rerun()
fam = members(uid)
me = next(m for m in fam if m["relation"] == "Self")
ICONS = {"Dashboard": "🏠", "My Documents": "📁", "Family Profiles": "👨‍👩‍👧", "Trip Planner": "✈️", "My Travel Pass": "🎫",
         "Scan QR": "📷", "Activity History": "🕘", "Blockchain": "⛓️"}
with st.sidebar:
    st.header("🛂 Smart Travel Pass")
    st.caption(f"Signed in as {me['name']}")
    for name, icon in ICONS.items():
        st.button(f"{icon} {name}", on_click=go, args=(name,), type="primary" if S.page == name else "secondary")
    if st.button("🚪 Logout"):
        S.clear(); st.rerun()
page = S.page
st.title(f"{ICONS[page]} {page}" if page != "Dashboard" else f"Welcome, {me['name']} 👋")
if "msg" in S:
    st.success(S.pop("msg"))

if page == "Dashboard":
    a, b, c = st.columns(3)
    a.metric("My documents", len(docs(me["id"])))
    b.metric("Travel Pass", "ACTIVE" if user["made"] else "PENDING")
    c.metric("Family members", len(fam))
    st.subheader("Quick Actions")
    cols = st.columns(2)
    for i, p in enumerate(["My Documents", "Trip Planner", "My Travel Pass", "Scan QR"]):
        cols[i % 2].button(f"{ICONS[p]} {p}", key="quick" + p, on_click=go, args=(p,))

elif page == "My Documents":
    m = st.selectbox("Whose documents?", fam, format_func=lambda m: f"{m['name']} ({m['relation']})")
    st.subheader("➕ Add New Document")
    kind = st.selectbox("Document type", list(verify.RULES))
    f = st.file_uploader("PDF, PNG or JPG, up to 5 MB", type=["pdf", "png", "jpg", "jpeg"], key=f"up{S.get('n', 0)}")
    if st.button("Upload Document", type="primary"):
        if not f:
            st.error("Choose a file first.")
        else:
            data = f.getvalue()
            with st.spinner("Checking document..."):
                ok, msg, expiry = verify.check(data, kind, m["name"], m["dob"])
            if not ok:
                st.error("Rejected: " + msg)
                log(uid, f"{kind} rejected")
            else:
                replaced = run("update docs set active=0 where mid=? and kind=? and active=1", m["id"], kind)
                run("insert into docs(uid,mid,kind,fname,data,expiry,at) values(?,?,?,?,?,?,?)", uid, m["id"], kind,
                    f.name, data, expiry, dt.datetime.now().isoformat(" ", "seconds"))
                log(uid, f"{kind} saved for {m['name']}")
                S.msg, S.n = f"{kind} uploaded. {msg}", S.get("n", 0) + 1
                st.rerun()
    st.subheader("Current documents")
    for d in docs(m["id"]):
        show_docs([d], "m")
        if st.button(f"Remove {d['kind']}", key=f"r{d['id']}"):
            run("update docs set active=0 where id=?", d["id"]); log(uid, f"{d['kind']} removed"); st.rerun()
    with st.expander("Document history"):
        for d in rows("select kind,fname,at from docs where mid=? and active=0 order by id desc", m["id"]):
            st.write(f"{d['kind']} · {d['fname']} · {d['at']}")

elif page == "Family Profiles":
    for m in fam:
        with st.container(border=True):
            st.write(f"**{m['name']}** · {m['relation']} · {m['gender']} · {age(m['dob'])} years")
            st.caption(" · ".join(f"✅ {d['kind']}" for d in docs(m["id"])) or "No documents yet")
            if m["relation"] != "Self" and st.button("Remove member", key=f"rm{m['id']}"):
                run("update members set active=0 where id=?", m["id"])
                run("update docs set active=0 where mid=?", m["id"]); log(uid, "Member removed"); st.rerun()
    st.subheader("➕ Add member")
    with st.form("member", clear_on_submit=True):
        n = st.text_input("Name (as on passport)").strip()
        dob = st.date_input("Date of birth", dt.date(2000, 1, 1), dt.date(1900, 1, 1), dt.date.today())
        g = st.selectbox("Gender", ["Female", "Male", "Other"])
        r = st.selectbox("Relation", ["Father", "Mother", "Spouse", "Child", "Sibling"])
        ok = st.checkbox("This member agrees (or I am the parent or guardian)")
        if st.form_submit_button("Add member", type="primary"):
            if not n or not ok:
                st.error("Enter the name and tick the consent box.")
            else:
                run("insert into members(uid,name,dob,gender,relation) values(?,?,?,?,?)", uid, n, dob.isoformat(), g, r)
                log(uid, "Member added"); S.msg = f"{n} added."; st.rerun()

elif page == "Trip Planner":
    with st.form("trip"):
        src = st.text_input("From (city)").strip()
        dst = st.text_input("To (country; type India for a domestic trip)").strip()
        start = st.date_input("Travel date", min_value=dt.date.today())
        back = st.date_input("Return date", min_value=dt.date.today())
        who = st.multiselect("Who is going?", [m["id"] for m in fam],
                             format_func=lambda i: next(m["name"] for m in fam if m["id"] == i))
        visa = st.checkbox("Visa required (confirm on the official website)", True)
        if st.form_submit_button("Plan Trip", type="primary"):
            if not (src and dst and who) or back < start:
                st.error("Fill all fields. Return date cannot be before travel date.")
            else:
                run("insert into trips(uid,src,dst,start,back,mids,visa) values(?,?,?,?,?,?,?)", uid, src, dst,
                    start.isoformat(), back.isoformat(), ",".join(map(str, who)), int(visa))
                log(uid, "Trip planned"); st.rerun()
    for t in rows("select * from trips where uid=? order by id desc", uid):
        with st.container(border=True):
            st.subheader(f"{t['src']} → {t['dst']}")
            st.caption(f"{t['start']} to {t['back']}")
            ready, people = readiness(t)
            for name, notes in people:
                st.write(f"**{name}:** " + " · ".join(notes))
            if t["back"] < dt.date.today().isoformat():
                st.warning("Trip is over. Its QR has expired.")
            elif not ready:
                st.button("Upload missing documents", key=f"u{t['id']}", on_click=go, args=("My Documents",))
            elif not t["pass_id"]:
                if st.button("✨ Generate Trip QR", key=f"g{t['id']}", type="primary"):
                    run("update trips set pass_id=?,pin=? where id=?", new_pass(), new_pin(), t["id"])
                    log(uid, "Trip QR generated"); st.rerun()
            else:
                show_qr(t["pass_id"], t["pin"])
            if st.button("Delete trip", key=f"x{t['id']}"):
                run("delete from trips where id=?", t["id"]); log(uid, "Trip deleted"); st.rerun()

elif page == "My Travel Pass":
    mine = docs(me["id"])
    if not user["made"]:
        missing = {"Passport", "ID Proof"} - {d["kind"] for d in mine}
        if missing:
            st.warning("Upload first: " + ", ".join(sorted(missing)))
        elif st.button("✨ Generate Smart Travel Pass", type="primary"):
            run("update users set made=1 where id=?", uid); log(uid, "Travel Pass generated"); st.rerun()
    else:
        card("SMART TRAVEL PASS", me["name"], user["pass_id"])
        for d in mine:
            st.write("✓ " + d["kind"])
        show_qr(user["pass_id"], user["pin"])
        if st.button("Cancel this QR and create a new one"):
            run("update users set pass_id=?,pin=? where id=?", new_pass(), new_pin(), uid); log(uid, "QR replaced"); st.rerun()

elif page == "Scan QR":
    cam, up, typed = st.tabs(["📷 Camera", "🖼️ Upload QR image", "⌨️ Enter Pass ID"])
    with cam:
        shot = st.camera_input("Show the QR to the camera") if st.toggle("Turn camera on") else None
    with up:
        pic = st.file_uploader("QR image", type=["png", "jpg", "jpeg"])
    with typed:
        code = st.text_input("Pass ID")
    for img in (shot, pic):
        if img:
            arr = cv2.cvtColor(np.array(Image.open(img).convert("RGB")), cv2.COLOR_RGB2BGR)
            text = cv2.QRCodeDetector().detectAndDecode(arr)[0]
            if "pass=" in text:
                code = text.split("pass=")[-1]
            else:
                st.error("No Travel Pass QR found. Try a clearer image.")
    if code:
        open_pass(code)

elif page == "Activity History":
    for r in rows("select * from chain where uid=? order by id desc", uid):
        st.write(f"**{r['action']}**")
        st.caption(r["at"])

elif page == "Blockchain":
    if st.button("🔍 Verify Blockchain Integrity", type="primary"):
        prev, good = "0" * 64, True
        for r in rows("select * from chain order by id"):
            good &= r["prev"] == prev and r["hash"] == digest(r["uid"], r["at"], r["action"], r["prev"])
            prev = r["hash"]
        (st.success if good else st.error)("Blockchain integrity verified." if good else "Tampering detected!")
    st.subheader("Blockchain Records")
    for r in rows("select * from chain where uid=? order by id desc limit 50", uid):
        with st.container(border=True):
            st.write(f"**Block #{r['id']} · {r['action']}**")
            st.code(f"Hash: {r['hash']}\nPrev: {r['prev']}", language=None)
