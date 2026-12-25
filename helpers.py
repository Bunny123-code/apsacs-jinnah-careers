from flask import g, request, redirect, session, url_for
from functools import wraps
import uuid, os, turso_serverless, boto3
from werkzeug.utils import secure_filename
from dotenv import load_dotenv
from datetime import date, datetime
from slugify import slugify
from zoneinfo import ZoneInfo


load_dotenv(override=True)


BUCKET = os.getenv("R2_BUCKET_NAME")

# Configure S3 client
s3 = boto3.client(
    service_name="s3",
    endpoint_url=os.getenv("S3_API_KEY"),
    aws_access_key_id=os.getenv("S3_ACCESS_KEY_ID"),
    aws_secret_access_key=os.getenv("S3_SECRET_ACCESS_KEY"),
    region_name="auto",
)


def upload_file(file, key):
    s3.upload_fileobj(
        Fileobj=file,
        Bucket=BUCKET,
        Key=key,
        ExtraArgs={"ContentType": file.content_type},
    )


def get_view_url(key):
    return s3.generate_presigned_url(
        ClientMethod="get_object",
        Params={"Bucket":BUCKET, "Key": key},
        ExpiresIn=3600,
    )


def delete_file(key):
    s3.delete_object(
        Bucket=BUCKET,
        Key=key
    )


def delete_multiple_files(keys_list):
    for i in range(0, len(keys_list), 1000):
        batch = keys_list[i: i + 1000]
        response = s3.delete_objects(
            Bucket=BUCKET,
            Delete = {
                "Objects": batch,
                "Quiet": True
            }
        )

        if "Errors" in response:
            raise Exception("Failed to delete some files from R2")

def admin_required(f):
    """
    Decorate routes to require login.

    https://flask.palletsprojects.com/en/latest/patterns/viewdecorators/
    """

    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get("admin_id") is None:
            return redirect(url_for("admin_login"))
        return f(*args, **kwargs)

    return decorated_function


# Converts turso tuples into dicts
def dict_factory(cursor, row):
    columns = [col_name[0] for col_name in cursor.description]
    return dict(zip(columns, row))


def get_db():
    
    # Connect database
    conn = turso_serverless.connect(
        os.environ.get("TURSO_DATABASE_URL"),
        auth_token=os.environ.get("TURSO_AUTH_TOKEN")
        )

    conn.execute("PRAGMA foreign_keys = ON;")
    conn.row_factory = dict_factory
    return conn


def init_db():
    db = get_db()

    db.execute(""" CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT UNIQUE,
        title TEXT NOT NULL,
        title_slug TEXT NOT NULL,
        summary TEXT NOT NULL,
        description TEXT NOT NULL,
        requirements TEXT NOT NULL,
        additional_details TEXT,
        experience_years INTEGER NOT NULL,
        salary INTEGER NOT NULL,
        grade_level TEXT,
        job_level TEXT,
        job_type TEXT,
        minimum_qualification TEXT NOT NULL,
        deadline TEXT NOT NULL CHECK( DATE(deadline, '+0 days') = deadline),
        is_closed INTEGER NOT NULL CHECK (is_closed IN (0, 1)) DEFAULT 0,
        is_teaching_job INTEGER NOT NULL CHECK (is_teaching_job IN (0, 1))
        )
    """)

    db.commit()

    db.execute(""" CREATE TABLE IF NOT EXISTS applicants (
        id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT UNIQUE,
        job_id INTEGER NOT NULL,
        name TEXT NOT NULL, 
        father_name TEXT NOT NULL,
        email TEXT NOT NULL,
        phone TEXT NOT NULL,
        highest_qualification TEXT NOT NULL,
        major_subject TEXT,
        extra_information TEXT,
        resume_key TEXT NOT NULL,
        domicile_key TEXT NOT NULL,
        FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE CASCADE
        )
    """)

    db.commit()

    db.execute(""" CREATE TABLE IF NOT EXISTS applicant_experiences (
        id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT UNIQUE,
        applicant_id INTEGER NOT NULL,
        organization TEXT NOT NULL,
        years_worked REAL NOT NULL,
        FOREIGN KEY(applicant_id) REFERENCES applicants(id) ON DELETE CASCADE
        )
    """)

    db.commit()

    db.execute(""" CREATE TABLE IF NOT EXISTS admins (
        id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT UNIQUE,
        username TEXT NOT NULL UNIQUE,
        hash TEXT NOT NULL
        )
    """)
    
    db.commit()

    db.close()


def get_unique_filename(ext):
    return f"{uuid.uuid4().hex}.{ext.lower()}"



def generate_key(folder, ext):
    return f"{folder}/{get_unique_filename(ext)}"


def contains_only_alphabets(string):
    string_list = string.strip().split(" ")

    for s in string_list:
        if not s.strip().isalpha():
            return False

    return True




