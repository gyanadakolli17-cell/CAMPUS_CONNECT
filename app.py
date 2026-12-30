# Campus Connect: a website where students help each other.
# This file is the server: settings, database tables and every page.
import os
import re
from datetime import datetime, timedelta, timezone
from io import BytesIO
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, send_file, g, has_request_context
import sqlite3
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

# Create the Flask app
app = Flask(__name__)

# Reads a saved time as a UTC date and time.
# Gives None when the time is empty or can't be read.
def saved_time_utc(value):
    if not value:
        return None
    # SQLite gives the time as text, PostgreSQL gives a datetime
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    # Times are saved in UTC
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value

# Turns a saved time into text like "5 min ago" or "3 days ago".
# Use it in a page like this: {{ question.created_at|time_ago }}
@app.template_filter("time_ago")
def time_ago(value):
    value = saved_time_utc(value)
    if value is None:
        return ""

    # Compare with the current UTC time
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    seconds = max(0, int((now - value).total_seconds()))

    # Adds an "s" when needed: "1 day ago", "2 days ago"
    def ago(amount, unit):
        return f"{amount} {unit}{'' if amount == 1 else 's'} ago"

    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return ago(seconds // 3600, "hour")
    if seconds < 30 * 86400:
        return ago(seconds // 86400, "day")
    if seconds < 365 * 86400:
        return ago(seconds // (30 * 86400), "month")
    return ago(seconds // (365 * 86400), "year")

# Turns a saved time into standard UTC text, e.g. "2026-12-30T14:05:00Z".
# The chat page uses it to show "Today" and "Yesterday" in each student's own time zone.
@app.template_filter("iso_utc")
def iso_utc(value):
    value = saved_time_utc(value)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ") if value else ""

# Key used to sign the login cookie. The live site sets its own SECRET_KEY.
app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY",
    "local-development-only-change-before-deployment"
)

# Login cookie: JavaScript can't read it, and other sites can't send it
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# Send the cookie only over HTTPS when SESSION_COOKIE_SECURE is true
app.config["SESSION_COOKIE_SECURE"] = (
    os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
)

# Students are logged out after 2 hours
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=2)

# Folder of this file, used to find the local database file
BASE_DIR = Path(__file__).resolve().parent
# Set on the live site (PostgreSQL on Supabase).
# Empty on your own computer, where SQLite is used instead.
DATABASE_URL = os.environ.get("DATABASE_URL")

# Browsers keep style.css and app.js for a day instead of downloading them on every page
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = timedelta(days=1)

# Adds ?v=<time the file last changed> to links to static files,
# so after an update browsers fetch the new version straight away
@app.url_defaults
def add_static_version(endpoint, values):
    if endpoint == "static" and "filename" in values:
        file = BASE_DIR / "static" / values["filename"]
        if file.exists():
            values["v"] = int(file.stat().st_mtime)

# Live site: a pool keeps a few database connections open and reuses them.
# Opening a new connection to Supabase takes 2-3 seconds, so reusing them
# makes every page much faster.
db_pool = None
if DATABASE_URL:
    from psycopg_pool import ConnectionPool
    db_pool = ConnectionPool(
        DATABASE_URL,
        min_size=1,
        max_size=4,
        # prepare_threshold=None keeps it working with Supabase's connection pooler
        kwargs={"row_factory": dict_row, "prepare_threshold": None},
        # Checks that a connection still works before handing it out
        check=ConnectionPool.check_connection,
        # Closes connections that were not used for 5 minutes
        max_idle=300,
    )

# A connection from the pool. It works like a normal connection,
# but close() gives it back to the pool instead of closing it.
class PooledConnection:
    def __init__(self):
        self._conn = db_pool.getconn()

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def close(self):
        if self._conn is not None:
            db_pool.putconn(self._conn)
            self._conn = None

# Opens a connection to the database.
# Rows can be read by column name, e.g. row["email"].
def get_db_connection():
    if db_pool:
        # Live site: PostgreSQL, using a connection from the pool
        conn = PooledConnection()
        # Remember it, so it goes back to the pool even if a page forgets close()
        if has_request_context():
            g.setdefault("db_connections", []).append(conn)
        return conn
    # Your computer: the SQLite file next to this script
    DB_PATH = BASE_DIR / "campus_connect.db"

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    # Needed in SQLite so ON DELETE CASCADE works
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

# After every page: give back any connection the page did not close
@app.teardown_request
def return_db_connections(error=None):
    for conn in g.pop("db_connections", []):
        conn.close()

# Runs a query that uses ? for its values.
# PostgreSQL uses %s instead of ?, so they are swapped there.
def execute_query(conn, query, params=()):

    if DATABASE_URL:
        query = query.replace("?", "%s")

    return conn.execute(query, params)

# Creates the tables if they don't exist yet. Runs every time the app starts.
def create_tables():
    conn = get_db_connection()

    if DATABASE_URL:
        # Auto-numbered id column, written the PostgreSQL way
        id_type = "BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY"
        fk_id_type = "BIGINT"
    else:
        # The same for SQLite
        id_type = "INTEGER PRIMARY KEY AUTOINCREMENT"
        fk_id_type = "INTEGER"

    # Questions asked on the Ask the Community page
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS Questions (
            question_id {id_type},
            question_text TEXT NOT NULL,
            category TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            user_id {fk_id_type}
        )
    """)
    # Answers to questions. Deleting a question deletes its answers.
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS Answers (
            answer_id {id_type},
            question_id {fk_id_type} NOT NULL,
            answer_text TEXT NOT NULL,
            FOREIGN KEY (question_id)
                REFERENCES Questions(question_id)
                ON DELETE CASCADE
        )
    """)
    # Student accounts. Only a hash of the password is saved.
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS Users (
            user_id {id_type},
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            department TEXT NOT NULL,
            year TEXT NOT NULL,
            password_hash TEXT NOT NULL
        )
    """)
    # Projects shared on the Projects page
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS Projects (
            project_id {id_type},
            title TEXT NOT NULL UNIQUE,
            category TEXT NOT NULL,
            visual_class TEXT NOT NULL,
            visual_label TEXT NOT NULL,
            tag_label TEXT NOT NULL,
            availability TEXT NOT NULL,
            description TEXT NOT NULL,
            tech_stack TEXT NOT NULL,
            roles_needed TEXT NOT NULL,
            lead_info TEXT NOT NULL,
            user_id {fk_id_type}
        )
    """)
    # Students who sent interest in a project
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS ProjectInterests (
            interest_id {id_type},
            project_id {fk_id_type} NOT NULL,
            student_name TEXT NOT NULL,
            student_email TEXT NOT NULL,
            contribution TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (project_id)
                REFERENCES Projects(project_id)
                ON DELETE CASCADE
        )
    """)
    # Profiles shown on the Student Profiles page.
    # The table keeps its old name (Seniors) so the live database doesn't need changing.
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS Seniors (
            senior_id {id_type},
            full_name TEXT NOT NULL UNIQUE,
            department TEXT NOT NULL,
            department_name TEXT NOT NULL,
            year TEXT NOT NULL,
            initials TEXT NOT NULL,
            avatar_class TEXT NOT NULL,
            bio TEXT NOT NULL,
            topic TEXT NOT NULL,
            tags TEXT NOT NULL,
            availability TEXT NOT NULL,
            response_time TEXT NOT NULL
        )
    """)

    # Private chat messages between two students
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS Messages (
            message_id {id_type},
            sender_id {fk_id_type} NOT NULL,
            recipient_id {fk_id_type} NOT NULL,
            body TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            read_at TIMESTAMP
        )
    """)

    # Files sent in private chats (one per message at most).
    # Deleting the message deletes its file too.
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS ChatFiles (
            message_id {fk_id_type} PRIMARY KEY,
            file_name TEXT NOT NULL,
            file_data {"BYTEA" if DATABASE_URL else "BLOB"} NOT NULL,
            FOREIGN KEY (message_id)
                REFERENCES Messages(message_id)
                ON DELETE CASCADE
        )
    """)

    # Students who blocked someone in a private chat.
    # While either of two students has blocked the other, neither can send messages in their chat.
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS Blocks (
            blocker_id {fk_id_type} NOT NULL,
            blocked_id {fk_id_type} NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (blocker_id, blocked_id)
        )
    """)

    # Reports about a student, sent from a private chat. Only the admin sees them.
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS Reports (
            report_id {id_type},
            reporter_id {fk_id_type} NOT NULL,
            reported_id {fk_id_type} NOT NULL,
            reason TEXT NOT NULL,
            details TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Columns added after the first version, so older databases get them too.
    # user_id = the account that created the row
    for table in ("Questions", "Projects", "Seniors", "Answers"):
        if DATABASE_URL:
            conn.execute(
                f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS user_id BIGINT"
            )
        else:
            columns = [
                row["name"] for row in conn.execute(f"PRAGMA table_info({table})")
            ]
            if "user_id" not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN user_id INTEGER")

    # Optional link to the project (GitHub, demo, Drive...)
    if DATABASE_URL:
        conn.execute("ALTER TABLE Projects ADD COLUMN IF NOT EXISTS project_url TEXT")
    else:
        project_columns = [
            row["name"] for row in conn.execute("PRAGMA table_info(Projects)")
        ]
        if "project_url" not in project_columns:
            conn.execute("ALTER TABLE Projects ADD COLUMN project_url TEXT")

    # When a question was last edited (empty = never)
    if DATABASE_URL:
        conn.execute("ALTER TABLE Questions ADD COLUMN IF NOT EXISTS edited_at TIMESTAMP")
    else:
        question_columns = [
            row["name"] for row in conn.execute("PRAGMA table_info(Questions)")
        ]
        if "edited_at" not in question_columns:
            conn.execute("ALTER TABLE Questions ADD COLUMN edited_at TIMESTAMP")

    # When an answer was last edited (empty = never)
    if DATABASE_URL:
        conn.execute("ALTER TABLE Answers ADD COLUMN IF NOT EXISTS edited_at TIMESTAMP")
    else:
        answer_columns = [
            row["name"] for row in conn.execute("PRAGMA table_info(Answers)")
        ]
        if "edited_at" not in answer_columns:
            conn.execute("ALTER TABLE Answers ADD COLUMN edited_at TIMESTAMP")

    # When a chat message was last edited (empty = never)
    if DATABASE_URL:
        conn.execute("ALTER TABLE Messages ADD COLUMN IF NOT EXISTS edited_at TIMESTAMP")
    else:
        message_columns = [
            row["name"] for row in conn.execute("PRAGMA table_info(Messages)")
        ]
        if "edited_at" not in message_columns:
            conn.execute("ALTER TABLE Messages ADD COLUMN edited_at TIMESTAMP")

    # When an answer was posted (older answers stay empty)
    if DATABASE_URL:
        conn.execute("ALTER TABLE Answers ADD COLUMN IF NOT EXISTS created_at TIMESTAMP")
    else:
        answer_columns = [
            row["name"] for row in conn.execute("PRAGMA table_info(Answers)")
        ]
        if "created_at" not in answer_columns:
            conn.execute("ALTER TABLE Answers ADD COLUMN created_at TIMESTAMP")

    conn.commit()
    conn.close()

# Home page
@app.route("/")
def home():
    return render_template("home.html")

# Log out and go back to the home page
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

# Information page. Its cards come from get_notices() further down.
@app.route("/information")
def information():
    return render_template("information.html")

# Ask the Community page: all questions with their answers
@app.route("/ask-seniors")
def ask_community():

    conn = get_db_connection()

    # Every question, newest first, with the name and year of the student who asked
    questions = conn.execute(
        """SELECT q.*, u.full_name AS author_name, u.year AS author_year
        FROM Questions q
        LEFT JOIN Users u ON u.user_id = q.user_id
        ORDER BY q.question_id DESC"""
    ).fetchall()

    answers_by_question = {}

    for q in questions:
        # Its answers, oldest first, with the writer's name and year,
        # and whether the writer has a profile (for the Mentor badge)
        answers_by_question[q["question_id"]] = execute_query(
            conn,
            """SELECT a.*, u.full_name AS author_name, u.year AS author_year,
                   s.senior_id AS author_senior_id
            FROM Answers a
            LEFT JOIN Users u ON u.user_id = a.user_id
            LEFT JOIN Seniors s ON s.user_id = a.user_id
            WHERE a.question_id = ?
            ORDER BY a.answer_id ASC""",
            (q["question_id"],)
        ).fetchall()

    # Mentors (profiles with an account) who are open to questions, for the private chat box
    chat_mentors = execute_query(
        conn,
        """SELECT user_id, full_name, topic, response_time
        FROM Seniors
        WHERE user_id IS NOT NULL AND user_id != ? AND availability != ?
        ORDER BY full_name""",
        (session.get("user_id") or 0, "Not taking questions right now")
    ).fetchall()

    conn.close()

    return render_template(
        "ask_community.html",
        questions=questions,
        answers_by_question=answers_by_question,
        chat_mentors=chat_mentors,
        profile_topics=PROFILE_TOPICS
    )

# Projects page: every shared project
@app.route("/projects")
def projects():
    conn = get_db_connection()

    projects = conn.execute(
        "SELECT * FROM Projects ORDER BY project_id"
    ).fetchall()

    conn.close()

    return render_template("projects.html", projects=projects, domains=PROJECT_DOMAINS)

# Project categories: name -> (filter code, banner colour, banner text).
# The first category a project picks decides its banner colour.
PROJECT_DOMAINS = {
    "AR/VR": ("design", "visual-purple", "AR/VR"),
    "AI/ML": ("ai", "visual-blue", "AI/ML"),
    "IoT / Hardware": ("social", "visual-green", "IOT / HARDWARE"),
    "Cybersecurity": ("web", "visual-orange", "CYBERSECURITY"),
    "Web Development": ("web", "visual-orange", "WEB"),
    "Cloud Security": ("ai", "visual-blue", "CLOUD"),
    "NLP": ("ai", "visual-purple", "NLP"),
    "Other": ("design", "visual-purple", "OTHER")
}

# Old category names -> new names (see rename_old_project_categories)
OLD_CATEGORY_NAMES = {
    "Artificial Intelligence & Machine Learning": "AI/ML",
    "IoT & Embedded Systems": "IoT / Hardware",
    "Electronics & Hardware": "IoT / Hardware",
}

# Choices for "Who are you looking for?" on the project form
PROJECT_AVAILABILITY = (
    "Open for 1st/2nd Year",
    "Open for 1st Year",
    "Open for 2nd Year",
    "Open for 2nd/3rd Year",
    "1 Spot Available",
    "2 Spots Available",
    "Open to All Years",
    "Team Full / Showcase Only",
    "Open to collaborators",
    "Not recruiting currently"
)
# Choices that mean the team is not looking for members
NOT_RECRUITING = ("Team Full / Showcase Only", "Not recruiting currently")
# Lets the HTML pages use this list
app.jinja_env.globals["PROJECT_AVAILABILITY"] = PROJECT_AVAILABILITY

# Reads and checks the add/edit project form.
# Returns (values, None) if it is fine, or (None, error message).
def read_project_form(form):

    title = form.get("title", "").strip()
    domains = [d.strip() for d in form.getlist("domain") if d.strip()]
    domains = list(dict.fromkeys(domains))
    other_category = " ".join(form.get("other_category", "").replace(",", " ").split())
    description = form.get("description", "").strip()
    raw_tech = form.get("tech_stack", "").strip()

    # Technologies can be typed with commas ("Python, Flask") or with spaces
    if "," in raw_tech:
        tech_items = raw_tech.split(",")
    else:
        tech_items = raw_tech.split()

    tech_items = [item.strip() for item in tech_items if item.strip()]
    tech_stack = ", ".join(tech_items) or "Not specified"
    department = form.get("department", "").strip() or "Student"
    year = form.get("year", "").strip()
    lead_name = form.get("lead_info", "").strip()
    availability_choice = form.get("availability", "").strip()
    seeking = form.get("seeking", "No").strip()
    roles = form.get("roles", "").strip()
    project_url = form.get("project_url", "").strip()

    # Required fields and length limits
    if not title or not domains or not description:
        return None, "Please fill in all required fields."

    if len(title) > 120 or len(description) > 1500:
        return None, "Title or description is too long."

    if len(tech_stack) > 300 or len(roles) > 300:
        return None, "Technology stack or roles information is too long."

    if len(department) > 100 or len(year) > 40:
        return None, "Department or year information is too long."

    if len(lead_name) > 180:
        return None, "Project leader information is too long."

    if availability_choice and availability_choice not in PROJECT_AVAILABILITY:
        return None, 'Please choose a valid option for "Who are you looking for?".'

    if not availability_choice and seeking not in ["Yes", "No"]:
        return None, "Invalid collaboration option."

    # Only real web links, so a link can't run code like "javascript:..."
    if project_url and not project_url.lower().startswith(("http://", "https://")):
        return None, "Project link must start with http:// or https://"

    if len(project_url) > 400:
        return None, "Project link is too long."

    if any(d not in PROJECT_DOMAINS for d in domains):
        return None, "Please select a valid project category."

    if len(domains) > 4:
        return None, "Please choose up to 4 categories."

    # "Other" needs a category typed by the student
    if "Other" in domains:
        if not other_category:
            return None, 'You chose "Other". Please type your own category.'
        if len(other_category) > 40:
            return None, "Your own category must be 40 characters or fewer."
    # Text for the card: category names, banner colour and banner text
    labels = [other_category if d == "Other" else d for d in domains]
    tag_label = ", ".join(dict.fromkeys(labels))

    category = " ".join(dict.fromkeys(PROJECT_DOMAINS[d][0] for d in domains))
    visual_class = PROJECT_DOMAINS[domains[0]][1]
    banner_parts = [
        other_category.upper() if d == "Other" else PROJECT_DOMAINS[d][2]
        for d in domains
    ]
    visual_label = " & ".join(dict.fromkeys(banner_parts))

    # Older forms sent Yes/No instead of a choice from the list
    if availability_choice:
        availability = availability_choice
        recruiting = availability_choice not in NOT_RECRUITING
    else:
        recruiting = seeking == "Yes"
        availability = "Open to collaborators" if recruiting else "Not recruiting currently"

    roles_needed = roles or ("Open to collaborators" if recruiting else "No roles listed")

    # Project leader: the typed name, or the logged-in student's name
    lead = (lead_name or session.get("user_name", "Student")).replace("|", "/")
    lead_info = lead

    return {
        "title": title,
        "category": category,
        "visual_class": visual_class,
        "visual_label": visual_label,
        "tag_label": tag_label,
        "availability": availability,
        "description": description,
        "tech_stack": tech_stack,
        "roles_needed": roles_needed,
        "lead_info": lead_info,
        "project_url": project_url or None
    }, None

# Share a project. GET shows the form, POST saves it.
@app.route("/add-project", methods=["GET", "POST"])
def add_project():

    # Only logged-in students can add projects
    if not session.get("user_id"):
        return redirect(url_for("login"))

    # Show the empty form
    if request.method == "GET":
        return render_template(
            "add_project.html", form_data={}, error=None, domains=PROJECT_DOMAINS
        )

    # Check the form. On an error, show it again with what the student typed.
    values, error = read_project_form(request.form)
    if error:
        return render_template(
            "add_project.html", form_data=request.form, error=error,
            domains=PROJECT_DOMAINS
        ), 400

    conn = get_db_connection()

    # Save the project. Two projects can't have the same title.
    try:
        execute_query(
            conn,
            """INSERT INTO Projects
            (title, category, visual_class, visual_label, tag_label,
             availability, description, tech_stack, roles_needed, lead_info,
             project_url, user_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                values["title"], values["category"], values["visual_class"],
                values["visual_label"], values["tag_label"], values["availability"],
                values["description"], values["tech_stack"], values["roles_needed"],
                values["lead_info"], values["project_url"], session["user_id"]
            )
        )
        conn.commit()

    except (sqlite3.IntegrityError, psycopg.IntegrityError):
        conn.close()
        return render_template(
            "add_project.html", form_data=request.form,
            error="A project with this title already exists. Please choose another title.",
            domains=PROJECT_DOMAINS
        ), 400

    conn.close()

    return redirect(url_for("projects"))

