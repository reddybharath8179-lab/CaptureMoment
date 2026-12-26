
import os
import uuid
from datetime import datetime, timezone

import boto3
from flask import (
    Flask, render_template, request,
    redirect, url_for, session, flash
)
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import (
    ClientError,
    NoCredentialsError,
    PartialCredentialsError
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)

app.secret_key = os.environ.get(
    "FLASK_SECRET_KEY",
    "capturemoments-development-secret-change-before-deployment"
)

app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

UPLOAD_FOLDER = os.path.join(app.root_path, "static", "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

# AWS DynamoDB connection
dynamodb = boto3.resource(
    "dynamodb",
    region_name="ap-south-1"
)

users = dynamodb.Table("CaptureMomentsUsers")
photos = dynamodb.Table("CaptureMomentsPhotos")


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def get_all_items(table, **kwargs):
    response = table.scan(**kwargs)
    items = response.get("Items", [])

    while "LastEvaluatedKey" in response:
        response = table.scan(
            ExclusiveStartKey=response["LastEvaluatedKey"],
            **kwargs
        )
        items.extend(response.get("Items", []))

    return items


@app.route("/")
def index():
    try:
        all_photos = get_all_items(photos)

        all_photos.sort(
            key=lambda photo: photo.get("created_at", ""),
            reverse=True
        )

        return render_template("index.html", photos=all_photos)

    except (ClientError, NoCredentialsError,
            PartialCredentialsError) as e:

        print("GALLERY ERROR:", repr(e))
        flash("Unable to load gallery. Check AWS connection.", "error")

        return render_template("index.html", photos=[])


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":

        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not username or not email or not password:
            flash("Please fill in all fields.", "error")
            return redirect(url_for("register"))

        if len(username) > 40 or len(password) < 6:
            flash(
                "Username must be under 40 characters "
                "and password at least 6 characters.",
                "error"
            )
            return redirect(url_for("register"))

        try:
            found_users = get_all_items(
                users,
                FilterExpression=Attr("email").eq(email)
            )

            if found_users:
                flash("This email is already registered.", "error")
                return redirect(url_for("register"))

            users.put_item(
                Item={
                    "user_id": str(uuid.uuid4()),
                    "username": username,
                    "email": email,
                    "password": generate_password_hash(password)
                }
            )

            flash("Account created successfully. Please log in.", "success")
            return redirect(url_for("login"))

        except (ClientError, NoCredentialsError,
                PartialCredentialsError) as e:

            print("REGISTRATION ERROR:", repr(e))
            flash("Registration failed. Check AWS permissions.", "error")

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        try:
            found_users = get_all_items(
                users,
                FilterExpression=Attr("email").eq(email)
            )

            if found_users and check_password_hash(
                found_users[0]["password"], password
            ):

                session.clear()
                session["user_id"] = found_users[0]["user_id"]
                session["username"] = found_users[0]["username"]

                flash("Welcome back!", "success")
                return redirect(url_for("index"))

            flash("Invalid email or password.", "error")

        except (ClientError, NoCredentialsError,
                PartialCredentialsError) as e:

            print("LOGIN ERROR:", repr(e))
            flash("Login failed. Check AWS connection.", "error")

    return render_template("login.html")


@app.route("/upload", methods=["POST"])
def upload():

    if "user_id" not in session:
        flash("Please log in before uploading photos.", "error")
        return redirect(url_for("login"))

    if "photo" not in request.files:
        flash("Please select a photo.", "error")
        return redirect(url_for("index"))

    file = request.files["photo"]
    caption = request.form.get("caption", "").strip()

    if not file or file.filename == "":
        flash("No photo selected.", "error")
        return redirect(url_for("index"))

    if not allowed_file(file.filename):
        flash("Only JPG, JPEG, PNG and WEBP files are allowed.", "error")
        return redirect(url_for("index"))

    filename = str(uuid.uuid4()) + "_" + secure_filename(file.filename)
    filepath = os.path.join(UPLOAD_FOLDER, filename)

    try:
        file.save(filepath)

        photos.put_item(
            Item={
                "photo_id": str(uuid.uuid4()),
                "user_id": session["user_id"],
                "username": session["username"],
                "filename": filename,
                "caption": caption[:200],
                "created_at": datetime.now(timezone.utc).isoformat()
            }
        )

        flash("Your moment was uploaded successfully!", "success")

    except (ClientError, NoCredentialsError,
            PartialCredentialsError) as e:

        print("UPLOAD ERROR:", repr(e))

        if os.path.exists(filepath):
            os.remove(filepath)

        flash("Photo upload failed. Check AWS connection.", "error")

    except OSError as e:

        print("FILE ERROR:", repr(e))
        flash("Unable to save the photo. Check your uploads folder.", "error")

    return redirect(url_for("index"))


@app.route("/logout")
def logout():
    session.clear()
    flash("You have logged out successfully.", "success")
    return redirect(url_for("index"))


@app.errorhandler(413)
def file_too_large(error):
    flash("Image size must be 5 MB or less.", "error")
    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(debug=True)
