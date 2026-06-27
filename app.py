from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
import mysql.connector
import os
from werkzeug.utils import secure_filename
import requests

app = Flask(__name__)
app.secret_key = 'supersecretkey'
UPLOAD_FOLDER = 'static/uploads'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['ALLOWED_EXTENSIONS'] = {'png', 'jpg', 'jpeg', 'gif'}

# Ensure the upload directory exists
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# MySQL Configuration
db_config = {
    'host': 'localhost',
    'user': 'root',
    'password': '',
    'database': 'hospital'
}

def get_db_connection():
    return mysql.connector.connect(**db_config)

@app.route('/')
def index():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True) # dictionary=True allows query['column'] syntax
    
    # Fetching the required columns
    cursor.execute("SELECT subject, message, created_at FROM patient_queries ORDER BY created_at DESC")
    queries = cursor.fetchall()
    
    cursor.close()
    conn.close()
    
    # Pass 'queries' to the template as 'patient_queries'
    return render_template('index.html', patient_queries=queries)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        role = request.form['role']

        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            query = "INSERT INTO users (username, password, role) VALUES (%s, %s, %s)"
            cursor.execute(query, (username, password, role))
            conn.commit()
            cursor.close()
            conn.close()
            flash("Registration Successful!", "success")
            return redirect(url_for('index'))
        except mysql.connector.Error as err:
            flash(f"Error: {err}", "danger")
            
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM users WHERE username = %s AND password = %s", (username, password))
        user = cursor.fetchone()
        cursor.close()
        conn.close()

        if user:
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            
            # Redirect based on role
            return redirect(url_for(f"{user['role']}_dashboard"))
        else:
            flash("Invalid credentials!", "danger")
            
    return render_template('login.html')

# --- Role Based Dashboards ---

@app.route('/dashboard/patient')
def patient_dashboard():
    if session.get('role') != 'patient': 
        return redirect(url_for('login'))
    
    user_id = session.get('user_id')
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    try:
        # Count Reports
        cursor.execute("SELECT COUNT(*) as total FROM patient_reports WHERE patient_id = %s", (user_id,))
        report_count = cursor.fetchone()['total']
        
        # Count Queries/Complaints
        cursor.execute("SELECT COUNT(*) as total FROM patient_queries WHERE patient_id = %s", (user_id,))
        query_count = cursor.fetchone()['total']
        
        # Count Prescriptions
        cursor.execute("SELECT COUNT(*) as total FROM prescriptions WHERE patient_id = %s", (user_id,))
        presc_count = cursor.fetchone()['total']
        
        # Fetch latest report for the overview section
        cursor.execute("SELECT topic, content, created_at FROM patient_reports WHERE patient_id = %s ORDER BY created_at DESC LIMIT 1", (user_id,))
        latest_report = cursor.fetchone()

    except Exception as e:
        print(f"Error: {e}")
        report_count = query_count = presc_count = 0
        latest_report = None
    finally:
        cursor.close()
        conn.close()

    return render_template('dashboards/patient.html', 
                           name=session['username'],
                           report_count=report_count,
                           query_count=query_count,
                           presc_count=presc_count,
                           report=latest_report)

@app.route('/dashboard/doctor')
def doctor_dashboard():
    # 1. Security Check
    if session.get('role') != 'doctor': 
        return redirect(url_for('login'))
    
    # 2. Database Connection (assuming you have a get_db() function)
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    try:
        # 3. Query counts for each role from your 'users' table
        # We use COALESCE or simple COUNT to ensure we get a number
        cursor.execute("SELECT COUNT(*) as total FROM users WHERE role='patient'")
        p_count = cursor.fetchone()['total']
        
        cursor.execute("SELECT COUNT(*) as total FROM users WHERE role='lab_assistant'")
        l_count = cursor.fetchone()['total']
        
        cursor.execute("SELECT COUNT(*) as total FROM users WHERE role='doctor'")
        d_count = cursor.fetchone()['total']
        
    except Exception as e:
        print(f"Error fetching dashboard stats: {e}")
        p_count, l_count, d_count = 0, 0, 0
    finally:
        cursor.close()
        conn.close()

    # 4. Pass the data to the template
    # Using :02d helps keep the '01', '02' aesthetic we designed earlier
    return render_template('dashboards/doctor.html', 
                           name=session['username'],
                           patient_count=f"{p_count:02d}",
                           lab_count=f"{l_count:02d}",
                           doctor_count=f"{d_count:02d}")