# Edit your own project. GET shows the filled-in form, POST saves the changes.
@app.route("/projects/<int:project_id>/edit", methods=["GET", "POST"])
def edit_project(project_id):

    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    conn = get_db_connection()

    # Load the project only if it belongs to this student
    project = execute_query(
        conn,
        "SELECT * FROM Projects WHERE project_id = ? AND user_id = ?",
        (project_id, user_id)
    ).fetchone()

    if project is None:
        conn.close()
        return "Project not found, or you are not allowed to edit it.", 404

    if request.method == "POST":
        values, error = read_project_form(request.form)

        if not error:
            try:
                execute_query(
                    conn,
                    """UPDATE Projects
                    SET title = ?, category = ?, visual_class = ?, visual_label = ?,
                        tag_label = ?, availability = ?, description = ?,
                        tech_stack = ?, roles_needed = ?, lead_info = ?, project_url = ?
                    WHERE project_id = ? AND user_id = ?""",
                    (
                        values["title"], values["category"], values["visual_class"],
                        values["visual_label"], values["tag_label"], values["availability"],
                        values["description"], values["tech_stack"], values["roles_needed"],
                        values["lead_info"], values["project_url"], project_id, user_id
                    )
                )
                conn.commit()
                conn.close()
                return redirect(url_for("projects"))

            except (sqlite3.IntegrityError, psycopg.IntegrityError):
                error = "A project with this title already exists. Please choose another title."

        conn.close()
        return render_template(
            "edit_project.html",
            project_id=project_id,
            form_data=request.form,
            error=error,
            domains=PROJECT_DOMAINS
        ), 400

    # GET: fill the form with the saved project.
    # Older projects saved the leader as "name | department | year".
    lead_parts = project["lead_info"].split(" | ")
    is_seeking = project["availability"] == "Open to collaborators"
    # Saved categories that are not in the list are shown as "Other"
    saved_labels = [label.strip() for label in project["tag_label"].split(",") if label.strip()]
    chosen_domains = [label for label in saved_labels if label in PROJECT_DOMAINS]
    custom_labels = [label for label in saved_labels if label not in PROJECT_DOMAINS]
    if custom_labels:
        chosen_domains.append("Other")

    form_data = {
        "title": project["title"],
        "domain": chosen_domains,
        "other_category": custom_labels[0] if custom_labels else "",
        "description": project["description"],
        "tech_stack": "" if project["tech_stack"] == "Not specified" else project["tech_stack"],
        "department": lead_parts[1] if len(lead_parts) > 1 else "",
        "year": lead_parts[2] if len(lead_parts) > 2 else "",
        "seeking": "Yes" if is_seeking else "No",
        "lead_info": lead_parts[0],
        "availability": project["availability"],
        "roles": (
            project["roles_needed"]
            if project["roles_needed"] not in ("Open to collaborators", "No roles listed")
            else ""
        ),
        "project_url": project["project_url"] or ""
    }

    conn.close()
    return render_template(
        "edit_project.html",
        project_id=project_id,
        form_data=form_data,
        error=None,
        domains=PROJECT_DOMAINS
    )

