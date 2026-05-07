"""CaféQ - Campus Cafeteria Pre-Order System (Flask + SQLAlchemy + SQLite + Bootstrap 5)."""
import io, base64, secrets, datetime as dt
from flask import (Flask, render_template, request, redirect, url_for, flash,
                   jsonify, session, abort, send_file)
from flask_sqlalchemy import SQLAlchemy
from flask_login import (LoginManager, UserMixin, login_user, logout_user,
                         login_required, current_user)
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
import qrcode

app = Flask(__name__)
app.config["SECRET_KEY"] = "cafeq-demo-secret-change-me"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///cafeteria.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
signer = URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="qr-pickup")

# ---------------- Models ----------------
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120))
    role = db.Column(db.String(20), default="student")  # student|vendor
    wallet = db.Column(db.Float, default=200.0)

class MenuItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(255))
    price = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(40), default="Snacks")
    emoji = db.Column(db.String(10), default="🍽️")
    prep_min = db.Column(db.Integer, default=5)
    available = db.Column(db.Boolean, default=True)

class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    user = db.relationship("User")
    created_at = db.Column(db.DateTime, default=dt.datetime.utcnow)
    subtotal = db.Column(db.Float, default=0)
    gst = db.Column(db.Float, default=0)
    total = db.Column(db.Float, default=0)
    wallet_used = db.Column(db.Float, default=0)
    payment_ref = db.Column(db.String(80))
    status = db.Column(db.String(20), default="paid")  # paid|ready|picked
    eco = db.Column(db.Boolean, default=False)
    items = db.relationship("OrderItem", backref="order", cascade="all, delete")

class OrderItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"))
    menu_id = db.Column(db.Integer, db.ForeignKey("menu_item.id"))
    menu = db.relationship("MenuItem")
    qty = db.Column(db.Integer, default=1)
    price = db.Column(db.Float, default=0)

@login_manager.user_loader
def load_user(uid): return User.query.get(int(uid))

# ---------------- Helpers ----------------
def cart(): return session.setdefault("cart", {})
def cart_count(): return sum(cart().values())
def cart_items():
    items = []
    for mid, qty in cart().items():
        m = MenuItem.query.get(int(mid))
        if m: items.append({"menu": m, "qty": qty, "line": m.price * qty})
    return items
def cart_totals():
    sub = sum(i["line"] for i in cart_items())
    gst = round(sub * 0.05, 2)
    return sub, gst, round(sub + gst, 2)

@app.context_processor
def inject():
    eco_count = 0
    if current_user.is_authenticated and current_user.role == "student":
        eco_count = Order.query.filter_by(user_id=current_user.id, eco=True).count()
    return dict(cart_count=cart_count(), cart_total=cart_totals()[2], eco_count=eco_count)

def greeting():
    h = dt.datetime.now().hour
    return "Good Morning" if h < 12 else ("Good Afternoon" if h < 17 else "Good Evening")

def est_wait():
    active = Order.query.filter(Order.status.in_(["paid","ready"])).count()
    return max(3, 3 + active * 2)

