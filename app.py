import os
from flask import Flask, render_template, request, jsonify, redirect, url_for
from models.database import db, Incident
from monitor import run_checks, start_monitor_thread

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///autoheal.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)

# Ensure DB tables exist
with app.app_context():
    db.create_all()

# Start background monitor thread
t = start_monitor_thread(app)

@app.route('/')
def index():
    incidents = Incident.query.order_by(Incident.timestamp.desc()).limit(20).all()
    return render_template('index.html', incidents=incidents)

@app.route('/api/status')
def api_status():
    # Return latest check results (dummy for now)
    return jsonify({
        'status': 'ok',
        'message': 'All checks passed (placeholder)'
    })

@app.route('/api/heal', methods=['POST'])
def api_heal():
    # Trigger Ansible heal playbook (placeholder implementation)
    result = os.system('ansible-playbook ansible/heal.yml')
    return jsonify({'result': result})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