# A student sends interest in a project.
# It is saved, and the message goes to the owner as a private chat.
# Returns the chat link as JSON, so the page can open the chat.
@app.route("/project-interest", methods=["POST"])
def project_interest():

    user_id = session.get("user_id")
    if not user_id:
        return "Please log in to join a project.", 401

    contribution = request.form.get("message", "").strip()
    project_id = request.form.get("project_id", "").strip()

    # Check the message and the project id
    if not contribution or len(contribution) < 10 or len(contribution) > 400:
        return "Contribution message must be between 10 and 400 characters.", 400

    if not project_id:
        return "Please select a project.", 400

    try:
        project_id = int(project_id)
    except ValueError:
        return "Invalid project selection.", 400

    conn = get_db_connection()

    project = execute_query(
        conn,
        "SELECT project_id, title, user_id FROM Projects WHERE project_id = ?",
        (project_id,)
    ).fetchone()

    if project is None:
        conn.close()
        return "Selected project does not exist.", 404

    # Sample projects have no owner account, and you can't join your own project
    owner_id = project["user_id"]

    if owner_id is None:
        conn.close()
        return "This project has no owner account to message.", 400

    if owner_id == user_id:
        conn.close()
        return "This is your own project.", 400

    # Name and email of the student sending interest
    user = execute_query(
        conn,
        "SELECT full_name, email FROM Users WHERE user_id = ?",
        (user_id,)
    ).fetchone()

    if user is None:
        conn.close()
        session.clear()
        return "Your account was not found. Please log in again.", 401

    student_name = user["full_name"]
    student_email = user["email"]

    # Save the interest and send the message only once per student
    already_joined = execute_query(
        conn,
        """SELECT interest_id FROM ProjectInterests
        WHERE project_id = ? AND student_email = ?""",
        (project_id, student_email)
    ).fetchone()

    if not already_joined:
        execute_query(
            conn,
            """INSERT INTO ProjectInterests
            (project_id, student_name, student_email, contribution)
            VALUES (?, ?, ?, ?)""",
            (project_id, student_name, student_email, contribution)
        )

        execute_query(
            conn,
            "INSERT INTO Messages (sender_id, recipient_id, body) VALUES (?, ?, ?)",
            (
                user_id, owner_id,
                f'Hi! I\'m interested in joining your project "{project["title"]}".\n\n{contribution}'
            )
        )

        conn.commit()

    conn.close()

    return jsonify({"chat_url": url_for("chat", other_id=owner_id)})

# Department codes used in profiles -> full names
PROFILE_DEPARTMENTS = {
    "cse": "Computer Science",
    "ise": "Information Science",
    "ece": "Electronics & Communication",
    "me": "Mechanical Engineering",
    "eee": "Electrical & Electronics",
    "aiml": "AI & Machine Learning",
    "other": "Other"
}

# Departments on the register form -> their short code
ACCOUNT_DEPARTMENTS = {
    "Computer Science and Engineering": "cse",
    "Information Science and Engineering": "ise",
    "Electronics and Communication": "ece",
    "Electrical and Electronics": "eee",
    "Mechanical Engineering": "me",
    "Artificial Intelligence and Machine Learning": "aiml",
    "Other": "other"
}

# Topics a mentor can guide on
PROFILE_TOPICS = {
    "software": "Coding and Software",
    "data": "AI and Data",
    "design": "Design",
    "career": "Internships and Careers"
}
# Years a student can choose
ACCOUNT_YEARS = ("1st Year", "2nd Year", "3rd Year", "4th Year", "Masters", "PhD")

# Choices for a mentor's availability
PROFILE_AVAILABILITY = ("Open to questions", "Not taking questions right now")
# Choices for how quickly a mentor usually replies
PROFILE_RESPONSE_TIMES = (
    "Usually replies within a few hours",
    "Usually replies in a day",
    "Usually replies in 2 days",
    "Usually replies within a week"
)
# Lets the HTML pages use these lists
app.jinja_env.globals["PROFILE_AVAILABILITY"] = PROFILE_AVAILABILITY
app.jinja_env.globals["PROFILE_RESPONSE_TIMES"] = PROFILE_RESPONSE_TIMES

# Name, department and year of an account
def get_account(conn, user_id):
    return execute_query(
        conn,
        "SELECT full_name, department, year FROM Users WHERE user_id = ?",
        (user_id,)
    ).fetchone()

# Builds the profile details from the student's account:
# name, department, year, initials and an avatar colour.
# Returns (details, None) or (None, error message).
def profile_details_from_account(account):

    if account is None:
        return None, "Your account was not found. Please log in again."

    full_name = account["full_name"]
    department = ACCOUNT_DEPARTMENTS.get(account["department"], "other")

    # Initials from the first two names, e.g. "Riya Bhat" -> "RB"
    initials = "".join(part[0] for part in full_name.split()[:2]).upper() or "?"
    avatar_classes = (
        "avatar-blue", "avatar-purple", "avatar-teal",
        "avatar-orange", "avatar-rose", "avatar-green"
    )
    # Pick a colour from the initials, so a name always gets the same colour
    avatar_class = avatar_classes[sum(map(ord, initials)) % len(avatar_classes)]

    return {
        "full_name": full_name,
        "department": department,
        "department_name": (
            PROFILE_DEPARTMENTS[department] if department != "other"
            else account["department"]
        ),
        "year": account["year"],
        "initials": initials,
        "avatar_class": avatar_class
    }, None

# Reads and checks the profile form (topic, skills, bio, availability).
# Returns (values, None) or (None, error message).
def read_profile_form(form):

    topic = form.get("topic", "").strip()
    # Skills typed as "Python, Flask" are saved as "Python,Flask"
    tags = ",".join(
        tag.strip() for tag in form.get("tags", "").split(",")
        if tag.strip()
    )
    bio = form.get("bio", "").strip()
    availability = form.get("availability", "").strip()
    response_time = form.get("response_time", "").strip()

    if not all([topic, tags, bio]):
        return None, "Please complete all fields."

    if len(bio) > 500 or len(tags) > 150:
        return None, "Please keep your bio and skills within the stated limits."

    if topic not in PROFILE_TOPICS:
        return None, "Please choose a valid guidance topic."

    if availability not in PROFILE_AVAILABILITY:
        return None, "Please choose whether you are open to questions."

    if response_time not in PROFILE_RESPONSE_TIMES:
        return None, "Please choose how quickly you usually reply."

    return {
        "topic": topic, "tags": tags, "bio": bio,
        "availability": availability, "response_time": response_time
    }, None

