from flask import Flask, flash, redirect, render_template, request, session, jsonify, url_for, send_from_directory, abort, g
from flask_session import Session
from helpers import admin_required, get_db, init_db, validate_job_data, validate_uploaded_file, generate_key, upload_file, delete_file, get_view_url, contains_only_alphabets, is_valid_phone, delete_applicants, is_closed_job, is_demo
import os
from werkzeug.security import check_password_hash, generate_password_hash
from datetime import timedelta, datetime
from dotenv import load_dotenv
from email_validator import validate_email, EmailNotValidError

load_dotenv(override=True)


# Configure Application
app = Flask(__name__)


# Config upload folder
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024


app.config["UPLOAD_FOLDER"] = "/app/data/uploads"


# Configure session to use filesystem (instead of signed cookies)
app.config["SESSION_PERMANENT"] = True
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=1)
app.config["SESSION_TYPE"] = "filesystem"
app.config["SESSION_FILE_DIR"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "flask_session")
app.config["SECRET_KEY"] = os.environ.get("SECRET_SESSION_KEY")

Session(app)

with app.app_context():
	init_db()

@app.after_request
def after_request(response):
	"""Ensure responses aren't cached"""
	response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
	response.headers["Expires"] = 0
	response.headers["Pragma"] = "no-cache"
	return response


@app.before_request
def auto_login_demo():
    if is_demo():
        session["admin_id"] = "1"



@app.teardown_appcontext
def close_db(exception=None):
	db = g.pop("db", None)

	if db is not None:
		db.close()



@app.errorhandler(413)
def file_too_large(e):
	return jsonify({
		"redirect": False,
		"error": {"category": "files", "message": "Combined file size cannot exceed 5MB!"}
		}), 413



@app.route("/view-files/<applicant_id>/<file_type>")
def view_files(applicant_id, file_type):
	db = get_db()
	if file_type == "resume":
		row_key = "resume_key"
	elif file_type == "domicile":
		row_key = "domicile_key"
	else:
		abort(400)

	row = db.execute(""" SELECT resume_key, domicile_key FROM applicants WHERE id = ? """, (applicant_id, )).fetchone()

	if not row or not row[row_key]:
		return abort(400)
	return redirect(get_view_url(row[row_key]))




@app.route("/")
def index():
	return render_template("index.html")


@app.route("/jobs")
def jobs():

	db = get_db()
	jobs = db.execute(""" SELECT * FROM jobs """).fetchall()

	return render_template("jobs.html", jobs=jobs)


@app.route("/admin/post-a-job", methods=["GET", "POST"])
@admin_required
def post_job():

	if request.method == "POST":

		# Validate job data
		validation = validate_job_data(request.form) 

		if not validation["is_valid"]:
			return jsonify(
				{
					"redirect": False, 
					"error": {"category": validation["category"], "message": validation["message"]}
				}
			), 400


		db = get_db()


		# Check if this job already exists
		
		row = db.execute(""" SELECT grade_level FROM jobs WHERE title_slug = ? """, (validation["title_slug"], )).fetchone()
		if row:
			if validation["is_teaching_job"]:
				if row["grade_level"] == validation["grade_level"]:
					flash("This job is already listed!", "failure")
					return jsonify({"redirect": url_for('post_job')}), 400      
			else:
				flash("This job is already listed!", "failure")
				return jsonify({"redirect": url_for('post_job')}), 400      


		# Insert data into database
		data_tuple = (
			validation["title"],
			validation["title_slug"],
			validation["summary"],
			validation["description"],
			validation["requirements"],
			validation["additional_details"],
			validation["experience_years"],
			validation["salary"],
			validation["grade_level"],
			validation["job_level"],
			validation["job_type"],
			validation["minimum_qualification"],
			validation["job_deadline"],
			validation["is_teaching_job"]
		)

		db.execute("""
			INSERT INTO jobs (
				title,
				title_slug,
				summary,
				description,
				requirements,
				additional_details,
				experience_years,
				salary,
				grade_level,
				job_level,
				job_type,
				minimum_qualification,
				deadline,
				is_teaching_job
			) 
		
			VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
		
		""", data_tuple)

		db.commit()  

		flash("Job opening listed successfully!", "success")
		return jsonify({"redirect": url_for("jobs")}), 200

	else:
		return render_template("admin/post_job.html")



