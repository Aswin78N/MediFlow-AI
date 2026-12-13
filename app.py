
from flask import Flask, render_template, request, redirect, session, flash
import sqlite3
from datetime import date
from werkzeug.security import generate_password_hash, check_password_hash

from modules.priority_system import assess_patient_priority

app = Flask(__name__)
app.secret_key = "mediflow_ai_secret_key_2026"

DATABASE = "mediflow.db"


# DATABASE CONNECTION
def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


# CREATE TABLES AND DATABASE MIGRATION
def create_tables():
    conn = get_db_connection()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER,
            department TEXT,
            doctor TEXT,
            appointment_date TEXT,
            appointment_time TEXT,
            symptoms TEXT,
            status TEXT DEFAULT 'Pending',
            token_number INTEGER,
            priority TEXT DEFAULT 'LOW'
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS medical_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER,
            doctor_name TEXT,
            visit_date TEXT,
            diagnosis TEXT,
            treatment TEXT,
            notes TEXT
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS prescriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            doctor_name TEXT,
            medicine_name TEXT NOT NULL,
            dosage TEXT NOT NULL,
            frequency TEXT NOT NULL,
            duration TEXT NOT NULL,
            instructions TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS beds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bed_number TEXT UNIQUE NOT NULL,
            department TEXT NOT NULL,
            bed_type TEXT NOT NULL,
            status TEXT DEFAULT 'Available',
            patient_id INTEGER,
            admitted_date TEXT
        )
    """)

    existing_beds = conn.execute(
        "SELECT COUNT(*) FROM beds"
    ).fetchone()[0]

    if existing_beds == 0:
        departments = [
            ("General", 10),
            ("ICU", 5),
            ("Emergency", 5)
        ]

        for department, count in departments:
            for number in range(1, count + 1):
                prefix = {
                    "General": "GEN",
                    "ICU": "ICU",
                    "Emergency": "EME"
                }[department]

                bed_number = prefix + str(number).zfill(2)

                bed_type = (
                    "Critical Care"
                    if department == "ICU"
                    else "Standard"
                )

                conn.execute("""
                    INSERT INTO beds (
                        bed_number, department, bed_type, status
                    )
                    VALUES (?, ?, ?, 'Available')
                """, (bed_number, department, bed_type))

    columns = [
        row["name"]
        for row in conn.execute(
            "PRAGMA table_info(appointments)"
        ).fetchall()
    ]

    if "priority" not in columns:
        conn.execute("""
            ALTER TABLE appointments
            ADD COLUMN priority TEXT DEFAULT 'LOW'
        """)

    conn.commit()
    conn.close()


# HOME PAGE
@app.route("/")
def home():
    return render_template("index.html")


# REGISTER
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "Patient")

        if role not in ["Patient", "Doctor", "Receptionist"]:
            flash("Invalid registration role.")
            return redirect("/register")

        if not full_name or not email or not password:
            flash("Please fill all required fields.")
            return redirect("/register")

        hashed_password = generate_password_hash(password)
        conn = get_db_connection()

        try:
            conn.execute("""
                INSERT INTO users
                (full_name, email, phone, password, role)
                VALUES (?, ?, ?, ?, ?)
            """, (full_name, email, phone, hashed_password, role))

            conn.commit()
            flash("Registration successful. Please login.")

        except sqlite3.IntegrityError:
            flash("Email already registered.")

        finally:
            conn.close()

        return redirect("/login")

    return render_template("register.html")


# LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "")

        conn = get_db_connection()
        user = conn.execute("""
            SELECT * FROM users WHERE email = ?
        """, (email,)).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):
            if user["role"] != role:
                flash("Please select the correct account role.")
                return redirect("/login")

            session["user_id"] = user["id"]
            session["user_name"] = user["full_name"]
            session["user_role"] = user["role"]

            return redirect("/dashboard")

        flash("Invalid email or password.")
        return redirect("/login")

    return render_template("login.html")


# DASHBOARD
@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect("/login")

    role = session["user_role"]
    user_id = session["user_id"]
    conn = get_db_connection()

    if role == "Patient":
        appointment_count = conn.execute("""
            SELECT COUNT(*) FROM appointments
            WHERE patient_id = ?
        """, (user_id,)).fetchone()[0]

        latest_appointment = conn.execute("""
            SELECT * FROM appointments
            WHERE patient_id = ?
            ORDER BY id DESC LIMIT 1
        """, (user_id,)).fetchone()

        token_number = "-"
        queue_position = 0
        estimated_wait = 0

        if latest_appointment:
            token_number = latest_appointment["token_number"] or "-"

            if latest_appointment["status"] == "Pending":
                queue_position = conn.execute("""
                    SELECT COUNT(*) FROM appointments
                    WHERE id <= ? AND status = 'Pending'
                """, (latest_appointment["id"],)).fetchone()[0]

                estimated_wait = max(queue_position - 1, 0) * 15

        conn.close()

        return render_template(
            "patient_dashboard.html",
            appointment_count=appointment_count,
            latest_appointment=latest_appointment,
            token_number=token_number,
            queue_position=queue_position,
            estimated_wait=estimated_wait
        )

    elif role == "Doctor":
        total_patients = conn.execute("""
            SELECT COUNT(DISTINCT patient_id)
            FROM appointments
        """).fetchone()[0]

        total_appointments = conn.execute("""
            SELECT COUNT(*) FROM appointments
            WHERE doctor = ?
        """, (session["user_name"],)).fetchone()[0]

        total_records = conn.execute("""
            SELECT COUNT(*) FROM medical_records
            WHERE doctor_name = ?
        """, (session["user_name"],)).fetchone()[0]

        high_count = conn.execute("""
            SELECT COUNT(*) FROM appointments
            WHERE doctor = ? AND priority = 'HIGH'
        """, (session["user_name"],)).fetchone()[0]

        medium_count = conn.execute("""
            SELECT COUNT(*) FROM appointments
            WHERE doctor = ? AND priority = 'MEDIUM'
        """, (session["user_name"],)).fetchone()[0]

        low_count = conn.execute("""
            SELECT COUNT(*) FROM appointments
            WHERE doctor = ? AND priority = 'LOW'
        """, (session["user_name"],)).fetchone()[0]

        conn.close()

        return render_template(
            "doctor_dashboard.html",
            total_patients=total_patients,
            total_appointments=total_appointments,
            total_records=total_records,
            high_count=high_count,
            medium_count=medium_count,
            low_count=low_count
        )

    elif role == "Admin":
        patient_count = conn.execute("""
            SELECT COUNT(*) FROM users WHERE role = 'Patient'
        """).fetchone()[0]

        doctor_count = conn.execute("""
            SELECT COUNT(*) FROM users WHERE role = 'Doctor'
        """).fetchone()[0]

        receptionist_count = conn.execute("""
            SELECT COUNT(*) FROM users WHERE role = 'Receptionist'
        """).fetchone()[0]

        appointment_count = conn.execute("""
            SELECT COUNT(*) FROM appointments
        """).fetchone()[0]

        record_count = conn.execute("""
            SELECT COUNT(*) FROM medical_records
        """).fetchone()[0]

        prescription_count = conn.execute("""
            SELECT COUNT(*) FROM prescriptions
        """).fetchone()[0]

        high_count = conn.execute("""
            SELECT COUNT(*) FROM appointments WHERE priority = 'HIGH'
        """).fetchone()[0]

        medium_count = conn.execute("""
            SELECT COUNT(*) FROM appointments WHERE priority = 'MEDIUM'
        """).fetchone()[0]

        low_count = conn.execute("""
            SELECT COUNT(*) FROM appointments WHERE priority = 'LOW'
        """).fetchone()[0]

        recent_appointments = conn.execute("""
            SELECT appointments.*,
                   users.full_name AS patient_name
            FROM appointments
            LEFT JOIN users
            ON appointments.patient_id = users.id
            ORDER BY appointments.id DESC
            LIMIT 5
        """).fetchall()

        conn.close()

        return render_template(
            "admin_dashboard.html",
            admin_name=session["user_name"],
            patient_count=patient_count,
            doctor_count=doctor_count,
            receptionist_count=receptionist_count,
            appointment_count=appointment_count,
            record_count=record_count,
            prescription_count=prescription_count,
            high_count=high_count,
            medium_count=medium_count,
            low_count=low_count,
            recent_appointments=recent_appointments
        )

    conn.close()
    return redirect("/login")


# PATIENT BOOK APPOINTMENT
@app.route("/appointments", methods=["GET", "POST"])
def appointments():
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Patient":
        return redirect("/dashboard")

    if request.method == "POST":
        department = request.form.get("department", "")
        doctor = request.form.get("doctor", "")
        appointment_date = request.form.get("appointment_date", "")
        appointment_time = request.form.get("appointment_time", "")
        symptoms = request.form.get("symptoms", "")

        assessment = assess_patient_priority(symptoms)
        priority = assessment["priority"]

        conn = get_db_connection()

        token = conn.execute("""
            SELECT COALESCE(MAX(token_number), 0) + 1
            FROM appointments
        """).fetchone()[0]

        conn.execute("""
            INSERT INTO appointments (
                patient_id, department, doctor,
                appointment_date, appointment_time,
                symptoms, status, token_number, priority
            )
            VALUES (?, ?, ?, ?, ?, ?, 'Pending', ?, ?)
        """, (
            session["user_id"], department, doctor,
            appointment_date, appointment_time,
            symptoms, token, priority
        ))

        conn.commit()
        conn.close()

        flash("Appointment booked successfully.")
        return redirect("/appointment-history")

    return render_template("appointments.html")


# PATIENT APPOINTMENT HISTORY
@app.route("/appointment-history")
def appointment_history():
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Patient":
        return redirect("/dashboard")

    conn = get_db_connection()

    appointments = conn.execute("""
        SELECT * FROM appointments
        WHERE patient_id = ?
        ORDER BY id DESC
    """, (session["user_id"],)).fetchall()

    conn.close()

    return render_template(
        "appointment_history.html",
        appointments=appointments
    )


# PATIENT MEDICAL RECORDS
@app.route("/records")
def records():
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Patient":
        return redirect("/dashboard")

    conn = get_db_connection()

    records = conn.execute("""
        SELECT * FROM medical_records
        WHERE patient_id = ?
        ORDER BY id DESC
    """, (session["user_id"],)).fetchall()

    conn.close()

    return render_template(
        "medical_records.html",
        records=records
    )


# DOCTOR VIEW PATIENTS
@app.route("/doctor-patients")
def doctor_patients():
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Doctor":
        return redirect("/dashboard")

    conn = get_db_connection()

    patients = conn.execute("""
        SELECT DISTINCT users.id, users.full_name,
        users.email, users.phone
        FROM users
        JOIN appointments
        ON users.id = appointments.patient_id
        WHERE appointments.doctor = ?
    """, (session["user_name"],)).fetchall()

    conn.close()

    return render_template("doctor_patients.html", patients=patients)


# DOCTOR VIEW APPOINTMENTS
@app.route("/doctor-appointments")
def doctor_appointments():
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Doctor":
        return redirect("/dashboard")

    conn = get_db_connection()

    appointments = conn.execute("""
        SELECT appointments.*,
        users.full_name AS patient_name
        FROM appointments
        LEFT JOIN users
        ON appointments.patient_id = users.id
        WHERE appointments.doctor = ?
        ORDER BY appointments.id DESC
    """, (session["user_name"],)).fetchall()

    conn.close()

    return render_template(
        "doctor_appointments.html",
        appointments=appointments
    )


# DOCTOR ADD MEDICAL RECORD
@app.route("/add-medical-record", methods=["GET", "POST"])
def add_medical_record():
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Doctor":
        return redirect("/dashboard")

    conn = get_db_connection()

    if request.method == "POST":
        patient_id = request.form.get("patient_id")
        diagnosis = request.form.get("diagnosis", "")
        treatment = request.form.get("treatment", "")
        notes = request.form.get("notes", "")

        conn.execute("""
            INSERT INTO medical_records (
                patient_id, doctor_name, visit_date,
                diagnosis, treatment, notes
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            patient_id, session["user_name"],
            date.today().isoformat(),
            diagnosis, treatment, notes
        ))

        conn.commit()
        conn.close()

        flash("Medical record added successfully.")
        return redirect("/doctor-patients")

    patients = conn.execute("""
        SELECT id, full_name FROM users
        WHERE role = 'Patient'
        ORDER BY full_name
    """).fetchall()

    conn.close()

    return render_template("add_medical_record.html", patients=patients)


