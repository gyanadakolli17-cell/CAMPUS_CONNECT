
import os
from datetime import timedelta
from flask import Flask, render_template, request, redirect, url_for, session
import sqlite3
from pathlib import Path
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY",
    "local-development-only-change-before-deployment"
)

# Session security settings
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = (
    os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
)

# Session duration
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=2)

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "campus_connect.db"


def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def create_tables():
    conn = get_db_connection()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS Questions (
            question_id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_text TEXT NOT NULL,
            category TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS Answers (
            answer_id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_id INTEGER NOT NULL,
            answer_text TEXT NOT NULL,
            FOREIGN KEY (question_id)
                REFERENCES Questions(question_id)
                ON DELETE CASCADE
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS Users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            department TEXT NOT NULL,
            year TEXT NOT NULL,
            password_hash TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS Projects (
            project_id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL UNIQUE,
            category TEXT NOT NULL,
            visual_class TEXT NOT NULL,
            visual_label TEXT NOT NULL,
            tag_label TEXT NOT NULL,
            availability TEXT NOT NULL,
            description TEXT NOT NULL,
            tech_stack TEXT NOT NULL,
            roles_needed TEXT NOT NULL,
            lead_info TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS ProjectInterests (
            interest_id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            student_name TEXT NOT NULL,
            student_email TEXT NOT NULL,
            contribution TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (project_id)
                REFERENCES Projects(project_id)
                ON DELETE CASCADE
        )
    """)

    # NEW TABLE: Seniors
    conn.execute("""
        CREATE TABLE IF NOT EXISTS Seniors (
            senior_id INTEGER PRIMARY KEY AUTOINCREMENT,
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
    conn.commit()
    conn.close()
def insert_sample_projects():

    conn = get_db_connection()

    projects = [
        (
            "VR Lab Simulator (Team xANDER)",
            "design",
            "visual-purple",
            "AR/VR & AI/ML",
            "AR/VR & AI/ML",
            "Open for 1st/2nd Year",
            "An immersive virtual reality laboratory simulator designed to improve accessibility, safety, and hands-on learning for engineering experiments without physical lab hazards.",
            "Unity, C#, Blender, OpenXR, Python",
            "Looking for 2 helpers in 3D asset modeling and UI/UX testing.",
            "Leads: Mujawar Zaid, Deepthi Buchupalli & Samarth Pasalkar (AIML — 1st Prize, INNOVATEX 4.0)"
        ),
        (
            "Authentix — Smart IoT Security & Verification System",
            "social",
            "visual-green",
            "IOT / HARDWARE",
            "IoT / Hardware & AI/ML",
            "2 Spots Available",
            "A hardware-software integrated authentication solution built to prevent unauthorized access and tampering in connected environments.",
            "Python, Embedded C, Arduino/ESP32, MQTT, Machine Learning",
            "Seeking juniors interested in sensor integration and backend dashboard development.",
            "Leads: Milan, Ashutosh Sharma, Talha & Aryan R (CSE & AIML — IoT Track Winners, NMH Hacks)"
        ),
        (
            "CyberShield — Interactive Phishing Defense Simulator",
            "web",
            "visual-orange",
            "CYBERSECURITY & WEB",
            "Cybersecurity & Web Dev",
            "Open for 2nd Year",
            "An interactive training platform that educates students and users on cyber hygiene through simulated phishing scenarios.",
            "Python, React, Node.js, NLP, HTML/CSS",
            "Looking for 1 Frontend Helper to build interactive scenario cards.",
            "Leads: Richard U, M. Jeethendra Reddy, Shashank G & Y. Uday Kumar (CSE — InCSEption 2.0 Winners)"
        ),
        (
            "CyberGuard-AI — Explainable Threat Detection System",
            "ai",
            "visual-blue",
            "AI/ML & CLOUD",
            "AI/ML & Cloud Security",
            "Open for 2nd/3rd Year",
            "Uses Graph Neural Networks (GNNs) to detect cyberattacks across IoT and cloud networks while providing human-readable explanations.",
            "Python, PyTorch Geometric (GNNs), Docker, Cloud APIs, Explainable AI",
            "Looking for 1 backend or React helper to build a live alert dashboard.",
            "Lead: Sindhu C — CS Postgrad, BMSIT&M"
        ),
        (
            "High-Speed Multilingual SMS & Threat Classifier",
            "ai",
            "visual-purple",
            "AI/ML & NLP",
            "AI/ML & NLP",
            "2 Spots Available",
            "A transformer-based classification pipeline designed to filter multilingual messages.",
            "Python, Hugging Face Transformers, PyTorch, FastAPI, ONNX",
            "Seeking juniors interested in dataset annotation and model optimization.",
            "Lead: Manas Khanna — 4th Year AIML ('27), BMSIT&M"
        )
    ]

    for project in projects:
        conn.execute(
            """INSERT OR IGNORE INTO Projects
            (title, category, visual_class, visual_label,
             tag_label, availability, description, tech_stack,
             roles_needed, lead_info)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            project
        )

    conn.commit()
    conn.close()

def insert_sample_seniors():
    conn = get_db_connection()

    seniors = [
        (
            "Neha Rao", "cse", "Computer Science", "4th Year",
            "NR", "avatar-blue",
            "I enjoy helping juniors with web development, hackathons and building portfolios.",
            "software", "Web development,Hackathons",
            "Open to questions", "Usually replies in a day"
        ),
        (
            "Arjun Mehta", "ise", "Information Science", "4th Year",
            "AM", "avatar-purple",
            "I can help with machine learning, data basics and presenting technical work.",
            "data", "Machine learning,Python",
            "Open to questions", "Usually replies in a day"
        ),
        (
            "Aisha Khan", "ece", "Electronics & Communication", "4th Year",
            "AK", "avatar-teal",
            "I can guide juniors with electronics coursework, internships and career paths.",
            "career", "Internships,Career planning",
            "Open to questions", "Usually replies in 2 days"
        ),
        (
            "Rohan Shetty", "cse", "Computer Science", "3rd Year",
            "RS", "avatar-orange",
            "I enjoy UI design, product thinking and helping students build prototypes.",
            "design", "UI / UX,Product design",
            "Open to questions", "Usually replies in a day"
        ),
        (
            "Kavya Nair", "me", "Mechanical Engineering", "4th Year",
            "KN", "avatar-rose",
            "I can help juniors explore student teams, design competitions and hands-on opportunities.",
            "career", "Design teams,Opportunities",
            "Open to questions", "Usually replies in 2 days"
        ),
        (
            "Dev Patel", "eee", "Electrical & Electronics", "4th Year",
            "DP", "avatar-green",
            "I enjoy explaining embedded systems, beginner coding projects and getting started with your first build.",
            "software", "Embedded systems,C programming",
            "Open to questions", "Usually replies in a day"
        )
    ]

    for senior in seniors:
        conn.execute(
            """INSERT OR IGNORE INTO Seniors
            (full_name, department, department_name, year,
             initials, avatar_class, bio, topic, tags,
             availability, response_time)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            senior
        )

    conn.commit()
    conn.close()

@app.route("/")
def home():
    return render_template("index.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

@app.route("/information")
def information():
    return render_template("information.html")


@app.route("/ask-seniors")
def ask_seniors():

    conn = get_db_connection()

    questions = conn.execute(
        "SELECT * FROM Questions ORDER BY question_id DESC"
    ).fetchall()

    answers_by_question = {}

    for q in questions:
        answers_by_question[q["question_id"]] = conn.execute(
            "SELECT * FROM Answers WHERE question_id = ? ORDER BY answer_id ASC",
            (q["question_id"],)
        ).fetchall()

    conn.close()

    return render_template(
        "ask-seniors.html",
        questions=questions,
        answers_by_question=answers_by_question
    )


@app.route("/projects")
def projects():
    conn = get_db_connection()

    projects = conn.execute(
        "SELECT * FROM Projects ORDER BY project_id"
    ).fetchall()

    conn.close()

    return render_template("projects.html", projects=projects)

@app.route("/add-project", methods=["POST"])
def add_project():

    # Only logged-in students can add projects
    if not session.get("user_id"):
        return redirect(url_for("login"))

    title = request.form.get("title", "").strip()
    domain = request.form.get("domain", "").strip()
    description = request.form.get("description", "").strip()
    tech_stack = request.form.get("tech_stack", "").strip() or "Not specified"
    department = request.form.get("department", "").strip() or "Student"
    year = request.form.get("year", "").strip()
    seeking = request.form.get("seeking", "No").strip()
    roles = request.form.get("roles", "").strip()

    # Validate required fields
    if not title or not domain or not description:
        return "Please fill in all required fields.", 400

    if len(title) > 120 or len(description) > 1500:
        return "Title or description is too long.", 400

    if len(tech_stack) > 300 or len(roles) > 300:
        return "Technology stack or roles information is too long.", 400

    if len(department) > 100 or len(year) > 40:
        return "Department or year information is too long.", 400

    if seeking not in ["Yes", "No"]:
        return "Invalid collaboration option.", 400

    # Match project domains with existing category filters and styles
    domain_map = {
        "Web Development": ("web", "visual-orange", "WEB DEVELOPMENT"),
        "Artificial Intelligence & Machine Learning": ("ai", "visual-blue", "AI / ML"),
        "Data Science": ("ai", "visual-blue", "DATA SCIENCE"),
        "Cybersecurity": ("ai", "visual-purple", "CYBERSECURITY"),
        "IoT & Embedded Systems": ("social", "visual-green", "IOT / HARDWARE"),
        "App Development": ("web", "visual-orange", "APP DEVELOPMENT"),
        "Robotics": ("social", "visual-green", "ROBOTICS"),
        "Electronics & Hardware": ("social", "visual-green", "ELECTRONICS"),
        "Design & UI/UX": ("design", "visual-purple", "DESIGN / UI UX"),
        "Social Impact": ("social", "visual-green", "SOCIAL IMPACT"),
        "Research": ("ai", "visual-blue", "RESEARCH"),
        "Other": ("design", "visual-purple", "OTHER")
    }

    if domain not in domain_map:
        return "Please select a valid project category.", 400

    category, visual_class, visual_label = domain_map[domain]

    availability = (
        "Open to collaborators"
        if seeking == "Yes"
        else "Not recruiting currently"
    )

    roles_needed = (
        roles if seeking == "Yes" and roles
        else "Open to collaborators" if seeking == "Yes"
        else "No roles listed"
    )

    # Use the logged-in user's name. Do not publish their email.
    owner = session.get("user_name", "Student")
    lead_info = f"{owner} | {department}"
    if year:
        lead_info += f" | {year}"

    conn = get_db_connection()

    try:
        conn.execute(
            """INSERT INTO Projects
            (title, category, visual_class, visual_label, tag_label,
             availability, description, tech_stack, roles_needed, lead_info)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                title, category, visual_class, visual_label, domain,
                availability, description, tech_stack, roles_needed, lead_info
            )
        )

        conn.commit()

    except sqlite3.IntegrityError:
        conn.close()
        return "A project with this title already exists. Please choose another title.", 400

    conn.close()

    return redirect(url_for("projects"))

@app.route("/project-interest", methods=["POST"])
def project_interest():

    student_name = request.form.get("name", "").strip()
    student_email = request.form.get("email", "").strip()
    contribution = request.form.get("message", "").strip()
    project_id = request.form.get("project_id", "").strip()

    # Validate the submitted information
    if not student_name or not student_email or len(student_name) > 80:
        return "Please enter a valid name and email.", 400

    if "@" not in student_email or len(student_email) > 254:
        return "Please enter a valid email address.", 400

    if not contribution or len(contribution) < 10 or len(contribution) > 400:
        return "Contribution message must be between 10 and 400 characters.", 400

    if not project_id:
        return "Please select a project.", 400

    try:
        project_id = int(project_id)
    except ValueError:
        return "Invalid project selection.", 400

    conn = get_db_connection()

    project = conn.execute(
        "SELECT project_id FROM Projects WHERE project_id = ?",
        (project_id,)
    ).fetchone()

    if project is None:
        conn.close()
        return "Selected project does not exist.", 404

    conn.execute(
        """INSERT INTO ProjectInterests
        (project_id, student_name, student_email, contribution)
        VALUES (?, ?, ?, ?)""",
        (project_id, student_name, student_email, contribution)
    )

    conn.commit()
    conn.close()

    return redirect(url_for("projects"))

@app.route("/seniors")
def seniors():
    conn = get_db_connection()

    seniors = conn.execute(
        "SELECT * FROM Seniors ORDER BY senior_id"
    ).fetchall()

    conn.close()

    return render_template("seniors.html", seniors=seniors)

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        # 1. Get the submitted email and password
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        # 2. Check whether both fields are filled
        if not email or not password:
            return render_template(
                "login.html",
                error="Please enter your email and password."
            )

        # 3. Find the student using their email
        conn = get_db_connection()

        user = conn.execute(
            "SELECT * FROM Users WHERE email = ?",
            (email,)
        ).fetchone()

        conn.close()

        # 4. Check the password against the stored hash
        if user and check_password_hash(user["password_hash"], password):

            # 5. Remember that the student is logged in
            session["user_id"] = user["user_id"]
            session["user_name"] = user["full_name"]
            session.permanent = True

            return redirect(url_for("home"))

        # 6. Incorrect login details
        return render_template(
            "login.html",
            error="Invalid email or password."
        )

    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        # 1. Collect form data
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        department = request.form.get("department", "").strip()
        year = request.form.get("year", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        # 2. Check that all fields are filled
        if not all([full_name, email, department, year,
                    password, confirm_password]):
            return render_template(
                "register.html",
                error="Please fill in all fields."
            )

        # 3. Check password length
        if len(password) < 8:
            return render_template(
                "register.html",
                error="Password must contain at least 8 characters."
            )

        # 4. Check whether passwords match
        if password != confirm_password:
            return render_template(
                "register.html",
                error="Passwords do not match."
            )

        # 5. Hash the password
        password_hash = generate_password_hash(password)

        # 6. Store the student in the database
        conn = get_db_connection()

        try:
            conn.execute(
                """INSERT INTO Users
                (full_name, email, department, year, password_hash)
                VALUES (?, ?, ?, ?, ?)""",
                (full_name, email, department, year, password_hash)
            )

            conn.commit()

        except sqlite3.IntegrityError:
            conn.close()
            return render_template(
                "register.html",
                error="This email is already registered."
            )

        conn.close()

        # 7. Registration successful
        return redirect(url_for("login"))

    return render_template("register.html")

@app.route("/questions", methods=["GET", "POST"])
def questions():

    if request.method == "POST":

        if not session.get("user_id"):
            return redirect(url_for("login"))

        title = request.form.get("title", "").strip()
        details = request.form.get("details", "").strip()
        category = request.form.get("category", "").strip()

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

            question_text = title + "\n\nDetails:\n" + details

            conn = get_db_connection()

            conn.execute(
                """INSERT INTO Questions
                (question_text, category)
                VALUES (?, ?)""",
                (question_text, category)
            )

            conn.commit()
            conn.close()

        return redirect(url_for("ask_seniors"))

    conn = get_db_connection()

    selected_category = request.args.get("category", "").strip()

    allowed_categories = ["General", "Academics", "Placements"]

    if selected_category in allowed_categories:
        questions = conn.execute(
            "SELECT * FROM Questions WHERE category = ? ORDER BY question_id DESC",
            (selected_category,)
        ).fetchall()
    else:
        selected_category = ""

        questions = conn.execute(
            "SELECT * FROM Questions ORDER BY question_id DESC"
        ).fetchall()

    answers_by_question = {}

    for q in questions:
        answers_by_question[q["question_id"]] = conn.execute(
            "SELECT * FROM Answers WHERE question_id = ? ORDER BY answer_id ASC",
            (q["question_id"],)
        ).fetchall()

    conn.close()

    return render_template(
        "questions.html",
        questions=questions,
        answers_by_question=answers_by_question,
        selected_category=selected_category
    )


@app.route("/answer/<int:question_id>", methods=["POST"])
def submit_answer(question_id):

    if not session.get("user_id"):
        return redirect(url_for("login"))
    
    answer_text = request.form.get("answer_text", "").strip()

    if answer_text:
        conn = get_db_connection()

        # Check whether the question exists
        question = conn.execute(
            "SELECT question_id FROM Questions WHERE question_id = ?",
            (question_id,)
        ).fetchone()

        if question:
            conn.execute(
                """INSERT INTO Answers (question_id, answer_text)
                VALUES (?, ?)""",
                (question_id, answer_text)
            )

            conn.commit()

        conn.close()

    return redirect(url_for("ask_seniors"))


@app.route("/circular/<topic>")
def circular_detail(topic):
    circulars = {
        "exams": {
            "badge": "EXAM CIRCULAR",
            "title": "CIE-2 Examination Schedule & Guidelines",
            "date": "Nov 15, 2026",
            "summary": "Official Continuous Internal Evaluation-2 rules and portal access for 1st-semester B.Tech students at BMSIT&M.",
            "points": [
                "Carry your valid BMSIT&M Student ID card to every examination session.",
                "Verify your USN room allotment on the department notice board 15 minutes before reporting time.",
                "Check official timetable updates and semester circulars directly on the BMSIT&M portal."
            ],
            "official_url": "https://bmsit.ac.in",
            "official_label": "Open Official BMSIT&M Portal"
        },
        "library": {
            "badge": "ACADEMICS",
            "title": "VTU Digital Library & IEEE e-Resources",
            "date": "Nov 13, 2026",
            "summary": "Off-campus access to VTU Consortium e-journals, IEEE papers, and previous year question papers.",
            "points": [
                "Log in using your official institutional BMSIT&M email credentials.",
                "Download VTU previous year question papers and model papers by subject code.",
                "Access IEEE Xplore, Springer, and Elsevier databases through the VTU Consortium portal."
            ],
            "official_url": "https://idp.vtu.ac.in",
            "official_label": "Open VTU Consortium Portal"
        },
        "events": {
            "badge": "CAMPUS EVENT",
            "title": "INNOVATEX & Tech Fest Registrations",
            "date": "Nov 11, 2026",
            "summary": "Hardware and software innovation showcase open to 1st-year and senior student teams.",
            "points": [
                "Form a team of 2 to 4 members across any engineering branch.",
                "Submit your project abstract under AI/ML, Web & Cloud, IoT Hardware, or Open Innovation.",
                "Shortlisted teams present live prototypes to faculty and industry evaluators."
            ],
            "official_url": "https://bmsit.ac.in",
            "official_label": "Visit BMSIT&M Events Portal"
        }
    }
    data = circulars.get(topic)
    if not data:
        return "Circular not found", 404
    return render_template("circular_detail.html", data=data)
    
create_tables()
insert_sample_projects()
insert_sample_seniors()

if __name__ == "__main__":
    app.run(debug=True)