@app.route('/dashboard/lab')
def lab_assistant_dashboard():
    if session.get('role') != 'lab_assistant': return redirect(url_for('login'))
    return render_template('dashboards/lab_home.html', name=session['username'])

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

@app.route('/patient/add-details', methods=['GET', 'POST'])
def add_details():
    if session.get('role') != 'patient':
        return redirect(url_for('login'))

    if request.method == 'POST':
        topic = request.form['topic']
        content = request.form['content']
        file = request.files['report_image']

        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            
            # Save to Database
            conn = get_db_connection()
            cursor = conn.cursor()
            query = "INSERT INTO patient_reports (patient_id, topic, content, image_path) VALUES (%s, %s, %s, %s)"
            cursor.execute(query, (session['user_id'], topic, content, filename))
            conn.commit()
            cursor.close()
            conn.close()
            flash("Report added successfully!", "success")
            return redirect(url_for('patient_dashboard'))

    return render_template('dashboards/add_details.html')

# --- View Reports ---
@app.route('/patient/view-details')
def view_details():
    if session.get('role') != 'patient': return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    query = "SELECT * FROM patient_reports WHERE patient_id = %s ORDER BY created_at DESC"
    cursor.execute(query, (session['user_id'],))
    reports = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('dashboards/view_details.html', reports=reports)