# DOCTOR ADD PRESCRIPTION
@app.route("/add-prescription", methods=["GET", "POST"])
def add_prescription():
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Doctor":
        return redirect("/dashboard")

    conn = get_db_connection()

    if request.method == "POST":
        patient_id = request.form.get("patient_id")
        medicine_name = request.form.get("medicine_name", "")
        dosage = request.form.get("dosage", "")
        frequency = request.form.get("frequency", "")
        duration = request.form.get("duration", "")
        instructions = request.form.get("instructions", "")

        conn.execute("""
            INSERT INTO prescriptions (
                patient_id, doctor_name, medicine_name,
                dosage, frequency, duration, instructions
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            patient_id, session["user_name"], medicine_name,
            dosage, frequency, duration, instructions
        ))

        conn.commit()
        conn.close()

        flash("Prescription saved successfully.")
        return redirect("/doctor-appointments")

    patients = conn.execute("""
        SELECT id, full_name FROM users
        WHERE role = 'Patient'
        ORDER BY full_name
    """).fetchall()

    conn.close()

    return render_template("add_prescription.html", patients=patients)


# PATIENT VIEW PRESCRIPTIONS
@app.route("/prescriptions")
def prescriptions():
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Patient":
        return redirect("/dashboard")

    conn = get_db_connection()

    prescriptions = conn.execute("""
        SELECT * FROM prescriptions
        WHERE patient_id = ?
        ORDER BY id DESC
    """, (session["user_id"],)).fetchall()

    conn.close()

    return render_template("prescriptions.html", prescriptions=prescriptions)


# ADMIN VIEW ALL PATIENTS
@app.route("/admin-patients")
def admin_patients():
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Admin":
        return redirect("/dashboard")

    conn = get_db_connection()

    patients = conn.execute("""
        SELECT id, full_name, email, phone
        FROM users
        WHERE role = 'Patient'
        ORDER BY id DESC
    """).fetchall()

    patient_count = len(patients)
    conn.close()

    return render_template(
        "admin_patients.html",
        patients=patients,
        patient_count=patient_count
    )


# ADMIN VIEW ALL DOCTORS
@app.route("/admin-doctors")
def admin_doctors():
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Admin":
        return redirect("/dashboard")

    conn = get_db_connection()

    doctors = conn.execute("""
        SELECT id, full_name, email, phone
        FROM users
        WHERE role = 'Doctor'
        ORDER BY id DESC
    """).fetchall()

    doctor_count = len(doctors)
    conn.close()

    return render_template(
        "admin_doctors.html",
        doctors=doctors,
        doctor_count=doctor_count
    )


# ADMIN VIEW ALL APPOINTMENTS
@app.route("/admin-appointments")
def admin_appointments():
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Admin":
        return redirect("/dashboard")

    conn = get_db_connection()

    appointments = conn.execute("""
        SELECT
            appointments.*,
            patients.full_name AS patient_name,
            COALESCE(doctors.full_name, appointments.doctor) AS doctor_name
        FROM appointments
        LEFT JOIN users AS patients
            ON appointments.patient_id = patients.id
        LEFT JOIN users AS doctors
            ON appointments.doctor = doctors.full_name
            AND doctors.role = 'Doctor'
        ORDER BY appointments.id DESC
    """).fetchall()

    appointment_count = len(appointments)
    conn.close()

    return render_template(
        "admin_appointments.html",
        appointments=appointments,
        appointment_count=appointment_count
    )


# ADMIN UPDATE APPOINTMENT STATUS
@app.route("/admin-update-appointment/<int:appointment_id>", methods=["POST"])
def admin_update_appointment(appointment_id):
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Admin":
        return redirect("/dashboard")

    new_status = request.form.get("status", "").strip()

    allowed_statuses = [
        "Pending", "Confirmed", "Completed", "Cancelled"
    ]

    if new_status not in allowed_statuses:
        flash("Invalid appointment status.")
        return redirect("/admin-appointments")

    conn = get_db_connection()

    appointment = conn.execute("""
        SELECT id FROM appointments WHERE id = ?
    """, (appointment_id,)).fetchone()

    if appointment is None:
        conn.close()
        flash("Appointment not found.")
        return redirect("/admin-appointments")

    conn.execute("""
        UPDATE appointments
        SET status = ?
        WHERE id = ?
    """, (new_status, appointment_id))

    conn.commit()
    conn.close()

    flash("Appointment status updated successfully.")
    return redirect("/admin-appointments")


# SMART BED MANAGEMENT - ADMIN VIEW
@app.route("/admin-beds")
def admin_beds():
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Admin":
        return redirect("/dashboard")

    conn = get_db_connection()

    beds = conn.execute("""
        SELECT beds.*, users.full_name AS patient_name
        FROM beds
        LEFT JOIN users ON beds.patient_id = users.id
        ORDER BY
            CASE beds.department
                WHEN 'General' THEN 1
                WHEN 'ICU' THEN 2
                WHEN 'Emergency' THEN 3
                ELSE 4
            END,
            beds.id
    """).fetchall()

    total_beds = conn.execute(
        "SELECT COUNT(*) FROM beds"
    ).fetchone()[0]

    available_beds = conn.execute("""
        SELECT COUNT(*) FROM beds WHERE status = 'Available'
    """).fetchone()[0]

    occupied_beds = conn.execute("""
        SELECT COUNT(*) FROM beds WHERE status = 'Occupied'
    """).fetchone()[0]

    patients = conn.execute("""
        SELECT id, full_name FROM users
        WHERE role = 'Patient'
        ORDER BY full_name
    """).fetchall()

    general_beds = conn.execute("""
        SELECT COUNT(*) FROM beds WHERE department = 'General'
    """).fetchone()[0]

    icu_beds = conn.execute("""
        SELECT COUNT(*) FROM beds WHERE department = 'ICU'
    """).fetchone()[0]

    emergency_beds = conn.execute("""
        SELECT COUNT(*) FROM beds WHERE department = 'Emergency'
    """).fetchone()[0]

    conn.close()

    return render_template(
        "admin_beds.html",
        beds=beds,
        patients=patients,
        total_beds=total_beds,
        available_beds=available_beds,
        occupied_beds=occupied_beds,
        general_beds=general_beds,
        icu_beds=icu_beds,
        emergency_beds=emergency_beds
    )


# ADMIN ALLOCATE BED TO PATIENT
@app.route("/admin-allocate-bed", methods=["POST"])
def admin_allocate_bed():
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Admin":
        return redirect("/dashboard")

    bed_id = request.form.get("bed_id", "").strip()
    patient_id = request.form.get("patient_id", "").strip()

    if not bed_id or not patient_id:
        flash("Please select a bed and patient.")
        return redirect("/admin-beds")

    conn = get_db_connection()

    bed = conn.execute(
        "SELECT * FROM beds WHERE id = ?", (bed_id,)
    ).fetchone()

    patient = conn.execute("""
        SELECT id FROM users
        WHERE id = ? AND role = 'Patient'
    """, (patient_id,)).fetchone()

    if bed is None:
        conn.close()
        flash("Bed not found.")
        return redirect("/admin-beds")

    if patient is None:
        conn.close()
        flash("Please select a valid patient.")
        return redirect("/admin-beds")

    if bed["status"] != "Available":
        conn.close()
        flash("This bed is already occupied.")
        return redirect("/admin-beds")

    existing_admission = conn.execute("""
        SELECT id FROM beds
        WHERE patient_id = ? AND status = 'Occupied'
    """, (patient_id,)).fetchone()

    if existing_admission:
        conn.close()
        flash("This patient already has an allocated bed.")
        return redirect("/admin-beds")

    conn.execute("""
        UPDATE beds
        SET status = 'Occupied',
            patient_id = ?,
            admitted_date = ?
        WHERE id = ? AND status = 'Available'
    """, (patient_id, date.today().isoformat(), bed_id))

    conn.commit()
    conn.close()

    flash("Bed allocated successfully.")
    return redirect("/admin-beds")


# ADMIN RELEASE BED
@app.route("/admin-release-bed/<int:bed_id>", methods=["POST"])
def admin_release_bed(bed_id):
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Admin":
        return redirect("/dashboard")

    conn = get_db_connection()

    bed = conn.execute(
        "SELECT * FROM beds WHERE id = ?", (bed_id,)
    ).fetchone()

    if bed is None:
        conn.close()
        flash("Bed not found.")
        return redirect("/admin-beds")

    if bed["status"] != "Occupied":
        conn.close()
        flash("This bed is already available.")
        return redirect("/admin-beds")

    conn.execute("""
        UPDATE beds
        SET status = 'Available',
            patient_id = NULL,
            admitted_date = NULL
        WHERE id = ?
    """, (bed_id,))

    conn.commit()
    conn.close()

    flash("Bed released successfully.")
    return redirect("/admin-beds")


# EMERGENCY MANAGEMENT - ADMIN VIEW
@app.route("/admin-emergency")
def admin_emergency():
    if "user_id" not in session:
        return redirect("/login")

    if session["user_role"] != "Admin":
        return redirect("/dashboard")

    conn = get_db_connection()

    # Show HIGH and MEDIUM priority active cases
    emergency_patients = conn.execute("""
        SELECT
            appointments.*,
            users.full_name
        FROM appointments
        LEFT JOIN users
            ON appointments.patient_id = users.id
        WHERE appointments.priority IN ('HIGH', 'MEDIUM')
          AND appointments.status != 'Cancelled'
        ORDER BY
            CASE appointments.priority
                WHEN 'HIGH' THEN 1
                WHEN 'MEDIUM' THEN 2
                ELSE 3
            END,
            appointments.id DESC
    """).fetchall()

    total_emergency = conn.execute("""
        SELECT COUNT(*) FROM appointments
        WHERE priority IN ('HIGH', 'MEDIUM')
          AND status != 'Cancelled'
    """).fetchone()[0]

    high_priority = conn.execute("""
        SELECT COUNT(*) FROM appointments
        WHERE priority = 'HIGH'
          AND status != 'Cancelled'
    """).fetchone()[0]

    medium_priority = conn.execute("""
        SELECT COUNT(*) FROM appointments
        WHERE priority = 'MEDIUM'
          AND status != 'Cancelled'
    """).fetchone()[0]

    available_emergency_beds = conn.execute("""
        SELECT COUNT(*) FROM beds
        WHERE department = 'Emergency'
          AND status = 'Available'
    """).fetchone()[0]

    conn.close()

    return render_template(
        "admin_emergency.html",
        emergency_patients=emergency_patients,
        total_emergency=total_emergency,
        high_priority=high_priority,
        medium_priority=medium_priority,
        available_emergency_beds=available_emergency_beds
    )


# LOGOUT
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


# START APPLICATION
if __name__ == "__main__":
    create_tables()
    app.run(debug=True)