# Shows the Student Profiles page. Used by the routes below.
def render_profiles_page(
    registration_success=False,
    registration_form_open=False,
    registration_error=None,
    form_data=None
):
    conn = get_db_connection()

    profiles = conn.execute(
        "SELECT * FROM Seniors ORDER BY senior_id"
    ).fetchall()

    # For a logged-in student: their account, and their profile if they have one
    account = None
    my_profile = None
    if session.get("user_id"):
        account = get_account(conn, session["user_id"])

        my_profile = execute_query(
            conn,
            "SELECT senior_id FROM Seniors WHERE user_id = ?",
            (session["user_id"],)
        ).fetchone()

    conn.close()

    return render_template(
        "student_profiles.html",
        profiles=profiles,
        account=account,
        my_profile=my_profile,
        registration_success=registration_success,
        registration_form_open=registration_form_open,
        registration_error=registration_error,
        form_data=form_data or {},
        departments=PROFILE_DEPARTMENTS,
        topics=PROFILE_TOPICS
    )

# Student Profiles page.
# ?registered=1 shows a success message, ?register=1 opens the form.
@app.route("/seniors")
def profiles():
    return render_profiles_page(
        registration_success=request.args.get("registered") == "1",
        registration_form_open=request.args.get("register") == "1"
    )