# --- Delete Report ---
@app.route('/patient/delete-report/<int:report_id>')
def delete_report(report_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    # Security: Ensure the report belongs to the logged-in user
    cursor.execute("DELETE FROM patient_reports WHERE report_id = %s AND patient_id = %s", 
                   (report_id, session['user_id']))
    conn.commit()
    cursor.close()
    conn.close()
    flash("Report deleted successfully", "success")
    return redirect(url_for('view_details'))

# --- Edit Report ---
@app.route('/patient/edit-report/<int:report_id>', methods=['GET', 'POST'])
def edit_report(report_id):
    if session.get('role') != 'patient': return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if request.method == 'POST':
        topic = request.form['topic']
        content = request.form['content']
        file = request.files.get('report_image') # Get optional file

        # Check if a new image was actually uploaded
        if file and file.filename != '' and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            
            # Update including new image
            query = """UPDATE patient_reports 
                       SET topic=%s, content=%s, image_path=%s 
                       WHERE report_id=%s AND patient_id=%s"""
            cursor.execute(query, (topic, content, filename, report_id, session['user_id']))
        else:
            # Update text only, keep existing image
            query = """UPDATE patient_reports 
                       SET topic=%s, content=%s 
                       WHERE report_id=%s AND patient_id=%s"""
            cursor.execute(query, (topic, content, report_id, session['user_id']))
        
        conn.commit()
        cursor.close()
        conn.close()
        flash("Report updated successfully!", "success")
        return redirect(url_for('view_details'))

    # GET request: Load existing data
    cursor.execute("SELECT * FROM patient_reports WHERE report_id = %s AND patient_id = %s", 
                   (report_id, session['user_id']))
    report = cursor.fetchone()
    cursor.close()
    conn.close()
    
    if not report: return redirect(url_for('view_details'))
    return render_template('dashboards/edit_details.html', report=report)

# --- View Requests on Patient Side ---
@app.route('/patient/requests')
def patient_requests():
    if session.get('role') != 'patient': 
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Fetch requests and join with users table to get the Doctor's name
    query = """
        SELECT ar.request_id, u.username as doctor_name, ar.status 
        FROM access_requests ar
        JOIN users u ON ar.doctor_id = u.id
        WHERE ar.patient_id = %s AND ar.status = 'pending'
    """
    cursor.execute(query, (session['user_id'],))
    requests_list = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('dashboards/patient_requests.html', requests=requests_list)

# --- Update Request Status (Accept/Reject) ---
@app.route('/patient/update-request/<int:request_id>/<string:action>')
def update_request(request_id, action):
    if action not in ['accepted', 'rejected']:
        return redirect(url_for('patient_requests'))

    conn = get_db_connection()
    cursor = conn.cursor()
    # Security: Ensure this request actually belongs to the logged-in patient
    query = "UPDATE access_requests SET status = %s WHERE request_id = %s AND patient_id = %s"
    cursor.execute(query, (action, request_id, session['user_id']))
    conn.commit()
    cursor.close()
    conn.close()
    
    flash(f"Request {action} successfully!", "success")
    return redirect(url_for('patient_requests'))

# --- View Prescriptions on Patient Side ---
@app.route('/patient/prescriptions')
def view_prescriptions():
    if session.get('role') != 'patient': 
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Fetch prescriptions and the name of the doctor who wrote them
    query = """
        SELECT p.presc_id, u.username as doctor_name, p.medicine_details, p.notes, p.created_at 
        FROM prescriptions p
        JOIN users u ON p.doctor_id = u.id
        WHERE p.patient_id = %s
        ORDER BY p.created_at DESC
    """
    cursor.execute(query, (session['user_id'],))
    prescriptions = cursor.fetchall()
    cursor.close()
    conn.close()
    
    return render_template('dashboards/patient_prescriptions.html', prescriptions=prescriptions)


@app.route('/doctor/patients')
def doctor_patients():
    if session.get('role') != 'doctor': return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Get all patients and check if a request already exists from THIS doctor
    query = """
        SELECT u.id, u.username, 
        (SELECT status FROM access_requests WHERE doctor_id = %s AND patient_id = u.id) as request_status
        FROM users u WHERE u.role = 'patient'
    """
    cursor.execute(query, (session['user_id'],))
    patients = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('dashboards/doctor_patients.html', patients=patients)

# --- Send Request to Patient ---
@app.route('/doctor/request-access/<int:patient_id>')
def request_access(patient_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("INSERT INTO access_requests (doctor_id, patient_id) VALUES (%s, %s)", 
                   (session['user_id'], patient_id))
    conn.commit()
    cursor.close()
    conn.close()
    flash("Access request sent!", "success")
    return redirect(url_for('doctor_patients'))

# --- View Patient Details (Only if Accepted) ---
@app.route('/doctor/view-patient/<int:patient_id>', methods=['GET', 'POST'])
def view_patient_details(patient_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Check if access is accepted
    cursor.execute("SELECT status FROM access_requests WHERE doctor_id=%s AND patient_id=%s", 
                   (session['user_id'], patient_id))
    req = cursor.fetchone()
    
    if not req or req['status'] != 'accepted':
        flash("Access Denied. Request must be accepted first.", "danger")
        return redirect(url_for('doctor_patients'))

    if request.method == 'POST':
        meds = request.form['medicine']
        notes = request.form['notes']
        cursor.execute("INSERT INTO prescriptions (doctor_id, patient_id, medicine_details, notes) VALUES (%s, %s, %s, %s)",
                       (session['user_id'], patient_id, meds, notes))
        conn.commit()
        flash("Prescription added!", "success")

    # Fetch patient reports
    cursor.execute("SELECT * FROM patient_reports WHERE patient_id = %s", (patient_id,))
    reports = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('dashboards/doctor_view_patient.html', reports=reports, p_id=patient_id)

@app.route('/patient/queries', methods=['GET', 'POST'])
def patient_queries():
    if session.get('role') != 'patient':
        return redirect(url_for('login'))

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if request.method == 'POST':
        subject = request.form['subject']
        message = request.form['message']
        
        # Simple insertion without response fields
        cursor.execute("INSERT INTO patient_queries (patient_id, subject, message) VALUES (%s, %s, %s)", 
                       (session['user_id'], subject, message))
        conn.commit()
        flash("Your query has been recorded.", "success")
        return redirect(url_for('patient_queries'))

    # Fetch existing queries for the history list
    cursor.execute("SELECT subject, message, created_at FROM patient_queries WHERE patient_id = %s ORDER BY created_at DESC", (session['user_id'],))
    queries = cursor.fetchall()
    
    cursor.close()
    conn.close()
    return render_template('dashboards/patient_queries.html', queries=queries)


# --- Patient: Book Appointment ---
@app.route('/patient/book-appointment', methods=['GET', 'POST'])
def book_appointment():
    if session.get('role') != 'patient': return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if request.method == 'POST':
        doc_id = request.form['doctor_id']
        date = request.form['date']
        time = request.form['time']
        reason = request.form['reason']
        
        cursor.execute("INSERT INTO appointments (patient_id, doctor_id, app_date, app_time, reason) VALUES (%s, %s, %s, %s, %s)",
                       (session['user_id'], doc_id, date, time, reason))
        conn.commit()
        flash("Appointment request sent to the doctor!", "success")
        return redirect(url_for('patient_dashboard'))

    # Fetch all doctors for the dropdown
    cursor.execute("SELECT id, username FROM users WHERE role = 'doctor'")
    doctors = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('dashboards/book_appointment.html', doctors=doctors)

# --- Doctor: Manage Appointments ---
@app.route('/doctor/appointments')
def manage_appointments():
    if session.get('role') != 'doctor': return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    query = """
        SELECT a.*, u.username as patient_name 
        FROM appointments a 
        JOIN users u ON a.patient_id = u.id 
        WHERE a.doctor_id = %s ORDER BY a.app_date ASC
    """
    cursor.execute(query, (session['user_id'],))
    apps = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('dashboards/doctor_appointments.html', appointments=apps)

@app.route('/doctor/update-appointment/<int:app_id>/<string:status>')
def update_appointment(app_id, status):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE appointments SET status = %s WHERE app_id = %s AND doctor_id = %s",
                   (status, app_id, session['user_id']))
    conn.commit()
    cursor.close()
    conn.close()
    return redirect(url_for('manage_appointments'))

@app.route('/patient/appointments', methods=['GET', 'POST'])
def patient_appointments():
    if session.get('role') != 'patient': 
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if request.method == 'POST':
        doc_id = request.form['doctor_id']
        date = request.form['date']
        time = request.form['time']
        reason = request.form['reason']
        
        cursor.execute("""INSERT INTO appointments (patient_id, doctor_id, app_date, app_time, reason) 
                          VALUES (%s, %s, %s, %s, %s)""",
                       (session['user_id'], doc_id, date, time, reason))
        conn.commit()
        flash("Appointment request submitted!", "success")
        return redirect(url_for('patient_appointments'))

    # Fetch Doctors for the dropdown
    cursor.execute("SELECT id, username FROM users WHERE role = 'doctor'")
    doctors = cursor.fetchall()

    # Fetch Appointment History for this patient
    query = """
        SELECT a.*, u.username as doctor_name 
        FROM appointments a 
        JOIN users u ON a.doctor_id = u.id 
        WHERE a.patient_id = %s 
        ORDER BY a.app_date DESC, a.app_time DESC
    """
    cursor.execute(query, (session['user_id'],))
    history = cursor.fetchall()

    cursor.close()
    conn.close()
    return render_template('dashboards/patient_appointments.html', doctors=doctors, history=history)

# --- Doctor: View Lab Assistants ---
@app.route('/doctor/lab-assistants')
def doctor_lab_assistants():
    if session.get('role') != 'doctor': 
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Fetch all users registered as lab assistants
    cursor.execute("SELECT id, username FROM users WHERE role = 'lab_assistant'")
    assistants = cursor.fetchall()
    
    cursor.close()
    conn.close()
    return render_template('dashboards/doctor_lab_list.html', assistants=assistants)


# --- Lab Dashboard ---
@app.route('/dashboard/lab')
def lab_dashboard():
    if session.get('role') != 'lab_assistant': return redirect(url_for('login'))
    return render_template('dashboards/lab_home.html')

# --- Lab: Patients List & Request Logic ---
@app.route('/lab/patients')
def lab_patients():
    if session.get('role') != 'lab_assistant': 
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Use session['user_id'] to see if THIS specific lab assistant has access
    query = """
        SELECT u.id, u.username, 
        (SELECT status FROM access_requests WHERE doctor_id = %s AND patient_id = u.id LIMIT 1) as request_status
        FROM users u WHERE u.role = 'patient'
    """
    cursor.execute(query, (session['user_id'],))
    patients = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('dashboards/lab_patients.html', patients=patients)

@app.route('/lab/request-access/<int:patient_id>')
def lab_request_access(patient_id):
    if session.get('role') != 'lab_assistant':
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # We use the Lab Assistant's ID in the doctor_id column 
    # (Or you can rename the column to requester_id in your DB)
    query = "INSERT INTO access_requests (doctor_id, patient_id, status) VALUES (%s, %s, 'pending')"
    cursor.execute(query, (session['user_id'], patient_id))
    
    conn.commit()
    cursor.close()
    conn.close()
    
    flash("Access request sent to patient!", "success")
    return redirect(url_for('lab_patients'))

# --- Lab: Upload Result (Only if Approved) ---
@app.route('/lab/upload-result/<int:patient_id>', methods=['GET', 'POST'])
def lab_upload_result(patient_id):
    if request.method == 'POST':
        topic = request.form['topic']
        content = "Lab Report: " + request.form['content']
        file = request.files['report_image']

        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            
            conn = get_db_connection()
            cursor = conn.cursor()
            # Lab uploads go into the same report table for the patient to see
            query = "INSERT INTO patient_reports (patient_id, topic, content, image_path) VALUES (%s, %s, %s, %s)"
            cursor.execute(query, (patient_id, topic, content, filename))
            conn.commit()
            cursor.close()
            conn.close()
            flash("Lab result uploaded successfully!", "success")
            return redirect(url_for('lab_patients'))

    return render_template('dashboards/lab_upload.html', p_id=patient_id)

# --- Lab: View Doctors ---
@app.route('/lab/doctors')
def lab_doctors():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT username FROM users WHERE role = 'doctor'")
    docs = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('dashboards/lab_doctors.html', doctors=docs)
    

@app.route('/patient/lab-results')
def patient_lab_results():
    if session.get('role') != 'patient': 
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Fetch only reports that start with the "Lab Report:" prefix
    query = """
        SELECT * FROM patient_reports 
        WHERE patient_id = %s AND content LIKE 'Lab Report:%%'
        ORDER BY created_at DESC
    """
    cursor.execute(query, (session['user_id'],))
    lab_reports = cursor.fetchall()
    
    cursor.close()
    conn.close()
    return render_template('dashboards/patient_lab_results.html', reports=lab_reports)


@app.route('/chat', methods=['POST'])
def chat_with_ollama():
    user_message = request.json.get('message')
    ollama_url = "http://localhost:11434/api/generate"
    
    payload = {
        "model": "llama3.2:3b",
        "prompt": f"You are a medical assistant. User says: {user_message}",
        "stream": False
    }

    try:
        # Increased timeout to 60 seconds to give the model time to load
        response = requests.post(ollama_url, json=payload, timeout=180) 
        
        # Check if the request was successful
        response.raise_for_status() 
        
        response_json = response.json()
        return jsonify({"reply": response_json.get('response', 'No response.')})

    except requests.exceptions.ReadTimeout:
        return jsonify({"reply": "The AI is taking too long to think. Please try again in a moment."}), 504
    except Exception as e:
        print(f"Error: {e}") # This helps you see the real error in your terminal
        return jsonify({"reply": "Ollama is not responding. Check if 'ollama serve' is running."}), 500

if __name__ == '__main__':
    app.run(debug=True)