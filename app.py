from flask import Flask, render_template, request, url_for, redirect, session, flash,jsonify
from flask_mysqldb import MySQL

import MySQLdb.cursors 
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime,timedelta
import math
import os

app = Flask(__name__)
app.secret_key = 'many random bytes'

# ---------- Database Configuration ----------
app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = ''
app.config['MYSQL_DB'] = 'library'

mysql = MySQL(app)
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler


@app.context_processor
def inject_now():
    return {'now': datetime.now()}

# ---------- HOME ----------
@app.route('/')
def header():
    return render_template('header.html')


# ---------- BOOKS PAGE ----------
@app.route('/books')
def books():
    cursor = mysql.connection.cursor()
    
    # ---- Search and Pagination for All Books ----
    search_all = request.args.get('search_all', '').strip()
    page = int(request.args.get('page', 1))
    per_page = 5
    offset = (page - 1) * per_page

    if search_all:
        cursor.execute("""
            SELECT COUNT(*) FROM books
            WHERE accno LIKE %s OR title LIKE %s OR author LIKE %s
        """, (f"%{search_all}%", f"%{search_all}%", f"%{search_all}%"))
    else:
        cursor.execute("SELECT COUNT(*) FROM books")
    total_books = cursor.fetchone()[0]
    total_pages = math.ceil(total_books / per_page)

    if search_all:
        cursor.execute("""
            SELECT b.accno, b.title, b.author, b.edition, b.remarks,
                   CASE 
                       WHEN i.status = 'Issued' THEN 'Issued'
                       ELSE 'Available'
                   END AS status
            FROM books b
            LEFT JOIN issued_books i ON b.accno = i.book_id
            WHERE b.accno LIKE %s OR b.title LIKE %s OR b.author LIKE %s
            LIMIT %s OFFSET %s
        """, (f"%{search_all}%", f"%{search_all}%", f"%{search_all}%", per_page, offset))
    else:
        cursor.execute("""
            SELECT b.accno, b.title, b.author, b.edition, b.remarks,
                   CASE 
                       WHEN i.status = 'Issued' THEN 'Issued'
                       ELSE 'Available'
                   END AS status
            FROM books b
            LEFT JOIN issued_books i ON b.accno = i.book_id
            LIMIT %s OFFSET %s
        """, (per_page, offset))
    books = cursor.fetchall()

    cursor.close()

    return render_template(
        'books.html',
        books=books,
        total_pages=total_pages,
        current_page=page,
        search_all=search_all,
    )


# =====================================================
# ================== STUDENT SECTION ==================
# =====================================================

def tuple_to_dict(cursor, row):
    if not row:
        return {}
    columns = [col[0] for col in cursor.description]
    return dict(zip(columns, row))


