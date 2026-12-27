"""
WTForms definitions for server-side input validation and CSRF protection.
"""
from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import (
    FloatField,
    HiddenField,
    PasswordField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, EqualTo, Length, Optional, Regexp
from models import ISSUE_CATEGORIES

EMAIL_REGEX = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class RegistrationForm(FlaskForm):
    full_name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Full name is required."),
            Length(min=2, max=120),
        ],
    )
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email is required."),
            Length(max=180),
            Regexp(EMAIL_REGEX, message="Please enter a valid email address."),
        ],
    )
    phone = StringField(
        "Phone Number (Optional)",
        validators=[
            Optional(),
            Length(max=30),
        ],
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Password is required."),
            Length(min=8, max=128, message="Password must be at least 8 characters."),
        ],
    )
    confirm_password = PasswordField(
        "Confirm Password",
        validators=[
            DataRequired(message="Please confirm your password."),
            EqualTo("password", message="Passwords must match."),
        ],
    )
    submit = SubmitField("Create Citizen Account")


class LoginForm(FlaskForm):
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email is required."),
            Regexp(EMAIL_REGEX, message="Please enter a valid email address."),
        ],
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(message="Password is required.")],
    )
    submit = SubmitField("Sign In")


class ComplaintForm(FlaskForm):
    title = StringField(
        "Complaint Title",
        validators=[
            DataRequired(message="Please provide a short title."),
            Length(min=5, max=180),
        ],
    )
    description = TextAreaField(
        "Detailed Description",
        validators=[
            DataRequired(message="Please describe the civic issue."),
            Length(min=10, max=3000),
        ],
    )
    category = SelectField(
        "Issue Category",
        choices=[
            ("Road Damage", "Road Damage and Potholes"),
            ("Garbage Collection", "Garbage Collection"),
            ("Water Leakage", "Water Leakage"),
            ("Broken Streetlight", "Broken Streetlights"),
            ("Drainage & Sanitation", "Drainage and Sanitation"),
            ("Other", "Other"),
        ],
        validators=[DataRequired()],
    )
    location_text = StringField(
        "Location / Landmark",
        validators=[
            DataRequired(message="Please enter a location or click on the map."),
            Length(min=3, max=255),
        ],
    )
    latitude = FloatField("Latitude", validators=[Optional()])
    longitude = FloatField("Longitude", validators=[Optional()])
    photo = FileField(
        "Photo Evidence (Optional)",
        validators=[
            Optional(),
            FileAllowed(["png", "jpg", "jpeg", "webp"], "Only PNG, JPG, JPEG, or WEBP images are allowed."),
        ],
    )
    # Hidden fields populated when citizen reviews & approves an AI analysis
    ai_analysis_json = HiddenField("AI Analysis Payload", validators=[Optional()])
    ai_structured_description = HiddenField("AI Structured Description", validators=[Optional()])
    ai_priority = HiddenField("AI Priority", validators=[Optional()])
    ai_department = HiddenField("AI Department", validators=[Optional()])
    ai_approved = HiddenField("AI Approved", validators=[Optional()])
    submit = SubmitField("Submit Complaint")


class ProfileUpdateForm(FlaskForm):
    full_name = StringField(
        "Full Name",
        validators=[DataRequired(), Length(min=2, max=120)],
    )
    phone = StringField(
        "Phone Number",
        validators=[Optional(), Length(max=30)],
    )
    submit = SubmitField("Save Profile")
