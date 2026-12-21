import csv, io, os, re, secrets, sys
from datetime import date
from functools import wraps
from flask import Flask, Response, abort, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from database import IntegrityError, init_db, query, seed

if os.path.exists(".env"):
    for line in open(".env"):
        if "=" in line and not line.startswith("#"):
            os.environ.setdefault(*line.strip().split("=", 1))

app = Flask(__name__)
app.config.update(SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
                  SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
CATEGORIES = ["Classroom","Laboratory","Furniture","Electricity","Internet","Washroom","Other"]
LOCATIONS = ["Academic Block","Computer Science Block","Administration Block","Library","Laboratories","Cafeteria","Other"]
STATUSES = ["Pending","In Progress","Resolved","Rejected"]
SELECT = """SELECT c.*, CONCAT('CC-',LPAD(c.id,5,'0')) AS code, s.full_name, s.registration_no, s.department
            FROM complaints c JOIN students s ON s.id=c.student_id"""
try:
    init_db()
except Exception as e:
    sys.exit(f"Cannot reach MySQL: {e}\nStart MySQL in the XAMPP Control Panel, then run again.")

def csrf_token():
    return session.setdefault("csrf", secrets.token_hex(16))

@app.context_processor
def shared():
    return dict(csrf_token=csrf_token, CATEGORIES=CATEGORIES, LOCATIONS=LOCATIONS, STATUSES=STATUSES)

@app.before_request
def csrf_check():
    if request.method == "POST" and (not session.get("csrf") or request.form.get("csrf") != session["csrf"]):
        abort(400)

def role(name):
    def wrap(view):
        @wraps(view)
        def guarded(*a, **k):
            if session.get("role") != name:
                flash("Please sign in to continue.", "danger")
                return redirect(url_for("admin_login" if name == "admin" else "login"))
            return view(*a, **k)
        return guarded
    return wrap

def form(*names):
    return [request.form.get(n, "").strip() for n in names]

def sign_in(kind, uid, name):
    session.clear()
    session.update(role=kind, uid=uid, name=name)

@app.get("/")
def home():
    return render_template("landing.html", stats=counts())

@app.route("/signup", methods=["GET","POST"])
def signup():
    if request.method == "POST":
        name, reg, email, dept = form("full_name","registration_no","email","department")
        pw, again = request.form.get("password",""), request.form.get("confirm","")
        reg, email = reg.upper(), email.lower()
        error = ("All fields are required." if not all([name,reg,email,dept,pw,again]) else
                 "Enter a valid email address." if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) else
                 "Password needs at least 8 characters." if len(pw) < 8 else
                 "Passwords do not match." if pw != again else None)
        if not error:
            try:
                query("INSERT INTO students(full_name,registration_no,email,department,password_hash) VALUES(?,?,?,?,?)",
                      (name, reg, email, dept, generate_password_hash(pw)))
                flash("Account created. You can sign in now.", "success")
                return redirect(url_for("login"))
            except IntegrityError:
                error = "That registration number or email is already registered."
        flash(error, "danger")
    return render_template("auth.html", mode="signup")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        reg = form("registration_no")[0].upper()
        rows = query("SELECT * FROM students WHERE registration_no=?", (reg,))
        if rows and check_password_hash(rows[0]["password_hash"], request.form.get("password","")):
            sign_in("student", rows[0]["id"], rows[0]["full_name"])
            return redirect(url_for("dashboard"))
        flash("Incorrect registration number or password.", "danger")
    return render_template("auth.html", mode="login")

@app.route("/admin/login", methods=["GET","POST"])
def admin_login():
    if request.method == "POST":
        rows = query("SELECT * FROM admins WHERE username=?", (form("username")[0],))
        if rows and check_password_hash(rows[0]["password_hash"], request.form.get("password","")):
            sign_in("admin", rows[0]["id"], "Administrator")
            return redirect(url_for("admin_dashboard"))
        flash("Incorrect username or password.", "danger")
    return render_template("auth.html", mode="admin")

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

def counts(where="1", args=()):
    found = dict(query(f"SELECT status,COUNT(*) FROM complaints WHERE {where} GROUP BY status", args))
    return {"Total": sum(found.values()), **{s: found.get(s, 0) for s in STATUSES}}