# ---------- STUDENT SIGNUP ----------
@app.route('/studentsignup', methods=['GET', 'POST'])
def studentsignup():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        rollno = request.form['rollno']
        password = request.form['password']
        profile_pic = request.form.get('profile_pic', 'default.png')

        hashed_pw = generate_password_hash(password)
        cursor = mysql.connection.cursor()
        cursor.execute("SELECT * FROM students WHERE email=%s OR rollno=%s", (email, rollno))

        if cursor.fetchone():
            flash("Email or Roll Number already registered!", "warning")
            return redirect(url_for('studentsignup'))

        cursor.execute("""
            INSERT INTO students (name, email, rollno, password, display_password, profile_pic)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (name, email, rollno, hashed_pw, password, profile_pic))
        mysql.connection.commit()
        cursor.close()

        flash("Signup successful! Please login.", "success")
        return redirect(url_for('studentlogin'))
    return render_template('studentsignup.html')


# ---------- STUDENT LOGIN ----------
@app.route('/studentlogin', methods=['GET', 'POST'])
def studentlogin():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']

        cursor = mysql.connection.cursor()
        cursor.execute("SELECT * FROM students WHERE email=%s", (email,))
        row = cursor.fetchone()

        if row:
            student = tuple_to_dict(cursor, row)
            if check_password_hash(student['password'], password) or student['display_password'] == password:
                session['student_id'] = student['student_id']
                session['student_name'] = student['name']
                flash("Login successful!", "success")
                return redirect(url_for('student_dashboard'))
            else:
                flash("Incorrect password!", "danger")
        else:
            flash("Email not found!", "danger")

        cursor.close()

    return render_template('studentlogin.html')


# ---------- STUDENT DASHBOARD ----------
@app.route('/student_dashboard')
def student_dashboard():
    if 'student_id' not in session:
        flash("Please login first.", "warning")
        return redirect(url_for('studentlogin'))

    student_id = session['student_id']
    search_query = request.args.get('search', '')

    cursor = mysql.connection.cursor()

    # --- Student Info ---
    cursor.execute("SELECT * FROM students WHERE student_id=%s", (student_id,))
    student = tuple_to_dict(cursor, cursor.fetchone())

    # --- Issued Books ---
  
    
    cursor.execute("""
    SELECT b.accno, b.title, b.author, i.issue_date, i.return_date, i.status
    FROM issued_books i
    JOIN students s ON i.student_id = s.student_id
    JOIN books b ON i.book_id = b.id
    WHERE s.student_id=%s AND i.status='Issued'
    """, (session['student_id'],))

    books = cursor.fetchall()

    issued_books = []
    today = datetime.today().date()
    issued_count = 0
    overdue_books = []

    for r in books:
        accno, title, author, issue_date, return_date, status = r

        if issue_date and hasattr(issue_date, "date"):
            issue_date = issue_date.date()
            due_date = issue_date + timedelta(days=14)
        else:
            due_date = None

        if status == "Issued":
            issued_count += 1
            if due_date and today > due_date:
                overdue_books.append((title, due_date))

        issued_books.append({
            "accno": accno,
            "title": title,
            "author": author,
            "issue_date": issue_date,
            "return_date": return_date,
            "status": status,
            "due_date": due_date
        })

    # Alerts
    if overdue_books:
        titles = ", ".join(f"{b[0]} (Due: {b[1]})" for b in overdue_books)
        alert_message = f"⚠️ You have {len(overdue_books)} overdue book(s): {titles}."
        alert_type = "danger"
    elif issued_count > 0:
        alert_message = f"📚 You have {issued_count} book(s) currently issued. Return them within 14 days."
        alert_type = "warning"
    else:
        alert_message = "✔ You have no issued books currently."
        alert_type = "info"
    

    # --- Available Books ---
    if search_query:
        cursor.execute("""
            SELECT b.accno, b.title, b.author,
                   COUNT(b.accno) AS total_copies,
                   SUM(CASE WHEN ib.status='issued' THEN 1 ELSE 0 END) AS issued_copies
            FROM books b
            LEFT JOIN issued_books ib 
                ON b.accno = ib.book_id AND ib.status='issued'
            WHERE b.title LIKE %s
            GROUP BY b.accno, b.title, b.author
        """, ('%' + search_query + '%',))
    else:
        cursor.execute("""
            SELECT b.accno, b.title, b.author,
                   COUNT(b.accno) AS total_copies,
                   SUM(CASE WHEN ib.status='issued' THEN 1 ELSE 0 END) AS issued_copies
            FROM books b
            LEFT JOIN issued_books ib 
                ON b.accno = ib.book_id AND ib.status='issued'
            GROUP BY b.accno, b.title, b.author
        """)
    available_books = [tuple_to_dict(cursor, r) for r in cursor.fetchall()]

    # --- Pending Requests ---
    cursor.execute("""
        SELECT rb.request_id, rb.accno, rb.request_date, rb.status, rb.message,
               b.title, b.author
        FROM request_books rb
        LEFT JOIN books b ON rb.accno = b.accno
        WHERE rb.student_id=%s
        ORDER BY rb.request_date DESC
    """, (student_id,))
    requested_books = [tuple_to_dict(cursor, r) for r in cursor.fetchall()]

    # --- Auto-delete rejected requests older than 1 day ---
    cursor.execute("""
        DELETE FROM request_books
        WHERE student_id=%s AND status='Rejected' AND request_date < %s
    """, (student_id, datetime.today() - timedelta(days=1)))
    mysql.connection.commit()

    # --- Mark available books if can be requested ---
    pending_titles = {r['title'] for r in requested_books if r['status'] == 'Pending'}
    for book in available_books:
        book['available_copies'] = (book['total_copies'] - (book['issued_copies'] or 0))
        book['can_request'] = (book['available_copies'] > 0) and (book['title'] not in pending_titles)

    cursor.close()

    return render_template(
        'student_dashboard.html',
        student=student,
        books=books,
        issued_books=issued_books,
        available_books=available_books,
        alert_message=alert_message,
        alert_type=alert_type,
        today=today,
        requested_books=requested_books
    )
@app.route('/request_book', methods=['POST'])
def request_book():
    if 'student_id' not in session:
        flash("Please login first.", "warning")
        return redirect(url_for('studentlogin'))

    student_id = session['student_id']
    accno = request.form.get('accno')
    if not accno:
        flash("No book selected.", "danger")
        return redirect(url_for('student_dashboard'))

    cursor = mysql.connection.cursor()

    # --- Validate Student ---
    cursor.execute("SELECT student_id FROM students WHERE student_id=%s", (student_id,))
    if not cursor.fetchone():
        session.pop('student_id', None)
        cursor.close()
        flash("Invalid student. Please login again.", "warning")
        return redirect(url_for('studentlogin'))

    # --- Validate Book ---
    cursor.execute("SELECT title, status FROM books WHERE accno=%s", (accno,))
    book_row = cursor.fetchone()
    if not book_row:
        cursor.close()
        flash("Selected book does not exist.", "danger")
        return redirect(url_for('student_dashboard'))

    book_title, book_status = book_row
    if book_status == 'Issued':
        cursor.close()
        flash("Sorry — that book is already issued.", "warning")
        return redirect(url_for('student_dashboard'))

    # --- Prevent duplicate request ---
    cursor.execute("""
        SELECT rb.request_id
        FROM request_books rb
        JOIN books b ON rb.accno = b.accno
        WHERE rb.student_id=%s AND rb.status='Pending' AND b.title=%s
    """, (student_id, book_title))
    if cursor.fetchone():
        cursor.close()
        flash("You already have a pending request for this book.", "info")
        return redirect(url_for('student_dashboard'))

    # --- Insert Request ---
    cursor.execute("INSERT INTO request_books (student_id, accno) VALUES (%s, %s)", (student_id, accno))
    mysql.connection.commit()
    cursor.close()

    flash(f"Request for '{book_title}' submitted successfully!", "success")
    return redirect(url_for('student_dashboard'))
@app.route('/change_password', methods=['POST'])
def change_password():
    if 'student_id' not in session:
        return redirect(url_for('studentlogin'))

    old_pass = request.form['old_password']
    new_pass = request.form['new_password']

    cursor = mysql.connection.cursor()
    cursor.execute("SELECT password FROM students WHERE student_id=%s", (session['student_id'],))
    row = cursor.fetchone()

    if row and check_password_hash(row[0], old_pass):
        cursor.execute("UPDATE students SET password=%s WHERE student_id=%s",
                       (generate_password_hash(new_pass), session['student_id']))
        mysql.connection.commit()
        flash("Password updated successfully!", "success")
    else:
        flash("Old password incorrect!", "danger")

    cursor.close()
    return redirect(url_for('student_dashboard'))


# ---------- STUDENT LOGOUT ----------
@app.route('/student_logout')
def student_logout():
    session.pop('student_id', None)
    session.pop('student_name', None)
    flash("Logged out successfully.", "info")
    return redirect(url_for('header'))


# =====================================================
# ===================== ADMIN SECTION =================
# =====================================================

@app.route('/adminlogin', methods=['GET', 'POST'])
def adminlogin():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        cursor = mysql.connection.cursor()
        cursor.execute("SELECT * FROM admin WHERE username=%s AND password=%s", (username, password))
        admin = cursor.fetchone()
        cursor.close()
        if admin:
            session['admin'] = username
            return redirect(url_for('admin_dashboard'))
        else:
            flash("Invalid credentials!", "danger")
    return render_template('adminlogin.html')


# ---------- ADMIN DASHBOARD ----------
@app.route('/admin_dashboard')
def admin_dashboard():
    if 'admin' not in session:
        return redirect(url_for('adminlogin'))

    cursor = mysql.connection.cursor()
    
    # Dashboard counts
    cursor.execute("SELECT COUNT(*) FROM books")
    total_books = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM students")
    total_students = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM issued_books WHERE status='Issued'")
    issued_books = cursor.fetchone()[0]

    # Recent issued books
    cursor.execute("""
        SELECT i.id, s.student_id, b.title, i.issue_date, i.return_date
        FROM issued_books i
        JOIN students s ON i.student_id = s.student_id
        JOIN books b ON i.book_id = b.id
        ORDER BY i.issue_date DESC
        LIMIT 5
    """)
    recent_issued = cursor.fetchall()
    cursor.close()

    return render_template('admin_dashboard.html',
                           total_books=total_books,
                           total_students=total_students,
                           issued_books=issued_books,
                           recent_issued=recent_issued)

@app.route('/admin_students')
def admin_students():
    if 'admin' not in session:
        return redirect(url_for('adminlogin'))

    cursor = mysql.connection.cursor()
    cursor.execute("SELECT id, student_id, name, email FROM students")
    students = cursor.fetchall()
    cursor.close()

    return render_template("admin_students.html", students=students)

@app.route('/delete_student<int:student_id>')
def delete_student(student_id):
    if 'admin' not in session:
        return redirect(url_for('adminlogin'))

    cursor = mysql.connection.cursor()
    cursor.execute("DELETE FROM students WHERE id = %s", (id,))
    mysql.connection.commit()
    cursor.close()

    flash("Student deleted successfully!", "success")
    return redirect(url_for('admin_students'))


# ---------- ADD BOOK ----------
@app.route('/add_book', methods=['GET', 'POST'])
def add_book():
    if 'admin' not in session:
        return redirect(url_for('adminlogin'))

    if request.method == 'POST':
        accno = request.form['accno']
        title = request.form['title']
        author = request.form['author']
        edition = request.form['edition']
        year = request.form['year']
        remarks = request.form['remarks']

        cursor = mysql.connection.cursor()
        cursor.execute("""
            INSERT INTO books (accno, title, author, edition, year, remarks)
            VALUES (%s,%s,%s,%s,%s,%s)
        """, (accno, title, author, edition, year, remarks))
        mysql.connection.commit()
        cursor.close()
        flash("Book added successfully!", "success")
        return redirect(url_for('view_books'))

    return render_template('add_book.html')


# ---------- VIEW BOOKS ----------
@app.route('/view_books')
def view_books():
    if 'admin' not in session:
        return redirect(url_for('adminlogin'))
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT * FROM books")
    books = cursor.fetchall()
    cursor.close()
    return render_template('view_books.html', books=books)


# ---------- DELETE BOOK ----------
@app.route('/delete_book/<int:book_id>')
def delete_book(book_id):
    if 'admin' not in session:
        return redirect(url_for('adminlogin'))
    
    cursor = mysql.connection.cursor()
    
    # Delete the book
    cursor.execute("DELETE FROM books WHERE id=%s", (book_id,))
    mysql.connection.commit()
    cursor.close()

    flash("Book deleted successfully!", "success")  # Flash message
    return redirect(url_for('view_books'))


# ---------- ADMIN ISSUE BOOK ----------


@app.route('/issue_book', methods=['GET', 'POST'])
def issue_book():
    if 'admin' not in session:
        return redirect(url_for('adminlogin'))

    cursor = mysql.connection.cursor()

    request_id = request.args.get('request_id')  # Get request_id from URL

    student_data = None
    book_data = None

    if request_id:
        # Fetch student and book details from the request
        cursor.execute("""
            SELECT rb.student_id, s.name, s.email, rb.accno, b.title, b.author, b.edition, b.id
            FROM request_books rb
            JOIN students s ON rb.student_id = s.student_id
            JOIN books b ON rb.accno = b.accno
            WHERE rb.request_id=%s
        """, (request_id,))
        result = cursor.fetchone()
        if result:
            student_data = {
                "student_id": result[0],
                "name": result[1],
                "email": result[2]
            }
            book_data = {
                "accno": result[3],
                "title": result[4],
                "author": result[5],
                "edition": result[6],
                "book_id": result[7]
            }

    # Get all students (for manual selection)
    cursor.execute("SELECT student_id, name FROM students")
    students = cursor.fetchall()

    # Get available books (for manual selection or search)
    search_query = request.args.get('search', '').strip()
    if search_query:
        cursor.execute("""
            SELECT id, accno, title, author, edition
            FROM books
            WHERE status='Available' AND (title LIKE %s OR author LIKE %s OR accno LIKE %s)
            ORDER BY title ASC
        """, (f"%{search_query}%", f"%{search_query}%", f"%{search_query}%"))
    else:
        cursor.execute("""
            SELECT id, accno, title, author, edition
            FROM books
            WHERE status='Available'
            ORDER BY title ASC
        """)
    books = cursor.fetchall()

    # Handle POST: issue book
    if request.method == 'POST':
        student_id = request.form['student_id']
        book_id = request.form['book_id']
        issue_date = request.form['issue_date']
        return_date = request.form['return_date']

        cursor.execute("""
            INSERT INTO issued_books (student_id, book_id, issue_date, return_date, status)
            VALUES (%s, %s, %s, %s, 'Issued')
        """, (student_id, book_id, issue_date, return_date))

        # Update book status
        cursor.execute("UPDATE books SET status='Issued' WHERE id=%s", (book_id,))

        # If this came from a request, update request status
        if request_id:
            cursor.execute("UPDATE request_books SET status='Issued' WHERE request_id=%s", (request_id,))

        mysql.connection.commit()
        flash("Book issued successfully!", "success")
        return redirect(url_for('issued_requests') if request_id else url_for('issued_books'))

    cursor.close()
    return render_template('issue_book.html',
                           students=students,
                           books=books,
                           student_data=student_data,
                           book_data=book_data,
                           search_query=search_query,
                           now=datetime.now(),
                           timedelta=timedelta)

# ---------- ISSUED BOOKS (ADMIN VIEW) ----------

# ----------------- ISSUED BOOKS PAGE -----------------
@app.route('/issued_books')
def issued_books():
    if 'admin' not in session:
        return redirect(url_for('adminlogin'))

    cursor = mysql.connection.cursor()

    # Optional: delete returned books older than 1 day
    cursor.execute("""
        DELETE FROM issued_books
        WHERE status='Returned' AND return_date < %s
    """, (datetime.now() - timedelta(days=1),))

    # Fetch current issued books
    cursor.execute("""
        SELECT i.id, s.student_id, b.title, i.issue_date, i.return_date, i.status
        FROM issued_books i
        JOIN students s ON i.student_id = s.student_id
        JOIN books b ON i.book_id = b.id
        WHERE i.status='Issued'
    """)
    rows = cursor.fetchall()
    cursor.close()

    data = []
    for r in rows:
        data.append({
            'id': r[0],
            'student_id': r[1],
            'title': r[2],
            'issue_date': r[3],
            'return_date': r[4],
            'status': r[5]
        })

    return render_template('issued_books.html', data=data)

# ----------------- MARK RETURNED ROUTE -----------------
@app.route('/return_book/<int:issued_id>')
def return_book(issued_id):
    if 'admin' not in session:
        return redirect(url_for('adminlogin'))

    cursor = mysql.connection.cursor()

    # Get the book_id before deleting
    cursor.execute("SELECT book_id FROM issued_books WHERE id=%s", (issued_id,))
    book = cursor.fetchone()

    if book:
        # Update book to Available
        cursor.execute("UPDATE books SET status='Available' WHERE id=%s", (book[0],))

    # Delete issued_books record
    cursor.execute("DELETE FROM issued_books WHERE id=%s", (issued_id,))
    
    mysql.connection.commit()
    cursor.close()

    flash("Book returned and removed from issued list!", "success")
    return redirect(url_for('issued_books'))
# ---------- ADMIN LOGOUT ----------
@app.route('/admin_logout')
def admin_logout():
    session.pop('admin', None)
    flash("Admin logged out successfully.", "info")
    return redirect(url_for('header'))

# View all student requests
@app.route('/view_requests')
def view_requests():
    cursor = mysql.connection.cursor()
    query = """
        SELECT rb.request_id, rb.status, s.name, s.email, rb.accno,
               b.title, rb.request_date, b.status AS book_status
        FROM request_books rb
        JOIN students s ON rb.student_id = s.student_id
        JOIN books b ON rb.accno = b.accno
        ORDER BY rb.request_date DESC
    """
    cursor.execute(query)
    requests = cursor.fetchall()
    cursor.close()
    return render_template('view_requests.html', requests=requests)


# Approve request → redirect to Issue Book page
@app.route('/approve_request/<int:request_id>')
def approve_request(request_id):
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT status FROM request_books WHERE request_id=%s", (request_id,))
    result = cursor.fetchone()
    if not result:
        cursor.close()
        flash("Request not found.", "danger")
        return redirect(url_for('view_requests'))

    if result[0] != "Pending":
        cursor.close()
        flash("Request is already processed.", "warning")
        return redirect(url_for('view_requests'))

    # Approve
    cursor.execute("UPDATE request_books SET status='Accepted' WHERE request_id=%s", (request_id,))
    mysql.connection.commit()
    cursor.close()

    flash("Request approved! Redirecting to Issue Book page.", "success")
    return redirect(url_for('issue_book', request_id=request_id))


@app.route('/reject_request/<int:request_id>')
def reject_request(request_id):
    cursor = mysql.connection.cursor()
    
    # Check if request exists
    cursor.execute("SELECT status, request_date FROM request_books WHERE request_id=%s", (request_id,))
    result = cursor.fetchone()
    if not result:
        cursor.close()
        flash("Request not found.", "danger")
        return redirect(url_for('view_requests'))

    status, request_date = result

    # Only allow rejecting Pending requests
    if status != 'Pending':
        cursor.close()
        flash("Request cannot be rejected.", "warning")
        return redirect(url_for('view_requests'))

    # Update status to Rejected
    cursor.execute("UPDATE request_books SET status='Rejected' WHERE request_id=%s", (request_id,))
    mysql.connection.commit()
    cursor.close()

    flash("Request rejected. It will be removed after 1 day.", "warning")
    return redirect(url_for('view_requests'))
def delete_old_rejected_requests():
    cursor = mysql.connection.cursor()
    cursor.execute("""
        DELETE FROM request_books
        WHERE status='Rejected' AND request_date < %s
    """, (datetime.now() - timedelta(days=1),))
    mysql.connection.commit()
    cursor.close()
    print("Old rejected requests deleted.")

# --- 2. Setup scheduler ---
scheduler = BackgroundScheduler()
scheduler.add_job(delete_old_rejected_requests, 'interval', hours=1)
scheduler.start()

if __name__ == '__main__':
    app.run(debug=True)
