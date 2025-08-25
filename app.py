from flask import (
    Flask, render_template, redirect, url_for, request, flash, abort, session
)
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, login_user, logout_user, current_user, login_required, UserMixin
)
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date

app = Flask(__name__)
app.config['SECRET_KEY'] = 'replace-with-a-secure-random-secret'  # change in prod
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///fitness.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message_category = 'info'


# --------------------
# Models
# --------------------
class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(150), nullable=False, unique=True)
    password_hash = db.Column(db.String(256), nullable=False)
    workouts = db.relationship('Workout', backref='owner', lazy=True)

    def set_password(self, password: str):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


class Workout(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False, default=date.today)
    workout_type = db.Column(db.String(100), nullable=False)
    duration_hours = db.Column(db.Float, nullable=True)  # e.g., 1.5 hours
    steps = db.Column(db.Integer, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)


# --------------------
# Login loader
# --------------------
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# --------------------
# Routes
# --------------------
@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))


# Register
@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm = request.form.get('confirm', '')

        if not name or not email or not password:
            flash('Please fill all required fields.', 'danger')
            return render_template('register.html')

        if password != confirm:
            flash('Passwords do not match.', 'danger')
            return render_template('register.html')

        if len(password) < 8:
            flash('Password must be at least 8 characters.', 'danger')
            return render_template('register.html')

        if User.query.filter_by(email=email).first():
            flash('Email already registered. Please login.', 'warning')
            return redirect(url_for('login'))

        user = User(name=name, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash('Registration successful — please log in.', 'success')
        return redirect(url_for('login'))

    return render_template('register.html')


# Login
@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        user = User.query.filter_by(email=email).first()
        if user and user.check_password(password):
            login_user(user)
            flash(f'Welcome back, {user.name}!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('dashboard'))
        flash('Invalid email or password.', 'danger')

    return render_template('login.html')


# Logout
@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Logged out successfully.', 'info')
    return redirect(url_for('login'))


# Dashboard (protected)
@app.route('/dashboard')
@login_required
def dashboard():
    # Basic summary
    total = Workout.query.filter_by(user_id=current_user.id).count()
    last = Workout.query.filter_by(user_id=current_user.id).order_by(Workout.date.desc()).first()
    # Optionally compute total steps (nullable)
    total_steps = db.session.query(db.func.sum(Workout.steps)).filter_by(user_id=current_user.id).scalar() or 0
    last_workout_type = session.get('last_workout_type')
    return render_template('dashboard.html',
                           total=total,
                           last=last,
                           total_steps=total_steps,
                           last_workout_type=last_workout_type)


# History (protected)
@app.route('/history')
@login_required
def history():
    workouts = Workout.query.filter_by(user_id=current_user.id).order_by(Workout.date.desc(), Workout.created_at.desc()).all()
    return render_template('history.html', workouts=workouts)


# Create workout (remember last workout_type in session)
@app.route('/workouts/create', methods=['GET', 'POST'])
@login_required
def create_workout():
    if request.method == 'POST':
        date_str = request.form.get('date', '').strip()
        workout_type = request.form.get('workout_type', '').strip()
        duration = request.form.get('duration_hours', '').strip()
        steps = request.form.get('steps', '').strip()
        notes = request.form.get('notes', '').strip()

        if not workout_type:
            flash('Workout type is required.', 'danger')
            return render_template('workout_form.html', action='Create', last_workout_type=session.get('last_workout_type'))

        # parse date
        w_date = date.today()
        if date_str:
            try:
                w_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            except ValueError:
                flash('Invalid date format. Use YYYY-MM-DD.', 'danger')
                return render_template('workout_form.html', action='Create', last_workout_type=session.get('last_workout_type'))

        # parse numeric fields
        dur = None
        if duration:
            try:
                dur = float(duration)
                if dur < 0:
                    raise ValueError
            except ValueError:
                flash('Duration must be a positive number (hours).', 'danger')
                return render_template('workout_form.html', action='Create', last_workout_type=session.get('last_workout_type'))

        stps = None
        if steps:
            try:
                stps = int(steps)
                if stps < 0:
                    raise ValueError
            except ValueError:
                flash('Steps must be a positive integer.', 'danger')
                return render_template('workout_form.html', action='Create', last_workout_type=session.get('last_workout_type'))

        workout = Workout(
            date=w_date,
            workout_type=workout_type,
            duration_hours=dur,
            steps=stps,
            notes=notes,
            owner=current_user
        )
        db.session.add(workout)
        db.session.commit()

        # remember last workout type in session
        session['last_workout_type'] = workout_type

        flash('Workout logged successfully.', 'success')
        return redirect(url_for('history'))

    # GET -> prefill workout_type from session if present
    return render_template('workout_form.html', action='Create', last_workout_type=session.get('last_workout_type'))


# Delete workout (protected)
@app.route('/workouts/<int:workout_id>/delete', methods=['POST'])
@login_required
def delete_workout(workout_id):
    w = Workout.query.get_or_404(workout_id)
    if w.user_id != current_user.id:
        abort(403)
    db.session.delete(w)
    db.session.commit()
    flash('Workout deleted.', 'success')
    return redirect(url_for('history'))


# Profile update (requires current password)
@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        current_pw = request.form.get('current_password', '')
        new_pw = request.form.get('new_password', '')
        confirm_pw = request.form.get('confirm_password', '')

        # verify current password before allowing changes
        if not current_user.check_password(current_pw):
            flash('Current password is incorrect. Changes not saved.', 'danger')
            return render_template('profile.html')

        # update name/email (basic)
        if name:
            current_user.name = name
        if email:
            # avoid duplicate email
            existing = User.query.filter(User.email == email, User.id != current_user.id).first()
            if existing:
                flash('Email already in use by another account.', 'danger')
                return render_template('profile.html')
            current_user.email = email

        # change password if new one provided
        if new_pw:
            if new_pw != confirm_pw:
                flash('New passwords do not match.', 'danger')
                return render_template('profile.html')
            if len(new_pw) < 8:
                flash('New password must be at least 8 characters.', 'danger')
                return render_template('profile.html')
            current_user.set_password(new_pw)

        db.session.commit()
        flash('Profile updated successfully.', 'success')
        return redirect(url_for('dashboard'))

    return render_template('profile.html')


# --------------------
# Helper to initialize DB
# --------------------
def init_db():
    db.create_all()


if __name__ == '__main__':
    with app.app_context():
        init_db()
    app.run(debug=True)