@app.route("/admin/edit/<job_id>", methods=["GET", "POST"])
@admin_required
def edit(job_id):

	db = get_db()

	job = db.execute(""" SELECT * FROM jobs WHERE id = ? """, (job_id, )).fetchone()
	if not job:
		abort(404)

	if request.method == "POST":
		
		# Validate job data
		validation = validate_job_data(request.form)

		if not validation["is_valid"]:
			return jsonify(
				{
					"redirect": False, 
					"error": {"category": validation["category"], "message": validation["message"]}
				}
			), 400


		# Insert data into database
		data_tuple = (
			validation["title"],
			validation["title_slug"],
			validation["summary"],
			validation["description"],
			validation["requirements"],
			validation["additional_details"],
			validation["experience_years"],
			validation["salary"],
			validation["grade_level"],
			validation["job_level"],
			validation["job_type"],
			validation["minimum_qualification"],
			validation["job_deadline"],
			validation["is_teaching_job"],
			is_closed_job(job_id),
			job_id
		)

		
		db = get_db()
		db.execute(""" UPDATE jobs SET
			title = ?,
			title_slug = ?,
			summary = ?,
			description = ?,
			requirements = ?,
			additional_details = ?,
			experience_years = ?,
			salary = ?,
			grade_level = ?,
			job_level = ?,
			job_type = ?,
			minimum_qualification = ?,
			deadline = ?,
			is_teaching_job = ?,
			is_closed = ?

			WHERE id = ?

		""", data_tuple)

		db.commit()

		flash("Job opening updated successfully!", "success")
		return jsonify({"redirect": url_for("jobs")}), 200


	else:
		row = db.execute(""" SELECT * FROM jobs WHERE id = ? """, (job_id,)).fetchone()
		return render_template("admin/edit.html", job=row, is_teaching_job=row["is_teaching_job"])





@app.route("/jobs/<job_id>/<title_slug>/details")
def job_details(job_id, title_slug):
	

	db = get_db()
	job = db.execute(""" SELECT * FROM jobs WHERE id = ? """, (job_id,)).fetchone()	

	if not job:
		abort(404)


	# Handle edge case
	if is_closed_job(job_id):
		return redirect(url_for("apply", job_id=job_id, title_slug=title_slug))
	

	deadline = job["deadline"]

	deadline_formatted = datetime.strftime(datetime.strptime(deadline, "%Y-%m-%d"), "%b %d, %Y")

	return render_template("job_details.html", job=job, deadline=deadline_formatted)




@app.route("/delete-job", methods=["POST"])
@admin_required
def delete_job():

	job_id = request.form.get("job-id")

	db = get_db()
	job = db.execute(""" SELECT * FROM jobs WHERE id = ? """, (job_id, )).fetchone()
	if not job:
		flash("Job already deleted!", "failure")
		return redirect(url_for("jobs"))


	try:
		delete_applicants(job_id)
	except Exception:
		flash("Something went wrong. Please try again.", "failure")
		return redirect(url_for("jobs"))


	db.execute(""" DELETE FROM jobs WHERE id = ? """, (job_id,))
	db.commit()


	flash("Job opening deleted successfully!", "success")
	return redirect(url_for('jobs'))