def validate_job_data(form):

    # Validate common job data

    job_title = form.get("job-title").strip()
    job_summary = form.get("job-summary").strip()
    job_description = form.get("job-description").strip()
    job_requirements = form.get("job-requirements").strip()
    additional_details = form.get("additional-details").strip()
    minimum_qualification = form.get("minimum-qualification")
    no_experience_required = "no-experience-required" in form
    salary_negotiable = "salary-negotiable" in form
    job_deadline = form.get("job-deadline")


    if not job_title:
        return {"is_valid": False, "category": "job-title", "message": "Job title not provided"}

    if not job_summary:
        return {"is_valid": False, "category": "job-summary", "message": "Job summary not provided"}

    if not job_description:
        return {"is_valid": False, "category": "job-description", "message": "Job description not provided"}

    if not job_requirements:
        return {"is_valid": False, "category": "job-requirements", "message": "Job requirements not provided"}

    
    if not job_title.isascii():
        return {"is_valid": False, "category": "job-title", "message": "Job title contains invalid characters"}


    # Validate job eligibility

    if no_experience_required:
        experience_years = 0
    else:
        try:
            experience_years = int(request.form.get("experience-years"))
        except ValueError, TypeError:
            return {"is_valid": False, "category": "experience-required", "message": "Invalid experience years"}



    if not minimum_qualification in ("No Qualification Required", "Matriculation", "Intermediate", "Bachelors", "Masters"):
        return {"is_valid": False, "category": "minimum-qualification", "message": "Invalid selection"}


    # Validate uncommon job data

    job_category = request.form.get("job-category")
    grade_level = None
    job_level = None
    job_type = None
    
    if not job_category:
        return {"is_valid": False, "category": "job-category", "message": "Please select a job category"}

    if job_category not in ("1", "0"):
        return {"is_valid": False, "category": "job-category", "message": "Invalid selection"}

    is_teaching_job = job_category == "1"

    if is_teaching_job:
        grade_level = request.form.get("grade-level")
        if grade_level not in ("College Section", "Senior Section", "Middle Section", "Junior Section"):
            return {"is_valid": False, "category": "grade-level", "message": "Invalid selection"}
    else:

        job_level = request.form.get("job-level")
        job_type = request.form.get("job-type") 
        
        if job_level not in ("Entry Level", "Mid Level", "Senior Level"):
            return {"is_valid": False, "category": "job-level", "message": "Invalid selection"}


        if job_type not in ("Full-time", "Part-time", "Internship"):
            return {"is_valid": False, "category": "job-type", "message": "Invalid selection"}


    # Validate salary
    if salary_negotiable:
        salary = 0
    else:
        try:
            salary = int(request.form.get("salary"))
        except ValueError, TypeError:
            return {"is_valid": False, "category": "salary", "message": "Invalid salary"}


    # Validate deadline

    if not job_deadline:
        return {"is_valid": False, "category": "job-deadline", "message": "Job deadline not specified"}

    try:
        d = date.fromisoformat(job_deadline)
    except ValueError:
        return {"is_valid": False, "category": "job-deadline", "message": "Invalid date"}

    if d <= date.today():
        return {"is_valid": False, "category": "job-deadline", "message": "Deadline must be a future date"}


    return {
        "is_valid": True,
        "category": None,
        "message": None,
        "title": job_title,
        "title_slug": get_slug(job_title),
        "summary": job_summary,
        "description": job_description,
        "requirements": job_requirements,
        "additional_details": additional_details,
        "experience_years": experience_years,
        "salary": salary,
        "grade_level": grade_level,
        "job_level": job_level,
        "job_type": job_type,
        "minimum_qualification": minimum_qualification,
        "job_deadline": job_deadline,
        "is_teaching_job": is_teaching_job,
    }
    

def get_slug(text):
    REPLACEMENTS = [
    ("C++", "cpp"),
    ("C#", "csharp"),
    ]

    return slugify(text, replacements=REPLACEMENTS)


def extract_file_extension(filename):
    if "." in filename:
        return filename.rsplit(".", 1)[1].lower()
    
    return ""



def is_valid_filetype(header, ext, allowed_exts):
    
    MAGIC_BYTES = {
        "png": b"\x89PNG\r\n\x1a\n",
        "jpg": b"\xff\xd8\xff",
        "jpeg": b"\xff\xd8\xff",
        "pdf": b"%PDF-",
        "docx": b"PK\x03\x04"
    }

    if (ext not in allowed_exts) or (ext not in MAGIC_BYTES) :
        return False

    return header.startswith(MAGIC_BYTES[ext])




def validate_uploaded_file(file, max_size_mb, allowed_exts, field_name = "File"):

    if not file or file.filename == "":
        return {"is_valid": False, "message": f"{field_name} not uploaded"}


    filename = secure_filename(file.filename)

    ext = extract_file_extension(filename)

    header = file.read(8)
    file.seek(0, os.SEEK_END)
    
    if not is_valid_filetype(header, ext, allowed_exts):  
        return {"is_valid": False, "message": f"{field_name} must be {', '.join(ext.upper() for ext in sorted(allowed_exts)) }"}      


    if file.tell() > (max_size_mb * 1024 * 1024):
        return {"is_valid": False, "message": f"{field_name} is too large!"}

    file.seek(0)
    return {"is_valid": True, "ext": ext}



def is_valid_phone(phone):

    if not len(phone) == 11:
        return False

    if not phone.startswith("03"):
        return False

    for n in phone:
        if not (n.isascii() or n.isdigit()):
            return False
        
    return True



def delete_applicants(job_id):
    db = get_db()
    applicants = db.execute(""" SELECT * FROM applicants WHERE job_id = ? """, (job_id,)).fetchall()
    db.close()
    
    keys = []
    for applicant in applicants:
        keys.append({"Key": applicant["resume_key"]})
        keys.append({"Key": applicant["domicile_key"]})

    delete_multiple_files(keys)



def handle_job_closing():

    today_pkt = datetime.now(ZoneInfo("Asia/Karachi")).date()

    db = get_db()

    db.execute(""" UPDATE jobs SET is_closed = ? WHERE deadline < ? """, (1, str(today_pkt)))
    db.commit()

    db.close()



def is_closed_job(job_id):

    db = get_db()
    is_closed = db.execute(""" SELECT is_closed FROM jobs WHERE id = ? """, (job_id, )).fetchone()["is_closed"]
    db.close()

    if is_closed:
        return True

    return False

    