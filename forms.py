from flask_wtf import FlaskForm
from wtforms import BooleanField, DateField, EmailField, IntegerField, PasswordField, SelectField, StringField
from wtforms.validators import DataRequired, Email, EqualTo, InputRequired, Length, NumberRange

class LoginForm(FlaskForm):
    email = EmailField("Email", filters=[lambda value: value.strip().lower() if value else value],
                       validators=[DataRequired(), Email(message="Enter a valid email address."), Length(max=254)])
    password = PasswordField("Password", validators=[DataRequired(), Length(max=128)])

class RegistrationForm(LoginForm):
    name = StringField("Name", filters=[lambda value: value.strip() if value else value],
                       validators=[DataRequired(), Length(max=80)])
    password = PasswordField("Password", validators=[DataRequired(), Length(min=8, max=128)])
    confirm = PasswordField("Confirm password", validators=[DataRequired(), EqualTo("password", message="Passwords must match.")])

class WalkInForm(FlaskForm):
    guest_name = StringField("Guest name", filters=[lambda value: value.strip() if value else value],
                             validators=[DataRequired(), Length(max=80)])
    room_type = SelectField("Room type", validators=[DataRequired()])
    check_in = DateField("Check-in", validators=[InputRequired()])
    check_out = DateField("Check-out", validators=[InputRequired()])
    guests = IntegerField("Guests", default=1, validators=[InputRequired(), NumberRange(min=1, max=12)])

class CheckInForm(FlaskForm):
    verified = BooleanField("I checked the guest's ID in person", validators=[DataRequired()])
    deposit = IntegerField("Deposit received (¥, demo)", default=0,
                           validators=[InputRequired(), NumberRange(min=0, max=100000)])

class RoomMoveForm(FlaskForm):
    room_id = SelectField("New room", coerce=int, validators=[InputRequired()])
    reason = StringField("Reason for changing rooms", filters=[lambda value: value.strip() if value else value],
                         validators=[DataRequired(), Length(max=160)])

class StaffForm(FlaskForm):
    name = StringField("Staff name", filters=[lambda value: value.strip() if value else value],
                       validators=[DataRequired(), Length(max=80)])
    email = EmailField("Work email", filters=[lambda value: value.strip().lower() if value else value],
                       validators=[DataRequired(), Email(message="Enter a valid email address."), Length(max=254)])
    password = PasswordField("Initial password", validators=[DataRequired(), Length(min=15, max=128)])
    role = SelectField("Role", choices=[("receptionist", "Receptionist"), ("admin", "Administrator")],
                       validators=[DataRequired()])

class RateForm(FlaskForm):
    standard = IntegerField("Standard Double (¥ per night)", validators=[InputRequired(), NumberRange(min=1, max=100000)])
    deluxe = IntegerField("Deluxe Double (¥ per night)", validators=[InputRequired(), NumberRange(min=1, max=100000)])
    family = IntegerField("Family Room (¥ per night)", validators=[InputRequired(), NumberRange(min=1, max=100000)])

class RoomBlockForm(FlaskForm):
    start_date = DateField("First day out of service", validators=[InputRequired()])
    end_date = DateField("First day back in service", validators=[InputRequired()])
    reason = StringField("Maintenance reason", filters=[lambda value: value.strip() if value else value],
                         validators=[DataRequired(), Length(max=160)])