@app.route("/jobs/<job_id>/<title_slug>/apply", methods=["GET", "POST"])
def apply(job_id, title_slug):


	db = get_db()

	job = db.execute(""" SELECT * FROM jobs WHERE id = ? """, (job_id, )).fetchone()
	if not job:
		flash("This job no longer exists!", "failure")
		return redirect(url_for("jobs"))


	if request.method == "POST":

		# Handle edge case
		if is_closed_job(job_id):
			return jsonify({"redirect": url_for("apply", job_id=job_id, title_slug=title_slug)}), 400

		# Validate data
		name  = request.form.get("name").strip()
		father_name = request.form.get("father-name").strip()
		email = request.form.get("email").strip()
		phone = request.form.get("phone").strip()
		no_qualification = "no-qualification" in request.form
		extra_information = request.form.get("extra-information").strip()

		if not name:
			return jsonify({
				"redirect": False,
				"error": {"category": "name", "message": "Name is required"}
			}), 400


		if not father_name:
			return jsonify({
				"redirect": False,
				"error": {"category": "father-name", "message": "Father name is required"}
			}), 400


		if not email:
			return jsonify({
				"redirect": False,
				"error": {"category": "email", "message": "Email address is required"}
			}), 400


		if not phone:
			return jsonify({
				"redirect": False,
				"error": {"category": "phone", "message": "Phone number is required"}
			}), 400


		if not contains_only_alphabets(name):
			return jsonify({
				"redirect": False,
				"error": {"category": "name", "message": "Invalid name"}
			}), 400


		if not contains_only_alphabets(father_name):
			return jsonify({
				"redirect": False,
				"error": {"category": "father-name", "message": "Invalid father name"}
			}), 400


		try:
			email_info = validate_email(email, check_deliverability=True)
			email = email_info.normalized
		except EmailNotValidError:	
			return jsonify({
				"redirect": False,
				"error": {"category": "email", "message": "Invalid email"}
				}), 400


		phone = "0" + phone
		if not is_valid_phone(phone):
			return jsonify({
				"redirect": False,
				"error": {"category": "phone", "message": "Invalid phone number"}
				}), 400



		if no_qualification:
			highest_qualification = "No Qualification"
			major_subject = None
		else:
			highest_qualification = request.form.get("highest-qualification")
			major_subject = request.form.get("major-subject")

			if highest_qualification not in ("Matriculation", "Intermediate", "Bachelors", "Masters", "Phd"):
				return jsonify({
					"redirect": False,
					"error": {"category": "highest-qualification", "message": "Invalid selection"}
				}), 400



			if not major_subject:
				return jsonify({
					"redirect": False,
					"error": {"category": "major-subject", "message": "Major subject cannot be empty"}
				}), 400


		# Validate experiences
		experiences = []

		if "no-experience" in request.form:
			experiences_list = None
		else:
			organization_list = request.form.getlist("organization")
			years_list = request.form.getlist("years-worked")

			experiences_list = list(zip(organization_list, years_list))
			
			if (len(organization_list) != len(years_list)) or (len(experiences_list) > 4):
				flash("Invalid form submission!", "failure")
				return jsonify({"redirect": url_for("apply", title_slug=title_slug, job_id=job_id)}), 400


			if len(experiences_list) == 0:
				return jsonify({
					"redirect": False,
					"error": {"category": "experiences", "message": "Please add experiences"}
					}), 400


			for org, yrs in experiences_list:

				org = org.strip()
				yrs = yrs.strip()

				if (not org) or (not yrs):
					return jsonify({
						"redirect": False,
						"error": {"category": "experiences", "message": "Please make sure all experience fields are filled"}
						}), 400

				try:
					yrs = float(yrs)
					
					if yrs <= 0 or yrs > 50:
						raise ValueError

				except ValueError:
					return jsonify({
						"redirect": False,
						"error": {"category": "experiences", "message": "Please make sure all experience fields contain valid inputs"}
						}), 400


				# Add the valid experiences into the main experiences list
				experiences.append((org, yrs))              

		# Validate file upload
		resume_file = request.files.get("resume")
		domicile_file = request.files.get("domicile")

		resume_result = validate_uploaded_file(resume_file, 2, {"pdf", "docx"}, "Resume")

		if not resume_result["is_valid"]:
			return jsonify({
				"redirect": False,
				"error": {"category": "resume", "message": resume_result["message"]}
				}), 400


		domicile_result = validate_uploaded_file(domicile_file, 2, {"pdf", "docx", "png", "jpeg", "jpg"}, "Domcile")

		if not domicile_result["is_valid"]:
			return jsonify({
				"redirect": False,
				"error": {"category": "domicile", "message": domicile_result["message"]}
				}), 400
		

		resume_key = generate_key("resume", resume_result["ext"])
		domicile_key = generate_key("domicile", domicile_result["ext"])

		# Handle edge case: if job is deleted while applicant is submitting
		row = db.execute(""" SELECT * FROM jobs WHERE id = ? """, (job_id, )).fetchone()
		if not row:
			flash("This job no longer exists", "failure")
			return jsonify({"redirect": url_for("jobs")}), 400
		

		# Upload files to database

		# Handle edge case: in case if file uploads fail
		uploaded_keys = []
		
		try:
			upload_file(resume_file, resume_key)
			uploaded_keys.append(resume_key)
			upload_file(domicile_file, domicile_key)
			uploaded_keys.append(domicile_key)

		except Exception:
			if uploaded_keys:
				for key in uploaded_keys:
					try:
						delete_file(key)
					except Exception:
						flash("Something went wrong. Please try again.", "failure")
						return jsonify({"redirect": url_for("apply", title_slug=title_slug, job_id=job_id)}), 400         
		
			flash("Something went wrong. Please try again.", "failure")
			return jsonify({"redirect": url_for("apply", title_slug=title_slug, job_id=job_id)}), 400


		# Upload data to database 

		cursor = db.execute(""" INSERT INTO applicants (
			job_id,
			name,
			father_name,
			email,
			phone,
			highest_qualification,
			major_subject,
			extra_information,
			resume_key,
			domicile_key
			)
			
			VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

		""", (job_id, name, father_name, email, phone, highest_qualification, major_subject, extra_information, resume_key, domicile_key))

		applicant_id = cursor.lastrowid
		db.commit()

		if len(experiences)  != 0:
			db.executemany(""" INSERT INTO applicant_experiences (
					applicant_id,
					organization,
					years_worked
				)

				VALUES (?, ?, ?)

			""", [(applicant_id, org, yrs) for org, yrs in experiences])

			db.commit()


		flash("Applied for the job successfully!", "success")
		return jsonify({"redirect": url_for("jobs")}), 200

	else:
		row = db.execute(""" SELECT * FROM jobs WHERE id = ? """, (job_id,)).fetchone()
		return render_template("apply.html", job=row)