# ---------------- Auth ----------------
@app.route("/", methods=["GET","POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("vendor_dashboard" if current_user.role=="vendor" else "menu"))
    students = User.query.filter_by(role="student").all()
    vendors = User.query.filter_by(role="vendor").all()
    if request.method == "POST":
        u = User.query.get(int(request.form["user_id"]))
        if u:
            login_user(u)
            session["cart"] = {}
            return redirect(url_for("vendor_dashboard" if u.role=="vendor" else "menu"))
    return render_template("login.html", students=students, vendors=vendors)

@app.route("/logout")
@login_required
def logout():
    logout_user(); session.clear(); return redirect(url_for("login"))

# ---------------- Student ----------------
@app.route("/menu")
@login_required
def menu():
    if current_user.role == "vendor": return redirect(url_for("vendor_dashboard"))
    q = request.args.get("q","").strip().lower()
    cat = request.args.get("cat","All")
    items = MenuItem.query.filter_by(available=True).all()
    if q: items = [i for i in items if q in i.name.lower()]
    if cat != "All": items = [i for i in items if i.category == cat]
    cats = ["All","Breakfast","Lunch","Snacks","Beverages","Combos"]
    return render_template("menu.html", items=items, cats=cats, active_cat=cat,
                           q=q, greeting=greeting(), wait=est_wait())

@app.route("/cart/add/<int:mid>", methods=["POST"])
@login_required
def cart_add(mid):
    c = cart(); c[str(mid)] = c.get(str(mid),0) + 1; session.modified = True
    return jsonify(ok=True, count=cart_count())

@app.route("/cart/update/<int:mid>/<int:delta>", methods=["POST"])
@login_required
def cart_update(mid, delta):
    c = cart(); k = str(mid)
    c[k] = max(0, c.get(k,0) + delta)
    if c[k] == 0: c.pop(k)
    session.modified = True
    return redirect(url_for("cart_view"))

@app.route("/cart")
@login_required
def cart_view():
    items = cart_items()
    sub, gst, total = cart_totals()
    suggest = MenuItem.query.filter_by(category="Combos", available=True).first()
    return render_template("cart.html", items=items, sub=sub, gst=gst, total=total,
                           suggest=suggest)

@app.route("/checkout", methods=["GET","POST"])
@login_required
def checkout():
    items = cart_items()
    if not items: return redirect(url_for("menu"))
    sub, gst, total = cart_totals()
    use_wallet = request.values.get("use_wallet","on") == "on"
    eco = request.values.get("eco","on") == "on"
    method = request.values.get("method","mock")
    wallet_part = min(current_user.wallet, total) if use_wallet else 0
    pay_amount = round(total - wallet_part, 2)

    if request.method == "POST" and request.form.get("confirm") == "1":
        if wallet_part > current_user.wallet:
            flash("Insufficient wallet","danger"); return redirect(url_for("checkout"))
        current_user.wallet = round(current_user.wallet - wallet_part, 2)
        ref = f"MOCK-{secrets.token_hex(4).upper()}" if method=="mock" else f"RZP-{secrets.token_hex(4).upper()}"
        order = Order(user_id=current_user.id, subtotal=sub, gst=gst, total=total,
                      wallet_used=wallet_part, payment_ref=ref, status="paid", eco=eco)
        db.session.add(order); db.session.flush()
        for it in items:
            db.session.add(OrderItem(order_id=order.id, menu_id=it["menu"].id,
                                     qty=it["qty"], price=it["menu"].price))
        db.session.commit()
        session["cart"] = {}
        return redirect(url_for("order_detail", oid=order.id))

    return render_template("checkout.html", items=items, sub=sub, gst=gst, total=total,
                           use_wallet=use_wallet, eco=eco, method=method,
                           wallet_part=wallet_part, pay_amount=pay_amount)

@app.route("/order/<int:oid>")
@login_required
def order_detail(oid):
    o = Order.query.get_or_404(oid)
    if o.user_id != current_user.id and current_user.role != "vendor": abort(403)
    return render_template("order_detail.html", o=o, wait=est_wait())

@app.route("/orders")
@login_required
def orders():
    os_ = Order.query.filter_by(user_id=current_user.id).order_by(Order.id.desc()).all()
    return render_template("orders.html", orders=os_)

@app.route("/wallet")
@login_required
def wallet(): return render_template("wallet.html")

@app.route("/order/<int:oid>/qr")
@login_required
def order_qr(oid):
    o = Order.query.get_or_404(oid)
    if o.user_id != current_user.id and current_user.role != "vendor": abort(403)
    return render_template("qr.html", o=o)

@app.route("/order/<int:oid>/qr.png")
@login_required
def qr_png(oid):
    o = Order.query.get_or_404(oid)
    if o.user_id != current_user.id and current_user.role != "vendor": abort(403)
    token = signer.dumps({"oid": o.id})
    img = qrcode.make(token)
    buf = io.BytesIO(); img.save(buf, format="PNG"); buf.seek(0)
    return send_file(buf, mimetype="image/png")

@app.route("/order/<int:oid>/status")
@login_required
def order_status(oid):
    o = Order.query.get_or_404(oid)
    return jsonify(status=o.status)

# ---------------- Vendor ----------------
def vendor_only():
    if current_user.role != "vendor": abort(403)

@app.route("/vendor")
@login_required
def vendor_dashboard():
    vendor_only()
    today = dt.date.today()
    todays = Order.query.filter(db.func.date(Order.created_at)==today).all()
    revenue = round(sum(o.total for o in todays), 2)
    queue = [o for o in todays if o.status in ("paid","ready")]
    eco_total = Order.query.filter_by(eco=True).count()
    # top dishes
    counts = {}
    for o in todays:
        for it in o.items: counts[it.menu.name] = counts.get(it.menu.name,0) + it.qty
    top = sorted(counts.items(), key=lambda x:-x[1])[:5]
    max_top = max([c for _,c in top], default=1)
    return render_template("vendor_dashboard.html", todays=todays, revenue=revenue,
                           queue=queue, wait=est_wait(), top=top, max_top=max_top,
                           eco_total=eco_total)

@app.route("/vendor/order/<int:oid>/ready", methods=["POST"])
@login_required
def vendor_ready(oid):
    vendor_only()
    o = Order.query.get_or_404(oid); o.status = "ready"; db.session.commit()
    return redirect(url_for("vendor_dashboard"))

@app.route("/vendor/scan", methods=["GET","POST"])
@login_required
def vendor_scan():
    vendor_only()
    msg = None
    if request.method == "POST":
        token = request.form.get("token","").strip()
        oid_manual = request.form.get("oid","").strip()
        try:
            if token:
                data = signer.loads(token, max_age=3600)
                oid = data["oid"]
            else:
                oid = int(oid_manual)
            o = Order.query.get(oid)
            if not o: msg = ("danger", f"Order #{oid} not found")
            elif o.status == "picked": msg = ("warning", f"Order #{oid} already picked up")
            else:
                o.status = "picked"; db.session.commit()
                msg = ("success", f"✓ Order #{oid} marked PICKED for {o.user.name}")
        except SignatureExpired: msg = ("danger","QR expired")
        except BadSignature: msg = ("danger","Invalid/tampered QR")
        except Exception as e: msg = ("danger", f"Error: {e}")
    active = Order.query.filter(Order.status.in_(["paid","ready"])).order_by(Order.id).all()
    return render_template("scan.html", msg=msg, active=active)

@app.route("/vendor/menu", methods=["GET","POST"])
@login_required
def vendor_menu():
    vendor_only()
    if request.method == "POST":
        m = MenuItem(name=request.form["name"], description=request.form.get("desc",""),
                     price=float(request.form["price"]), category=request.form.get("category","Snacks"),
                     emoji=request.form.get("emoji","🍽️"), prep_min=int(request.form.get("prep_min",5)))
        db.session.add(m); db.session.commit()
        return redirect(url_for("vendor_menu"))
    items = MenuItem.query.all()
    return render_template("vendor_menu.html", items=items)

@app.route("/vendor/menu/<int:mid>/toggle", methods=["POST"])
@login_required
def toggle_item(mid):
    vendor_only()
    m = MenuItem.query.get_or_404(mid); m.available = not m.available; db.session.commit()
    return redirect(url_for("vendor_menu"))

# ---------------- Seed ----------------
def seed():
    db.create_all()
    if User.query.first(): return
    students = [
        ("arjun","Arjun Sharma","arjun@student.com"),
        ("priya","Priya Patel","priya@student.com"),
        ("rahul","Rahul Singh","rahul@student.com"),
        ("sneha","Sneha Reddy","sneha@student.com"),
        ("kiran","Kiran Mehta","kiran@student.com"),
    ]
    for u,n,e in students:
        db.session.add(User(username=u, name=n, email=e, role="student", wallet=200))
    db.session.add(User(username="vendor", name="Ravi Kumar", email="vendor@cafe.com", role="vendor", wallet=0))
    items = [
        ("Masala Dosa","Crispy dosa with spiced potato filling & chutneys",45,"Breakfast","🥞",8),
        ("Poha","Flattened rice with peanuts & mustard seeds",30,"Breakfast","🍲",5),
        ("Idli Sambar","Steamed rice cakes with lentil soup, 3 pc",35,"Breakfast","🍚",6),
        ("Veg Biryani","Aromatic basmati rice with mixed vegetables",80,"Lunch","🍛",12),
        ("Paneer Butter Masala","Creamy tomato gravy with 2 rotis",95,"Lunch","🍛",10),
        ("Dal Rice","Yellow dal with steamed rice & pickle",60,"Lunch","🍚",8),
        ("Samosa (2pc)","Crispy pastry with spiced potato filling",20,"Snacks","🥟",3),
        ("Vada Pav","Mumbai street food with green chutney",25,"Snacks","🥪",4),
        ("Cold Coffee","Chilled coffee with milk & ice",45,"Beverages","☕",3),
        ("Masala Chai","Hot spiced Indian tea",15,"Beverages","🍵",2),
        ("Fresh Lime Soda","Sweet & salty refresher",25,"Beverages","🥤",2),
        ("Lunch Saver","Dal Rice + Samosa + Chai combo",120,"Combos","🎁",10),
    ]
    for n,d,p,c,e,t in items:
        db.session.add(MenuItem(name=n, description=d, price=p, category=c, emoji=e, prep_min=t))
    db.session.commit()

with app.app_context(): seed()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
