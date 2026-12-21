import os, re
import pymysql
from pymysql.err import IntegrityError  # used by app.py
from werkzeug.security import generate_password_hash

class Row:
    """A result row: row["name"], row.name and row[0] all work."""
    def __init__(self, d):
        self._d = {k: str(v) if hasattr(v, "isoformat") else v for k, v in d.items()}
    def __getitem__(self, k):
        return list(self._d.values())[k] if isinstance(k, int) else self._d[k]
    def __getattr__(self, k):
        try: return self.__dict__["_d"][k]
        except KeyError: raise AttributeError(k)
    def __iter__(self): return iter(self._d.values())
    def __len__(self): return len(self._d)

def db_name():
    return re.sub(r"\W", "", os.getenv("MYSQL_DB", "campuscare")) or "campuscare"

def connect(with_db=True):
    return pymysql.connect(host=os.getenv("MYSQL_HOST", "localhost"), port=int(os.getenv("MYSQL_PORT", "3306")),
                           user=os.getenv("MYSQL_USER", "root"), password=os.getenv("MYSQL_PASSWORD", ""),
                           database=db_name() if with_db else None, charset="utf8mb4",
                           cursorclass=pymysql.cursors.DictCursor)

def query(sql, args=()):
    con = connect()
    try:
        cur = con.cursor()
        cur.execute(sql.replace("?", "%s"), args or None)
        con.commit()
        rows = [Row(r) for r in cur.fetchall()]
        return rows or ([Row({"id": cur.lastrowid})] if sql.lstrip().upper().startswith("INSERT") else rows)
    finally:
        con.close()

def init_db():
    con = connect(False)
    cur = con.cursor()
    cur.execute(f"CREATE DATABASE IF NOT EXISTS `{db_name()}` CHARACTER SET utf8mb4")
    cur.execute(f"USE `{db_name()}`")
    cur.execute("""CREATE TABLE IF NOT EXISTS students(id INT AUTO_INCREMENT PRIMARY KEY,
      full_name VARCHAR(255) NOT NULL, registration_no VARCHAR(100) NOT NULL UNIQUE, email VARCHAR(190) NOT NULL UNIQUE,
      department VARCHAR(255) NOT NULL, password_hash VARCHAR(255) NOT NULL, created_at DATETIME DEFAULT CURRENT_TIMESTAMP) ENGINE=InnoDB""")
    cur.execute("""CREATE TABLE IF NOT EXISTS admins(id TINYINT PRIMARY KEY CHECK(id=1),
      username VARCHAR(100) NOT NULL UNIQUE, password_hash VARCHAR(255) NOT NULL) ENGINE=InnoDB""")
    cur.execute("""CREATE TABLE IF NOT EXISTS complaints(id INT AUTO_INCREMENT PRIMARY KEY, student_id INT NOT NULL,
      category VARCHAR(50) NOT NULL, location VARCHAR(80) NOT NULL, title VARCHAR(255) NOT NULL, description TEXT NOT NULL,
      status VARCHAR(20) DEFAULT 'Pending' CHECK(status IN('Pending','In Progress','Resolved','Rejected')),
      admin_response TEXT, created_at DATETIME DEFAULT CURRENT_TIMESTAMP, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
      FOREIGN KEY(student_id) REFERENCES students(id)) ENGINE=InnoDB""")
    cur.execute("INSERT IGNORE INTO admins(id,username,password_hash) VALUES(1,'admin',%s)", (generate_password_hash("admin123"),))
    con.commit(); con.close()

def seed():
    if query("SELECT 1 FROM students"):
        return
    sid = query("INSERT INTO students(full_name,registration_no,email,department,password_hash) VALUES(?,?,?,?,?)",
                ("Ayesha Khan", "FA23-BSE-001", "ayesha@example.edu", "Software Engineering",
                 generate_password_hash("student123")))[0]["id"]
    for c, l, t, s in [("Internet","Library","Wi-Fi keeps dropping","Pending"),
                       ("Electricity","Academic Block","Ceiling fan not working","In Progress"),
                       ("Furniture","Computer Science Block","Broken chair in Room 12","Resolved")]:
        query("INSERT INTO complaints(student_id,category,location,title,description,status) VALUES(?,?,?,?,?,?)",
              (sid, c, l, t, t + ". Please inspect.", s))