@app.route("/jobs/<job_id>/applicants")
@admin_required
def applicants(job_id):
	
	db = get_db()

	job = db.execute(""" SELECT * FROM jobs WHERE id = ? """, (job_id,)).fetchone()
	if not job:
		abort(404)


	applicants = db.execute(""" SELECT * FROM applicants WHERE job_id = ? """, job_id).fetchall()

	rows = db.execute(""" SELECT applicant_id, SUM(years_worked) AS total_experience_years
		FROM applicant_experiences
		GROUP BY applicant_id
		""").fetchall()

	total_applicants = db.execute(""" SELECT COUNT(id) as total_applicants FROM applicants """).fetchone()["total_applicants"]

	total_experiences = {}

	for row in rows:
		years = row["total_experience_years"]
		total_experiences[row["applicant_id"]] = int(years) if float(years).is_integer() else years

	return render_template("admin/applicants.html", applicants=applicants, total_experiences=total_experiences, job_id=job_id, total_applicants=total_applicants)



@app.route("/view-applicantion/<applicant_id>")
@admin_required
def view_applicantion(applicant_id):
	
	db = get_db()
	applicant_information = db.execute(""" SELECT * FROM applicants WHERE id = ? """, (applicant_id, )).fetchone()

	if not applicant_information:
		abort(404)

	applicant_experiences = db.execute(""" SELECT * FROM applicant_experiences WHERE applicant_id = ? """, (applicant_id, )).fetchall()

	return render_template("admin/view_applicant.html", applicant=applicant_information, experiences=applicant_experiences)



@app.route("/delete-applicant", methods=["POST"])
@admin_required
def delete_applicant():

	applicant_id = request.form.get("applicant-id")

	db = get_db()

	row = db.execute(""" SELECT * FROM applicants WHERE id = ? """, (applicant_id, )).fetchone()

	if not row:
		flash("Applicant already deleted!", "failure")
		return redirect(url_for("applicants"))


	# Delete files

	# Handle edge case: in case if deletion fails
	try:
		delete_file(row["resume_key"])
		delete_file(row["domicile_key"])
	except Exception:
		flash("Something went wrong. Please try again.", "failure")
		return redirect(url_for("applicants", job_id=row["job_id"]))


	db.execute(""" DELETE FROM applicants WHERE id = ? """, (applicant_id, ))
	db.commit()

	flash("Applicant deleted successfully!", "success")
	return redirect(url_for("applicants", job_id=row["job_id"]))




@app.route("/jobs/<job_id>/delete-all-applicants/", methods=["POST"])
@admin_required
def delete_all_applicants(job_id):

	db = get_db()

	job = db.execute(""" SELECT * FROM jobs WHERE id = ? """, (job_id, )).fetchone()
	if not job:
		abort(404)


	try:
		delete_applicants(job_id)
	except Exception:
		flash("Something went wrong. Please try again.", "failure")
		return redirect(url_for("applicants", job_id=job_id))


	db.execute(""" DELETE FROM applicants WHERE job_id = ? """, (job_id, ))
	db.commit()

	flash("All applicants deleted successfully!", "success")
	return redirect(url_for("jobs"))




@app.route("/contact-us")
def contact():
	return render_template("contact.html")


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():

	# Forget any admin_id 
	session.clear()

	if request.method == "POST":
		username = request.form.get("username").strip()
		password = request.form.get("password").strip()

		if not username:
			return jsonify({
				"redirect": False,
				"error": {"category": "username", "message": "Username not provided"}
				}), 400 

		if not password:
			return jsonify({
				"redirect": False,
				"error": {"category": "password", "message": "Password not provided"}
				}), 400 


		db = get_db()
		row = db.execute(""" SELECT * FROM admins WHERE username = ?""", (username, )).fetchone()

		if not row:
			return jsonify({
				"redirect": False,
				"error": {"category": "username", "message": "Invalid username"}
				}), 400

		if not check_password_hash(row["hash"], password):
			return jsonify({
				"redirect": False,
				"error": {"category": "password", "message": "Invalid password"}
				}), 400

		# Rememer which user has logged in
		session["admin_id"] = row["id"]


		return jsonify({"redirect": url_for("jobs")}), 200

	else:
		return render_template("admin/login.html")



@app.route("/logout")
def logout():
	"""Log user out"""

	# Forget any admin_id
	session.clear()

	# Redirect user to login form
	return redirect(url_for("admin_login"))


