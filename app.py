from flask import Flask, render_template, request, redirect, url_for, session, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
import os

app = Flask(__name__)

# ================= CONFIG =================
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///database.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.secret_key = os.environ.get('SECRET_KEY', 'dev_secret_key')

db = SQLAlchemy(app)

# ================= MODELS =================

class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(10), unique=True, nullable=False)
    teams = db.relationship('Team', backref='category', lazy=True)


class Team(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False)
    players = db.relationship('Player', backref='team', lazy=True)


class Player(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    position = db.Column(db.String(50))
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(10), nullable=False)  # admin or team
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'))


class Fixture(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False)
    home_team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False)
    away_team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False)
    home_score = db.Column(db.Integer)
    away_score = db.Column(db.Integer)
    played = db.Column(db.Boolean, default=False)

# ================= INITIAL SETUP =================

with app.app_context():
    db.create_all()

    # Create default categories
    for cat in ['U11', 'U14', 'U16']:
        if not Category.query.filter_by(name=cat).first():
            db.session.add(Category(name=cat))
    db.session.commit()

    # Create default admin
    if not User.query.filter_by(username='admin').first():
        admin = User(
            username='admin',
            password=generate_password_hash('admin123'),
            role='admin'
        )
        db.session.add(admin)
        db.session.commit()

# ================= HELPER FUNCTION =================

def calculate_standings(category_id):
    teams = Team.query.filter_by(category_id=category_id).all()
    table = []

    for team in teams:
        played = won = draw = lost = gf = ga = points = 0

        matches = Fixture.query.filter(
            ((Fixture.home_team_id == team.id) | (Fixture.away_team_id == team.id)) &
            (Fixture.category_id == category_id) &
            (Fixture.played == True)
        ).all()

        for m in matches:
            played += 1

            if m.home_team_id == team.id:
                gf += m.home_score
                ga += m.away_score
                if m.home_score > m.away_score:
                    won += 1; points += 3
                elif m.home_score == m.away_score:
                    draw += 1; points += 1
                else:
                    lost += 1
            else:
                gf += m.away_score
                ga += m.home_score
                if m.away_score > m.home_score:
                    won += 1; points += 3
                elif m.away_score == m.home_score:
                    draw += 1; points += 1
                else:
                    lost += 1

        gd = gf - ga

        table.append({
            "team": team.name,
            "played": played,
            "won": won,
            "draw": draw,
            "lost": lost,
            "gf": gf,
            "ga": ga,
            "gd": gd,
            "points": points
        })

    table = sorted(table, key=lambda x: (-x["points"], -x["gd"], -x["gf"]))

    for i, t in enumerate(table):
        t["position"] = i + 1

    return table

# ================= ROUTES =================

@app.route('/')
def home():
    return redirect(url_for('login'))

# -------- LOGIN --------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form['username']).first()

        if user and check_password_hash(user.password, request.form['password']):
            session['user_id'] = user.id
            session['role'] = user.role
            session['team_id'] = user.team_id
            return redirect(url_for('dashboard'))

        return "Invalid credentials"

    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# -------- DASHBOARD --------
@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    if session['role'] == 'admin':
        categories = Category.query.all()
        return render_template('admin_dashboard.html', categories=categories)
    else:
        team = Team.query.get(session['team_id'])
        return render_template('team_dashboard.html', team=team)

# -------- REGISTER TEAM (ADMIN) --------
@app.route('/register_team', methods=['GET', 'POST'])
def register_team():
    if 'user_id' not in session or session['role'] != 'admin':
        return "Access denied"

    if request.method == 'POST':
        team_name = request.form['team_name']
        category_id = int(request.form['category'])

        if Team.query.filter_by(name=team_name).first():
            return "Team name already exists"

        team = Team(name=team_name, category_id=category_id)
        db.session.add(team)
        db.session.commit()

        manager = User(
            username=request.form['username'],
            password=generate_password_hash(request.form['password']),
            role='team',
            team_id=team.id
        )
        db.session.add(manager)
        db.session.commit()

        return redirect(url_for('dashboard'))

    categories = Category.query.all()
    return render_template('register_team.html', categories=categories)

# -------- ADD PLAYER --------
@app.route('/add_player', methods=['GET', 'POST'])
def add_player():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    if session['role'] == 'admin':
        teams = Team.query.all()
    else:
        teams = Team.query.filter_by(id=session['team_id']).all()

    if request.method == 'POST':
        team_id = int(request.form['team_id'])

        if session['role'] == 'team' and team_id != session['team_id']:
            return "Not allowed"

        player = Player(
            name=request.form['player_name'],
            position=request.form['position'],
            team_id=team_id
        )
        db.session.add(player)
        db.session.commit()

        return redirect(url_for('dashboard'))

    return render_template('add_player.html', teams=teams)

# -------- CREATE FIXTURE (ADMIN) --------
@app.route('/create_fixture', methods=['GET', 'POST'])
def create_fixture():
    if 'user_id' not in session or session['role'] != 'admin':
        return "Access denied"

    if request.method == 'POST':
        category_id = int(request.form['category'])
        home_team_id = int(request.form['home_team'])
        away_team_id = int(request.form['away_team'])

        if home_team_id == away_team_id:
            return "A team cannot play itself"

        home_team = Team.query.get(home_team_id)
        away_team = Team.query.get(away_team_id)

        if home_team.category_id != away_team.category_id:
            return "Teams must be in the same category"

        fixture = Fixture(
            category_id=category_id,
            home_team_id=home_team_id,
            away_team_id=away_team_id
        )

        db.session.add(fixture)
        db.session.commit()

        return redirect(url_for('dashboard'))

    categories = Category.query.all()
    teams = Team.query.all()
    return render_template('create_fixture.html', categories=categories, teams=teams)

# -------- UPDATE RESULT --------
@app.route('/api/update_result/<int:fixture_id>', methods=['POST'])
def update_result(fixture_id):
    fixture = Fixture.query.get(fixture_id)

    if not fixture:
        return jsonify({'status': 'error'})

    if session.get('role') == 'team':
        if fixture.home_team_id != session['team_id'] and fixture.away_team_id != session['team_id']:
            return jsonify({'status': 'denied'})

    data = request.json

    fixture.home_score = int(data['home_score'])
    fixture.away_score = int(data['away_score'])
    fixture.played = True

    db.session.commit()

    return jsonify({'status': 'success'})

# -------- STANDINGS API --------
@app.route('/api/standings/<int:category_id>')
def api_standings(category_id):
    table = calculate_standings(category_id)
    return jsonify(table)

# ================= RUN =================
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)