# Create a profile for the logged-in student
@app.route("/register-senior", methods=["GET", "POST"])
def register_profile():

    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    if request.method == "POST":
        conn = get_db_connection()

        # Name, department and year come from the account, the rest from the form
        details, error = profile_details_from_account(get_account(conn, user_id))

        if not error:
            values, error = read_profile_form(request.form)

        if not error:
            # Only one profile per account
            existing = execute_query(
                conn,
                "SELECT senior_id FROM Seniors WHERE user_id = ?",
                (user_id,)
            ).fetchone()

            if existing:
                error = "You already have a profile. Use the Edit button on your card to change it."
            else:
                try:
                    execute_query(
                        conn,
                        """INSERT INTO Seniors
                        (full_name, department, department_name, year,
                         initials, avatar_class, bio, topic, tags,
                         availability, response_time, user_id)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            details["full_name"], details["department"],
                            details["department_name"], details["year"],
                            details["initials"], details["avatar_class"],
                            values["bio"], values["topic"], values["tags"],
                            values["availability"], values["response_time"],                            user_id
                        )
                    )
                    conn.commit()
                    conn.close()
                    return redirect(url_for("profiles", registered="1"))

                except (sqlite3.IntegrityError, psycopg.IntegrityError):
                    error = "A profile with your name already exists."

        conn.close()

        return render_profiles_page(
            registration_form_open=True,
            registration_error=error,
            form_data=request.form
        ), 400

    return render_profiles_page(registration_form_open=True)

# Edit your own profile
@app.route("/seniors/<int:senior_id>/edit", methods=["GET", "POST"])
def edit_profile(senior_id):

    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    conn = get_db_connection()

    # Load the profile only if it belongs to this student
    profile = execute_query(
        conn,
        "SELECT * FROM Seniors WHERE senior_id = ? AND user_id = ?",
        (senior_id, user_id)
    ).fetchone()

    if profile is None:
        conn.close()
        return "Profile not found, or you are not allowed to edit it.", 404

    account = get_account(conn, user_id)

    if request.method == "POST":
        details, error = profile_details_from_account(account)

        if not error:
            values, error = read_profile_form(request.form)

        if not error:
            try:
                execute_query(
                    conn,
                    """UPDATE Seniors
                    SET full_name = ?, department = ?, department_name = ?, year = ?,
                        initials = ?, avatar_class = ?, bio = ?, topic = ?, tags = ?,
                        availability = ?, response_time = ?
                    WHERE senior_id = ? AND user_id = ?""",
                    (
                        details["full_name"], details["department"],
                        details["department_name"], details["year"],
                        details["initials"], details["avatar_class"],
                        values["bio"], values["topic"], values["tags"],
                        values["availability"], values["response_time"],
                        senior_id, user_id
                    )
                )
                conn.commit()
                conn.close()
                return redirect(url_for("profiles"))

            except (sqlite3.IntegrityError, psycopg.IntegrityError):
                error = "A profile with your name already exists."

        conn.close()
        return render_template(
            "edit_profile.html",
            senior_id=senior_id,
            account=account,
            form_data=request.form,
            error=error,
            topics=PROFILE_TOPICS
        ), 400

    # GET: fill the form with the saved profile
    form_data = {
        "topic": profile["topic"],
        "tags": profile["tags"].replace(",", ", "),
        "bio": profile["bio"],
        "availability": profile["availability"],
        "response_time": profile["response_time"]
    }

    conn.close()
    return render_template(
        "edit_profile.html",
        senior_id=senior_id,
        account=account,
        form_data=form_data,
        error=None,
        topics=PROFILE_TOPICS
    )

# Delete your own profile
@app.route("/seniors/<int:senior_id>/delete", methods=["POST"])
def delete_profile(senior_id):

    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    conn = get_db_connection()

    execute_query(
        conn,
        "DELETE FROM Seniors WHERE senior_id = ? AND user_id = ?",
        (senior_id, user_id)
    )

    conn.commit()
    conn.close()

    return redirect(url_for("profiles"))

# My Account page: see your details and change your department and year
@app.route("/account", methods=["GET", "POST"])
def account():

    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    conn = get_db_connection()

    user = execute_query(
        conn,
        "SELECT full_name, email, department, year FROM Users WHERE user_id = ?",
        (user_id,)
    ).fetchone()

    if user is None:
        conn.close()
        session.clear()
        return redirect(url_for("login"))

    profile = execute_query(
        conn,
        "SELECT senior_id FROM Seniors WHERE user_id = ?",
        (user_id,)
    ).fetchone()

    error = None

    if request.method == "POST":
        year = request.form.get("year", "").strip()
        department = request.form.get("department", "").strip()
        # The department must be from the list, or stay as it was
        department_ok = department in ACCOUNT_DEPARTMENTS or department == user["department"]

        # "Other": use the department the student typed
        if department == "Other":
            department = request.form.get("department_other", "").strip()
            department_ok = 0 < len(department) <= 100

        if year not in ACCOUNT_YEARS and year != user["year"]:
            error = "Please choose a valid year."

        elif not department_ok:
            error = "Please choose or type a valid department."

        else:
            # Save the new department and year
            execute_query(
                conn,
                "UPDATE Users SET year = ?, department = ? WHERE user_id = ?",
                (year, department, user_id)
            )

            # Keep the profile the same as the account
            if profile:
                details, _ = profile_details_from_account(get_account(conn, user_id))
                execute_query(
                    conn,
                    """UPDATE Seniors
                    SET year = ?, department = ?, department_name = ?
                    WHERE user_id = ?""",
                    (year, details["department"], details["department_name"], user_id)
                )

            conn.commit()
            conn.close()
            # Tell the page what changed, so it shows the right message
            changed = "none"
            if department != user["department"] and year != user["year"]:
                changed = "both"
            elif department != user["department"]:
                changed = "department"
            elif year != user["year"]:
                changed = "year"

            return redirect(url_for("account", updated=changed))

    conn.close()

    return render_template(
        "account.html",
        user=user,
        years=ACCOUNT_YEARS,
        departments=ACCOUNT_DEPARTMENTS,
        has_profile=profile is not None,
        error=error,
        updated=request.args.get("updated"),
        password_changed=request.args.get("password_changed") == "1",
        password_error=PASSWORD_ERRORS.get(request.args.get("password_error"))
    ), (400 if error else 200)

# Message for each problem when changing the password
PASSWORD_ERRORS = {
    "empty": "Please fill in all three password boxes.",
    "wrong": "Your current password is incorrect.",
    "short": "Your new password must be at least 8 characters.",
    "mismatch": "The new passwords do not match.",
    "same": "Your new password must be different from your current one."
}

# Change password (form on the My Account page)
@app.route("/account/password", methods=["POST"])
def change_password():

    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm_password = request.form.get("confirm_password", "")

    if not current_password or not new_password or not confirm_password:
        return redirect(url_for("account", password_error="empty"))

    conn = get_db_connection()

    user = execute_query(
        conn,
        "SELECT password_hash FROM Users WHERE user_id = ?",
        (user_id,)
    ).fetchone()

    if user is None:
        conn.close()
        session.clear()
        return redirect(url_for("login"))

    # Check the current password and the new one
    error = None
    if not check_password_hash(user["password_hash"], current_password):
        error = "wrong"
    elif len(new_password) < 8:
        error = "short"
    elif new_password != confirm_password:
        error = "mismatch"
    elif new_password == current_password:
        error = "same"

    if error:
        conn.close()
        return redirect(url_for("account", password_error=error))

    # Save only a hash of the new password, never the password itself
    execute_query(
        conn,
        "UPDATE Users SET password_hash = ? WHERE user_id = ?",
        (generate_password_hash(new_password), user_id)
    )
    conn.commit()
    conn.close()

    return redirect(url_for("account", password_changed="1"))

# Log in with email and password
@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            return render_template(
                "login.html",
                error="Please enter your email and password."
            )

        conn = get_db_connection()

        user = execute_query(
            conn,
            "SELECT * FROM Users WHERE email = ?",
            (email,)
        ).fetchone()

        conn.close()

        if not user:
            return render_template(
            "login.html",
            error="This email is not registered. Please register first."
            )

        if not check_password_hash(user["password_hash"], password):
            return render_template(
            "login.html",
            error="Incorrect password. Please try again."
            )

        # Remember who is logged in (for 2 hours)
        session["user_id"] = user["user_id"]
        session["user_name"] = user["full_name"]
        session.permanent = True

        return redirect(url_for("home"))

    return render_template("login.html")

# Create an account. The student is logged in straight after registering.
@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        department_choice = request.form.get("department", "").strip()
        year_choice = request.form.get("year", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        # "Other" lets the student type their own department or year
        department = (
            request.form.get("department_other", "").strip()
            if department_choice == "Other" else department_choice
        )
        year = (
            request.form.get("year_other", "").strip()
            if year_choice == "Other" else year_choice
        )

        if not all([full_name, email, department, year,
                    password, confirm_password]):
            return render_template(
                "register.html",
                error="Please fill in all fields."
            )

        if department_choice not in ACCOUNT_DEPARTMENTS or (
            year_choice not in ACCOUNT_YEARS and year_choice != "Other"
        ):
            return render_template(
                "register.html",
                error="Please choose a valid department and year."
            )

        if len(department) > 100 or len(year) > 40:
            return render_template(
                "register.html",
                error="Department or year is too long."
            )

        # The email must look complete, like name@gmail.com.
        # Typos like name@gmail.co are refused too.
        email_ok = re.fullmatch(r"[^@\s]+@([a-z0-9-]+\.)+[a-z]{2,}", email)
        domain = email.split("@")[-1]
        if not email_ok or (domain.startswith("gmail.") and domain != "gmail.com"):
            return render_template(
                "register.html",
                error="Please enter your full email address, like name@gmail.com."
            )

        if len(password) < 8:
            return render_template(
                "register.html",
                error="Password must contain at least 8 characters."
            )

        if password != confirm_password:
            return render_template(
                "register.html",
                error="Passwords do not match."
            )

        # Save only a hash of the password, never the password itself
        password_hash = generate_password_hash(password)

        conn = get_db_connection()

        # The same email can't be registered twice
        try:
            execute_query(
                conn,
            """INSERT INTO Users
            (full_name, email, department, year, password_hash)
            VALUES (?, ?, ?, ?, ?)""",
        (full_name, email, department, year, password_hash)
            )

            conn.commit()

        except (sqlite3.IntegrityError, psycopg.IntegrityError):
            conn.close()
            return render_template(
                "register.html",
                error="This email is already registered."
            )

        # Log the new student in
        user = execute_query(
            conn,
            "SELECT user_id, full_name FROM Users WHERE email = ?",
            (email,)
        ).fetchone()

        conn.close()

        session.clear()
        session["user_id"] = user["user_id"]
        session["user_name"] = user["full_name"]
        session.permanent = True

        return redirect(url_for("home"))

    return render_template("register.html")

# Post a new question from the Ask the Community page
@app.route("/questions", methods=["POST"])
def questions():

    if request.method == "POST":

        if not session.get("user_id"):
            return redirect(url_for("login"))

        title = request.form.get("title", "").strip()
        details = request.form.get("details", "").strip()
        category = request.form.get("category", "").strip()

        # Topics a question can have
        allowed_categories = [
        "General",
        "Academics",
        "Placements",
        "College life",
        "Career",
        "Projects"
        ]

        if (
            len(title) >= 8
            and len(details) >= 10
            and category in allowed_categories
        ):

            # The title and details are saved together as one text
            question_text = title + "\n\nDetails:\n" + details

            conn = get_db_connection()

            execute_query(
                conn,
                """INSERT INTO Questions
                (question_text, category, user_id)
                VALUES (?, ?, ?)""",
                (question_text, category, session["user_id"])
            )

            conn.commit()
            conn.close()

        return redirect(url_for("ask_community"))

# Post an answer to a question
@app.route("/answer/<int:question_id>", methods=["POST"])
def submit_answer(question_id):

    if not session.get("user_id"):
        return redirect(url_for("login"))

    answer_text = request.form.get("answer_text", "").strip()

    if answer_text:
        conn = get_db_connection()

        question = execute_query(
            conn,
            "SELECT question_id FROM Questions WHERE question_id = ?",
            (question_id,)
        ).fetchone()

        if question:
            execute_query(
                conn,
                """INSERT INTO Answers (question_id, answer_text, user_id, created_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)""",
                (question_id, answer_text, session["user_id"])
            )

            conn.commit()

        conn.close()

    return redirect(url_for("ask_community"))

# Edit your own answer
@app.route("/answers/<int:answer_id>/edit", methods=["POST"])
def edit_answer(answer_id):

    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    answer_text = request.form.get("answer_text", "").strip()

    if len(answer_text) < 5:
        return "Your answer must be at least 5 characters long.", 400

    conn = get_db_connection()

    answer = execute_query(
        conn,
        "SELECT answer_text FROM Answers WHERE answer_id = ? AND user_id = ?",
        (answer_id, user_id)
    ).fetchone()

    if answer is None:
        conn.close()
        return "Answer not found, or you are not allowed to edit it.", 404

    # Save only if the text changed, and note when it was edited
    if answer_text != answer["answer_text"]:
        execute_query(
            conn,
            """UPDATE Answers
            SET answer_text = ?, edited_at = CURRENT_TIMESTAMP
            WHERE answer_id = ? AND user_id = ?""",
            (answer_text, answer_id, user_id)
        )
        conn.commit()

    conn.close()
    return redirect(url_for("ask_community"))

# Delete your own project
@app.route("/projects/<int:project_id>/delete", methods=["POST"])
def delete_project(project_id):

    user_id = session.get("user_id")

    if not user_id:
        return redirect(url_for("login"))

    conn = get_db_connection()

    execute_query(
        conn,
        "DELETE FROM Projects WHERE project_id = ? AND user_id = ?",
        (project_id, user_id)
    )

    conn.commit()
    conn.close()

    return redirect(url_for("projects"))

# Delete your own question (its answers are deleted with it)
@app.route("/questions/<int:question_id>/delete", methods=["POST"])
def delete_question(question_id):

    user_id = session.get("user_id")

    if not user_id:
        return redirect(url_for("login"))

    conn = get_db_connection()

    execute_query(
        conn,
        "DELETE FROM Questions WHERE question_id = ? AND user_id = ?",
        (question_id, user_id)
    )

    conn.commit()
    conn.close()

    # Go back to the Ask the Community page (the only page allowed)
    next_page = request.form.get("next", "ask_community")
    if next_page not in ("ask_community",):
        next_page = "ask_community"

    return redirect(url_for(next_page))

# Topics allowed when editing a question
QUESTION_CATEGORIES = (
    "Academics", "College life", "Career", "Projects", "General", "Placements"
)
# Text between a question's title and its details
QUESTION_SEPARATOR = "\n\nDetails:\n"

# Edit your own question
@app.route("/questions/<int:question_id>/edit", methods=["GET", "POST"])
def edit_question(question_id):

    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    # Page to go back to afterwards (only Ask the Community is allowed)
    next_page = request.values.get("next", "ask_community")
    if next_page not in ("ask_community",):
        next_page = "ask_community"

    conn = get_db_connection()

    question = execute_query(
        conn,
        "SELECT * FROM Questions WHERE question_id = ? AND user_id = ?",
        (question_id, user_id)
    ).fetchone()

    if question is None:
        conn.close()
        return "Question not found, or you are not allowed to edit it.", 404

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        details = request.form.get("details", "").strip()
        category = request.form.get("category", "").strip()

        if len(title) < 8:
            error = "The question title must be at least 8 characters."
        elif len(details) < 10:
            error = "The details must be at least 10 characters."
        elif category not in QUESTION_CATEGORIES:
            error = "Please choose a valid topic."
        else:
            new_text = title + QUESTION_SEPARATOR + details

            # Save only if something changed
            if new_text != question["question_text"] or category != question["category"]:
                execute_query(
                    conn,
                    """UPDATE Questions
                    SET question_text = ?, category = ?, edited_at = CURRENT_TIMESTAMP
                    WHERE question_id = ? AND user_id = ?""",
                    (new_text, category, question_id, user_id)
                )
                conn.commit()
            conn.close()
            return redirect(url_for(next_page))

        conn.close()
        return render_template(
            "edit_question.html",
            question_id=question_id,
            form_data=request.form,
            categories=QUESTION_CATEGORIES,
            next_page=next_page,
            error=error
        ), 400

    # GET: split the saved text back into title and details
    title, _, details = question["question_text"].partition(QUESTION_SEPARATOR)

    conn.close()
    return render_template(
        "edit_question.html",
        question_id=question_id,
        form_data={"title": title, "details": details, "category": question["category"]},
        categories=QUESTION_CATEGORIES,
        next_page=next_page,
        error=None
    )

# Private chat: longest message, in characters
MESSAGE_MAX_LENGTH = 1000
# Mentors with this availability can't be sent a new chat
PROFILE_CLOSED = "Not taking questions right now"

# Reasons a student can pick when reporting someone in a private chat
REPORT_REASONS = [
    "Rude or bullying messages",
    "Spam or advertising",
    "Inappropriate content",
    "Pretending to be someone else",
    "Something else",
]
# Longest "What happened?" text in a report, in characters
REPORT_DETAILS_MAX = 500

# Largest file that can be sent in a chat
MAX_FILE_MB = 5
# Flask refuses any upload bigger than this (a little extra for the message text)
app.config["MAX_CONTENT_LENGTH"] = (MAX_FILE_MB + 1) * 1024 * 1024

# Images are shown inside the chat
IMAGE_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".gif": "image/gif", ".webp": "image/webp"
}
# Other files are offered as a download
DOCUMENT_TYPES = {
    ".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".csv", ".txt",
    ".zip", ".py", ".ipynb", ".java", ".c", ".cpp"
}
# Every file type that may be sent. Videos and programs are not allowed.
ALLOWED_FILES = sorted(set(IMAGE_TYPES) | DOCUMENT_TYPES)

# True if the file is a picture
def is_image(file_name):
    return Path(file_name).suffix.lower() in IMAGE_TYPES

# Checks a file attached to a chat message.
# Returns (file name, file data, None), or an error message as the third value.
# Returns three Nones when no file was attached.
def read_chat_file(upload):
    if not upload or not upload.filename:
        return None, None, None

    extension = Path(upload.filename).suffix.lower()
    if extension not in ALLOWED_FILES:
        return None, None, "You can send images, documents, code files and ZIPs, but not this type of file."

    data = upload.read()
    if not data:
        return None, None, "This file is empty."
    if len(data) > MAX_FILE_MB * 1024 * 1024:
        return None, None, f"Files can be at most {MAX_FILE_MB} MB."

    # Clean the file name so it can't contain harmful characters
    name = secure_filename(Path(upload.filename).stem)[:80] or "file"
    return name + extension, data, None

# Shown when an upload is bigger than MAX_CONTENT_LENGTH
@app.errorhandler(413)
def file_too_big(error):
    return f"This file is too big. Files can be at most {MAX_FILE_MB} MB. Go back and pick a smaller one.", 413

# Opens a file from a chat. Only the two students in that chat can get it.
@app.route("/messages/file/<int:message_id>")
def chat_file(message_id):
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    conn = get_db_connection()
    file = execute_query(
        conn,
        """SELECT file_name, file_data
        FROM ChatFiles JOIN Messages USING (message_id)
        WHERE message_id = ? AND (sender_id = ? OR recipient_id = ?)""",
        (message_id, user_id, user_id)
    ).fetchone()
    conn.close()

    if file is None:
        return "File not found.", 404

    name = file["file_name"]
    # Images open in the browser, other files are downloaded
    response = send_file(
        BytesIO(file["file_data"]),
        mimetype=IMAGE_TYPES.get(Path(name).suffix, "application/octet-stream"),
        as_attachment=not is_image(name),
        download_name=name,
        max_age=0
    )
    # Private files: never kept by the browser or any cache on the way
    response.headers["Cache-Control"] = "private, no-store"
    # Stop the browser from treating a file as a web page
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response

# Number of unread chat messages for the logged-in student (0 when logged out)
def unread_message_count():
    user_id = session.get("user_id")
    if not user_id:
        return 0
    conn = get_db_connection()
    row = execute_query(
        conn,
        "SELECT COUNT(*) AS n FROM Messages WHERE recipient_id = ? AND read_at IS NULL",
        (user_id,)
    ).fetchone()
    conn.close()
    return row["n"]

# The unread count as JSON. Every page asks for it every 20 seconds (see static/app.js)
# to show it in the browser tab, e.g. "(2) Campus Connect".
@app.route("/messages/unread")
def unread_count():
    if not session.get("user_id"):
        return jsonify(count=0), 401
    return jsonify(count=unread_message_count())

# Values and functions the HTML pages can use, e.g. {{ unread_message_count() }}
@app.context_processor
def chat_helpers():
    return {
        "unread_message_count": unread_message_count,
        "is_image": is_image,
        "ALLOWED_FILES": ALLOWED_FILES,
        "MAX_FILE_MB": MAX_FILE_MB
    }

# True if these two students have already messaged each other
def chat_exists(conn, user_id, other_id):
    return execute_query(
        conn,
        """SELECT 1 FROM Messages
        WHERE (sender_id = ? AND recipient_id = ?)
           OR (sender_id = ? AND recipient_id = ?)
        LIMIT 1""",
        (user_id, other_id, other_id, user_id)
    ).fetchone() is not None

# Who has blocked whom between two students.
# Gives two True/False values: (you blocked them, they blocked you)
def block_status(conn, user_id, other_id):
    rows = execute_query(
        conn,
        """SELECT blocker_id FROM Blocks
        WHERE (blocker_id = ? AND blocked_id = ?)
           OR (blocker_id = ? AND blocked_id = ?)""",
        (user_id, other_id, other_id, user_id)
    ).fetchall()
    blockers = {row["blocker_id"] for row in rows}
    return user_id in blockers, other_id in blockers

# True if this person is a mentor who is open to questions
def is_open_mentor(conn, other_id):
    return execute_query(
        conn,
        "SELECT 1 FROM Seniors WHERE user_id = ? AND availability != ?",
        (other_id, PROFILE_CLOSED)
    ).fetchone() is not None

# The chat list: one entry per person, newest chat first,
# with the last message and the number of unread messages
def get_conversations(conn, user_id):
    rows = execute_query(
        conn,
        """SELECT message_id, sender_id, recipient_id, body, created_at, read_at
        FROM Messages
        WHERE sender_id = ? OR recipient_id = ?
        ORDER BY message_id DESC""",
        (user_id, user_id)
    ).fetchall()

    conversations = {}
    for row in rows:
        # The other person in this message
        other_id = row["recipient_id"] if row["sender_id"] == user_id else row["sender_id"]
        convo = conversations.setdefault(
            other_id, {"other_id": other_id, "last": row, "unread": 0}
        )
        if row["recipient_id"] == user_id and row["read_at"] is None:
            convo["unread"] += 1

    # Add each person's name
    for convo in conversations.values():
        person = execute_query(
            conn, "SELECT full_name FROM Users WHERE user_id = ?", (convo["other_id"],)
        ).fetchone()
        convo["name"] = person["full_name"] if person else "Student"

    return list(conversations.values())

# Messages page with no chat open: your chats, and mentors you can start a chat with
@app.route("/messages")
def messages_inbox():

    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    conn = get_db_connection()
    conversations = get_conversations(conn, user_id)

    open_mentors = execute_query(
        conn,
        """SELECT user_id, full_name, initials, avatar_class, topic, response_time
        FROM Seniors
        WHERE user_id IS NOT NULL AND user_id != ? AND availability != ?
        ORDER BY full_name""",
        (user_id, PROFILE_CLOSED)
    ).fetchall()
    conn.close()

    return render_template(
        "chats.html",
        conversations=conversations,
        open_mentors=open_mentors,
        other=None,
        topics=PROFILE_TOPICS
    )

# One chat with another student. POST sends a message, with or without a file.
@app.route("/messages/<int:other_id>", methods=["GET", "POST"])
def chat(other_id):

    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    if other_id == user_id:
        return redirect(url_for("messages_inbox"))

    conn = get_db_connection()

    other = execute_query(
        conn, "SELECT user_id, full_name FROM Users WHERE user_id = ?", (other_id,)
    ).fetchone()

    # A new chat can only be started with a mentor who is open to questions
    if other is None or not (
        chat_exists(conn, user_id, other_id) or is_open_mentor(conn, other_id)
    ):
        conn.close()
        return "You can't message this person.", 404

    # Has one of you blocked the other?
    i_blocked, they_blocked = block_status(conn, user_id, other_id)

    error = None

    if request.method == "POST":
        body = request.form.get("body", "").strip()
        # Check the message and the attached file
        file_name, file_data, error = read_chat_file(request.files.get("file"))

        if i_blocked or they_blocked:
            # Nobody can send messages while one of you has blocked the other
            error = "You can't send messages in this chat."
        elif error:
            pass
        elif not body and not file_name:
            error = "Type a message or attach a file first."
        elif len(body) > MESSAGE_MAX_LENGTH:
            error = f"Messages can be at most {MESSAGE_MAX_LENGTH} characters."
        else:
            # Save the message, then its file
            message = execute_query(
                conn,
                """INSERT INTO Messages (sender_id, recipient_id, body)
                VALUES (?, ?, ?) RETURNING message_id""",
                (user_id, other_id, body)
            ).fetchone()
            if file_name:
                execute_query(
                    conn,
                    "INSERT INTO ChatFiles (message_id, file_name, file_data) VALUES (?, ?, ?)",
                    (message["message_id"], file_name, file_data)
                )
            conn.commit()
            conn.close()
            return redirect(url_for("chat", other_id=other_id))

    # Mark the other student's messages as read
    execute_query(
        conn,
        """UPDATE Messages SET read_at = CURRENT_TIMESTAMP
        WHERE sender_id = ? AND recipient_id = ? AND read_at IS NULL""",
        (other_id, user_id)
    )
    conn.commit()

    # All messages in this chat, oldest first, with the file name if there is one
    thread = execute_query(
        conn,
        """SELECT message_id, sender_id, body, created_at, edited_at, read_at, file_name
        FROM Messages LEFT JOIN ChatFiles USING (message_id)
        WHERE (sender_id = ? AND recipient_id = ?)
           OR (sender_id = ? AND recipient_id = ?)
        ORDER BY message_id""",
        (user_id, other_id, other_id, user_id)
    ).fetchall()

    # Mentor details shown at the top of the chat
    profile = execute_query(
        conn,
        "SELECT topic, response_time, availability FROM Seniors WHERE user_id = ?",
        (other_id,)
    ).fetchone()

    conversations = get_conversations(conn, user_id)
    conn.close()

    return render_template(
        "chats.html",
        conversations=conversations,
        open_mentors=[],
        other=other,
        profile=profile,
        thread=thread,
        error=error,
        # Keep the typed message when there was an error
        draft=request.form.get("body", "") if error else "",
        topics=PROFILE_TOPICS,
        # Block and report
        i_blocked=i_blocked,
        they_blocked=they_blocked,
        report_reasons=REPORT_REASONS,
        # Shows "Thanks. Your report was sent" after reporting
        reported=request.args.get("reported")
    ), (400 if error else 200)

# Edit a message you sent
@app.route("/messages/message/<int:message_id>/edit", methods=["POST"])
def edit_message(message_id):

    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    body = request.form.get("body", "").strip()

    conn = get_db_connection()

    message = execute_query(
        conn,
        "SELECT recipient_id, body FROM Messages WHERE message_id = ? AND sender_id = ?",
        (message_id, user_id)
    ).fetchone()

    if message is None:
        conn.close()
        return "Message not found, or you are not allowed to edit it.", 404

    # No editing while one of you has blocked the other,
    # so a blocked student can't turn old messages into new ones
    if any(block_status(conn, user_id, message["recipient_id"])):
        conn.close()
        return "You can't edit messages in this chat.", 403

    if not body or len(body) > MESSAGE_MAX_LENGTH:
        conn.close()
        return f"A message must be between 1 and {MESSAGE_MAX_LENGTH} characters.", 400

    # Save only if the text changed
    if body != message["body"]:
        execute_query(
            conn,
            """UPDATE Messages SET body = ?, edited_at = CURRENT_TIMESTAMP
            WHERE message_id = ? AND sender_id = ?""",
            (body, message_id, user_id)
        )
        conn.commit()

    conn.close()
    return redirect(url_for("chat", other_id=message["recipient_id"]))

# Delete a message you sent (its file is deleted with it)
@app.route("/messages/message/<int:message_id>/delete", methods=["POST"])
def delete_message(message_id):

    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    conn = get_db_connection()

    message = execute_query(
        conn,
        "SELECT recipient_id FROM Messages WHERE message_id = ? AND sender_id = ?",
        (message_id, user_id)
    ).fetchone()

    if message is None:
        conn.close()
        return "Message not found, or you are not allowed to delete it.", 404

    execute_query(
        conn,
        "DELETE FROM Messages WHERE message_id = ? AND sender_id = ?",
        (message_id, user_id)
    )
    conn.commit()
    conn.close()

    return redirect(url_for("chat", other_id=message["recipient_id"]))

# Block or unblock the other student in a chat.
# The form sends action=block or action=unblock.
@app.route("/messages/<int:other_id>/block", methods=["POST"])
def block_user(other_id):

    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    if other_id == user_id:
        return redirect(url_for("messages_inbox"))

    conn = get_db_connection()

    other = execute_query(
        conn, "SELECT user_id FROM Users WHERE user_id = ?", (other_id,)
    ).fetchone()
    if other is None:
        conn.close()
        return "Student not found.", 404

    if request.form.get("action") == "unblock":
        execute_query(
            conn,
            "DELETE FROM Blocks WHERE blocker_id = ? AND blocked_id = ?",
            (user_id, other_id)
        )
    else:
        # Save the block (nothing happens if it is already saved)
        execute_query(
            conn,
            "INSERT INTO Blocks (blocker_id, blocked_id) VALUES (?, ?) ON CONFLICT DO NOTHING",
            (user_id, other_id)
        )
    conn.commit()
    conn.close()

    return redirect(url_for("chat", other_id=other_id))

# Report the other student in a chat to the admin.
# The admin sees the reason and details, but can't read the chat.
@app.route("/messages/<int:other_id>/report", methods=["POST"])
def report_user(other_id):

    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    reason = request.form.get("reason", "")
    details = request.form.get("details", "").strip()

    conn = get_db_connection()

    # You can only report someone you have chatted with
    if other_id == user_id or not chat_exists(conn, user_id, other_id):
        conn.close()
        return "You can only report someone you have chatted with.", 404

    if reason not in REPORT_REASONS or len(details) > REPORT_DETAILS_MAX:
        conn.close()
        return f"Please pick a reason. Details can be at most {REPORT_DETAILS_MAX} characters.", 400

    execute_query(
        conn,
        "INSERT INTO Reports (reporter_id, reported_id, reason, details) VALUES (?, ?, ?, ?)",
        (user_id, other_id, reason, details)
    )

    # "Also block them" was ticked
    if request.form.get("also_block"):
        execute_query(
            conn,
            "INSERT INTO Blocks (blocker_id, blocked_id) VALUES (?, ?) ON CONFLICT DO NOTHING",
            (user_id, other_id)
        )

    conn.commit()
    conn.close()

    # ?reported=1 shows a thank-you note on the chat page
    return redirect(url_for("chat", other_id=other_id, reported=1))

# New messages in a chat, as JSON.
# An open chat asks for this every few seconds, with ?after=<last message id>.
@app.route("/messages/<int:other_id>/new")
def chat_new_messages(other_id):

    user_id = session.get("user_id")
    if not user_id:
        return jsonify([]), 401

    after = request.args.get("after", 0, type=int)
    conn = get_db_connection()

    rows = execute_query(
        conn,
        """SELECT message_id, sender_id, body, created_at, file_name
        FROM Messages LEFT JOIN ChatFiles USING (message_id)
        WHERE ((sender_id = ? AND recipient_id = ?)
            OR (sender_id = ? AND recipient_id = ?))
          AND message_id > ?
        ORDER BY message_id""",
        (user_id, other_id, other_id, user_id, after)
    ).fetchall()

    if rows:
        # The chat is open, so mark them as read
        execute_query(
            conn,
            """UPDATE Messages SET read_at = CURRENT_TIMESTAMP
            WHERE sender_id = ? AND recipient_id = ? AND read_at IS NULL""",
            (other_id, user_id)
        )
        conn.commit()

    # Your newest message that the other student has read, for the "Seen" ticks
    seen = execute_query(
        conn,
        """SELECT MAX(message_id) AS last_seen FROM Messages
        WHERE sender_id = ? AND recipient_id = ? AND read_at IS NOT NULL""",
        (user_id, other_id)
    ).fetchone()

    conn.close()

    return jsonify({
        "messages": [
            {
                "id": row["message_id"],
                "mine": row["sender_id"] == user_id,
                "body": row["body"],
                "time": time_ago(row["created_at"]),
                # When it was sent (UTC), used for the date dividers
                "sent_at": iso_utc(row["created_at"]),
                "file_name": row["file_name"],
                "file_url": url_for("chat_file", message_id=row["message_id"]),
                "is_image": bool(row["file_name"]) and is_image(row["file_name"])
            }
            for row in rows
        ],
        "seen_up_to": seen["last_seen"] or 0
    })

# Create the tables when the app starts
create_tables()

# Adds the Notices table (cards on the Information page)
# and an is_admin mark on each account
def create_admin_tables():
    conn = get_db_connection()

    if DATABASE_URL:
        id_type = "BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY"
        conn.execute(
            "ALTER TABLE Users ADD COLUMN IF NOT EXISTS is_admin INTEGER NOT NULL DEFAULT 0"
        )
    else:
        id_type = "INTEGER PRIMARY KEY AUTOINCREMENT"
        columns = [row["name"] for row in conn.execute("PRAGMA table_info(Users)")]
        if "is_admin" not in columns:
            conn.execute("ALTER TABLE Users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0")

    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS Notices (
            notice_id {id_type},
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            link TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    # Columns added later: the card's label, popup text and bullet points
    for column in ("category", "summary", "points"):
        if DATABASE_URL:
            conn.execute(f"ALTER TABLE Notices ADD COLUMN IF NOT EXISTS {column} TEXT")
        else:
            columns = [row["name"] for row in conn.execute("PRAGMA table_info(Notices)")]
            if column not in columns:
                conn.execute(f"ALTER TABLE Notices ADD COLUMN {column} TEXT")

    conn.commit()
    conn.close()

# Run it when the app starts
create_admin_tables()
# The 6 Information page cards added the first time the app runs.
# Each card: (label, title, short text, popup summary, bullet points, link)
STARTER_CARDS = [
    (
        "CIRCULARS & NOTICES",
        "Official Circulars & Notifications",
        "Access the latest academic calendars, examination schedules, VTU notifications, and administrative announcements directly from BMSIT&M.",
        "Never miss an important academic deadline or exam update. All verified notices issued by BMSIT&M administration are archived here.",
        "\n".join([
            "Semester academic calendars, holiday lists, and class commencement dates.",
            "Continuous Internal Evaluation (CIE) & Semester End Exam (SEE) timetables.",
            "Scholarship announcements, fee payment deadlines, and institutional notices.",
        ]),
        "https://bmsit.ac.in/circular.php",
    ),
    (
        "STUDENT PORTAL",
        "Student Webfiles & Academic Portal",
        "Check your daily attendance percentage, CIE internal marks, subject timetables, and personal academic records in one place.",
        "Your personalized student dashboard to track academic progress throughout every semester at BMSIT&M.",
        "\n".join([
            "Real-time subject-wise attendance tracking (keep above 85% requirement).",
            "CIE internal test marks, assignment scores, and mentor details.",
            "Log in anytime using your assigned USN and student credentials.",
        ]),
        "https://student.bmsit.ac.in/webfiles/",
    ),
    (
        "DIGITAL LIBRARY",
        "Digital Library, e-Access & e-Journals",
        "Explore library facilities, IEEE/Springer e-journals, previous year question papers, and digital learning resources for every semester.",
        "Central Library & Digital Hub resources supporting coursework, lab preparation, and research projects.",
        "\n".join([
            "Access IEEE, Springer, and VTU Consortium e-journals and digital textbooks.",
            "Previous year question papers and reference material for exam preparation.",
            "Over 60,000+ print volumes, digital reading room, and book borrowing with ID.",
        ]),
        "https://bmsit.ac.in/library-facilities.php",
    ),
    (
        "CAMPUS EVENTS",
        "Campus Events, Workshops & Fests",
        "Stay updated on upcoming technical symposiums, guest lectures, hackathons, and cultural fests happening across BMSIT&M.",
        "Stay plugged into hands-on learning, technical competitions, and vibrant campus life across departments.",
        "\n".join([
            "Hackathons, coding contests, and hands-on workshops led by industry experts.",
            "Annual techno-cultural fests, project exhibitions, and innovation showcases.",
            "Departmental seminars and guest lectures open to first-year and senior students.",
        ]),
        "https://bmsit.ac.in/events.php",
    ),
    (
        "STUDENT CLUBS",
        "Student Clubs & Technical Chapters",
        "Discover student-led communities including GDG on Campus, IEEE, NSS, coding clubs, and cultural societies to build skills and network.",
        "Join active student communities to build real-world projects, leadership skills, and peer networks beyond classrooms.",
        "\n".join([
            "Technical chapters: GDG on Campus, IEEE Student Branch, Coding & AI clubs.",
            "Social & outreach wings: NSS, Rotaract, Eco Club, and entrepreneurship cells.",
            "Cultural, literary, photography, music, and sports teams for all-round growth.",
        ]),
        "https://bmsit.ac.in/students-club.php",
    ),
    (
        "UNIVERSITY PORTAL",
        "VTU University & Academic Portal",
        "Access Visvesvaraya Technological University circulars, official syllabus schemes, exam notifications, and semester results.",
        "Direct gateway to Visvesvaraya Technological University (Belagavi) academic frameworks and official examination updates.",
        "\n".join([
            "Official B.E. scheme & syllabus PDFs for CSE, ECE, and allied branches.",
            "University-level exam notifications, revaluation circulars, and model papers.",
            "Direct access to VTU semester results and academic regulations.",
        ]),
        "https://vtu.ac.in",
    ),
]

# Adds the starter cards only once, so a card the admin deleted doesn't come back.
# The Settings table remembers that they were added.
def add_starter_cards():
    conn = get_db_connection()
    conn.execute("CREATE TABLE IF NOT EXISTS Settings (name TEXT PRIMARY KEY)")

    first_time = conn.execute(
        "INSERT INTO Settings (name) VALUES ('starter_cards_added') ON CONFLICT DO NOTHING"
    ).rowcount == 1

    if first_time:
        # created_at stays empty, so these cards are listed after the admin's own cards
        for card in reversed(STARTER_CARDS):
            execute_query(
                conn,
                """INSERT INTO Notices
                (category, title, body, summary, points, link, created_at)
                VALUES (?, ?, ?, ?, ?, ?, NULL)""",
                card
            )

    conn.commit()
    conn.close()

# Run it when the app starts
add_starter_cards()
# True only if the logged-in account is marked as admin in the database
def is_admin():
    user_id = session.get("user_id")
    if not user_id:
        return False
    conn = get_db_connection()
    user = execute_query(
        conn, "SELECT is_admin FROM Users WHERE user_id = ?", (user_id,)
    ).fetchone()
    conn.close()
    return bool(user and user["is_admin"])

# All Information page cards: the admin's newest first, then the starter cards
def get_notices():
    conn = get_db_connection()
    notices = conn.execute(
        "SELECT * FROM Notices ORDER BY (created_at IS NULL), notice_id DESC"
    ).fetchall()    
    conn.close()
    return notices

# Lets the HTML pages use is_admin() and get_notices()
@app.context_processor
def admin_helpers():
    return {"is_admin": is_admin, "get_notices": get_notices}

# Admin page: site numbers, the card form, and posts that can be deleted
@app.route("/admin")
def admin():
    if not is_admin():
        return "Only an admin can open this page.", 403

    conn = get_db_connection()

    # Runs a COUNT query and returns the number
    def count(query):
        return conn.execute(query).fetchone()["n"]

    stats = [
        ("Students", count("SELECT COUNT(*) AS n FROM Users")),
        ("Profiles", count("SELECT COUNT(*) AS n FROM Seniors")),
        ("Questions", count("SELECT COUNT(*) AS n FROM Questions")),
        ("Not answered", count(
            """SELECT COUNT(*) AS n FROM Questions
            WHERE question_id NOT IN (SELECT question_id FROM Answers)"""
        )),
        ("Projects", count("SELECT COUNT(*) AS n FROM Projects")),
        ("Reports", count("SELECT COUNT(*) AS n FROM Reports")),
    ]

    # Reports from private chats, newest first, with both students' names
    reports = conn.execute(
        """SELECT r.report_id AS id, r.reason, r.details, r.created_at,
               reporter.full_name AS reporter_name,
               reported.full_name AS reported_name, reported.email AS reported_email
        FROM Reports r
        LEFT JOIN Users reporter ON reporter.user_id = r.reporter_id
        LEFT JOIN Users reported ON reported.user_id = r.reported_id
        ORDER BY r.report_id DESC"""
    ).fetchall()

    questions = conn.execute(
        """SELECT q.question_id AS id, q.question_text AS text, u.full_name AS author
        FROM Questions q LEFT JOIN Users u ON u.user_id = q.user_id
        ORDER BY q.question_id DESC"""
    ).fetchall()
    answers = conn.execute(
        """SELECT a.answer_id AS id, a.answer_text AS text, u.full_name AS author
        FROM Answers a LEFT JOIN Users u ON u.user_id = a.user_id
        ORDER BY a.answer_id DESC"""
    ).fetchall()
    projects = conn.execute(
        """SELECT p.project_id AS id, p.title AS text, u.full_name AS author
        FROM Projects p LEFT JOIN Users u ON u.user_id = p.user_id
        ORDER BY p.project_id DESC"""
    ).fetchall()

    # The card being edited, when the page is opened with ?edit=<card id>
    editing = execute_query(
        conn,
        "SELECT * FROM Notices WHERE notice_id = ?",
        (request.args.get("edit", 0, type=int),)
    ).fetchone()
    conn.close()

    return render_template(
        "admin.html",
        stats=stats,
        posts=[
            ("question", "Questions", questions),
            ("answer", "Answers", answers),
            ("project", "Projects", projects),
        ],
        editing=editing,
        reports=reports,
        error=request.args.get("error")
    )

# Card labels -> the colour style of their badge
NOTICE_TYPES = {
    "CIRCULARS & NOTICES": "badge-circular",
    "STUDENT PORTAL": "badge-portal",
    "DIGITAL LIBRARY": "badge-library",
    "CAMPUS EVENTS": "badge-event",
    "STUDENT CLUBS": "badge-club",
    "UNIVERSITY PORTAL": "badge-vtu",
}
app.jinja_env.globals["NOTICE_TYPES"] = NOTICE_TYPES

# Add a new card, or save changes to an old one (admin only)
@app.route("/admin/notice", methods=["POST"])
def save_notice():
    if not is_admin():
        return "Only an admin can do this.", 403

    notice_id = request.form.get("notice_id", 0, type=int)
    category = request.form.get("category", "")
    title = request.form.get("title", "").strip()
    body = request.form.get("body", "").strip()
    summary = request.form.get("summary", "").strip()
    link = request.form.get("link", "").strip()

    # One bullet point per line; empty lines are dropped
    lines = request.form.get("points", "").splitlines()
    points = "\n".join(line.strip() for line in lines if line.strip())

    # Check the fields. On a problem, go back to the Admin page with an error.
    link_ok = not link or link.lower().startswith(("http://", "https://"))
    too_long = (
        len(title) > 120 or len(body) > 300 or len(summary) > 500 or len(points) > 1000
    )
    if (
        category not in NOTICE_TYPES or not all([title, body, summary, points])
        or too_long or not link_ok
    ):
        return redirect(url_for("admin", error="1", edit=notice_id or None))

    values = (category, title, body, summary, points, link)
    conn = get_db_connection()
    # A card id means an old card is being changed
    if notice_id:
        execute_query(
            conn,
            """UPDATE Notices
            SET category = ?, title = ?, body = ?, summary = ?, points = ?, link = ?
            WHERE notice_id = ?""",
            values + (notice_id,)
        )
    else:
        execute_query(
            conn,
            """INSERT INTO Notices (category, title, body, summary, points, link)
            VALUES (?, ?, ?, ?, ?, ?)""",
            values
        )
    conn.commit()
    conn.close()
    return redirect(url_for("admin"))

# Delete a card, question, answer or project (admin only)
@app.route("/admin/delete/<kind>/<int:item_id>", methods=["POST"])
def admin_delete(kind, item_id):
    if not is_admin():
        return "Only an admin can do this.", 403

    queries = {
        "notice": "DELETE FROM Notices WHERE notice_id = ?",
        "question": "DELETE FROM Questions WHERE question_id = ?",
        "answer": "DELETE FROM Answers WHERE answer_id = ?",
        "project": "DELETE FROM Projects WHERE project_id = ?",
        "report": "DELETE FROM Reports WHERE report_id = ?",
    }
    if kind not in queries:
        return "Not found.", 404

    conn = get_db_connection()
    execute_query(conn, queries[kind], (item_id,))
    conn.commit()
    conn.close()
    return redirect(url_for("admin"))

# Projects saved with old category names get the new names,
# so the category filters on the Projects page find them
def rename_old_project_categories():
    conn = get_db_connection()
    for old_name, new_name in OLD_CATEGORY_NAMES.items():
        execute_query(
            conn,
            "UPDATE Projects SET tag_label = REPLACE(tag_label, ?, ?)",
            (old_name, new_name)
        )
    execute_query(
        conn,
        "UPDATE Projects SET visual_label = REPLACE(visual_label, ?, ?)",
        ("AI / ML", "AI/ML")
    )
    conn.commit()
    conn.close()

# Run it when the app starts
rename_old_project_categories()

# Tiny page for an uptime checker. Visiting it every few minutes keeps the
# free Render server awake, and the database query keeps Supabase active too.
@app.route("/health")
def health():
    conn = get_db_connection()
    conn.execute("SELECT 1")
    conn.close()
    return "ok"

# Start the app on your computer with: python app.py
if __name__ == "__main__":
    app.run(debug=True)