def search(student=None):
    where, args = ["1"], []
    if student:
        where.append("c.student_id=?"); args.append(student)
    q = request.args.get("q","").strip()
    if q:
        where.append("(s.full_name LIKE ? OR s.registration_no LIKE ? OR CONCAT('CC-',LPAD(c.id,5,'0')) LIKE ? OR c.title LIKE ?)")
        args += [f"%{q}%"] * 4
    for key in ("category","status"):
        if request.args.get(key):
            where.append(f"c.{key}=?"); args.append(request.args[key])
    return query(f"{SELECT} WHERE {' AND '.join(where)} ORDER BY c.id DESC", args)

@app.get("/student")
@role("student")
def dashboard():
    return render_template("dashboard.html", stats=counts("student_id=?", (session["uid"],)),
                           rows=search(session["uid"])[:5])

@app.route("/student/submit", methods=["GET","POST"])
@role("student")
def submit():
    if request.method == "POST":
        title, cat, loc, desc = form("title","category","location","description")
        if not title or not desc or cat not in CATEGORIES or loc not in LOCATIONS:
            flash("Fill in every field, including the description.", "danger")
        else:
            new = query("INSERT INTO complaints(student_id,title,category,location,description) VALUES(?,?,?,?,?)",
                        (session["uid"], title, cat, loc, desc))[0]["id"]
            flash(f"Complaint submitted. Your complaint ID is CC-{new:05d}.", "success")
            return redirect(url_for("mine"))
    return render_template("submit.html")

@app.get("/student/complaints")
@role("student")
def mine():
    return render_template("list.html", rows=search(session["uid"]))

@app.get("/student/complaints/<int:cid>")
@role("student")
def detail(cid):
    rows = query(f"{SELECT} WHERE c.id=? AND c.student_id=?", (cid, session["uid"]))
    if not rows: abort(404)
    return render_template("detail.html", c=rows[0])

@app.get("/student/profile")
@role("student")
def profile():
    return render_template("profile.html", s=query("SELECT * FROM students WHERE id=?", (session["uid"],))[0])

@app.get("/admin")
@role("admin")
def admin_dashboard():
    stats = counts()
    group = lambda expr: [list(r) for r in query(f"SELECT {expr},COUNT(*) FROM complaints GROUP BY 1 ORDER BY 1")]
    return render_template("dashboard.html", stats=stats, rows=search()[:5], today=date.today().strftime("%d %B %Y"),
        students=query("SELECT COUNT(*) FROM students")[0][0],
        rate=round(100 * stats["Resolved"] / stats["Total"]) if stats["Total"] else 0,
        charts=[["By category","pie",group("category")], ["By status","doughnut",group("status")],
                ["By month","bar",group("DATE_FORMAT(created_at,'%Y-%m')")]])

@app.get("/admin/complaints")
@role("admin")
def manage():
    return render_template("list.html", rows=search())

@app.route("/admin/complaints/<int:cid>", methods=["GET","POST"])
@role("admin")
def admin_detail(cid):
    rows = query(f"{SELECT} WHERE c.id=?", (cid,))
    if not rows: abort(404)
    if request.method == "POST":
        status, note = form("status","response")
        if status not in STATUSES: abort(400)
        query("UPDATE complaints SET status=?,admin_response=?,updated_at=CURRENT_TIMESTAMP WHERE id=?", (status, note, cid))
        flash("Complaint updated.", "success")
        return redirect(url_for("admin_detail", cid=cid))
    return render_template("detail.html", c=rows[0])

@app.post("/admin/complaints/<int:cid>/delete")
@role("admin")
def delete(cid):
    query("DELETE FROM complaints WHERE id=?", (cid,))
    flash("Complaint deleted.", "success")
    return redirect(url_for("manage"))

@app.get("/admin/export.csv")
@role("admin")
def export():
    out = io.StringIO(); w = csv.writer(out)
    keys = ["code","full_name","registration_no","department","title","category","location","description","status","admin_response","created_at"]
    w.writerow(keys)
    safe = lambda v: "'" + v if str(v).startswith(("=","+","-","@")) else v
    for r in query(SELECT + " ORDER BY c.id"):
        w.writerow([safe(r[k] or "") for k in keys])
    return Response(out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=complaints.csv"})

if __name__ == "__main__":
    if "seed" in sys.argv:
        seed(); print("Sample data added.")
    else:
        app.run(debug=os.getenv("FLASK_DEBUG") == "1")
