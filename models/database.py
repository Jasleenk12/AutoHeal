"""SQLite database models and query helpers for AutoHeal."""

import os
from flask_sqlalchemy import SQLAlchemy

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DB_PATH = os.path.join(BASE_DIR, "dashboard", "autoheal.db")

db = SQLAlchemy()


class Incident(db.Model):
    __tablename__ = "incidents"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    ts = db.Column(db.String(64), nullable=False)
    host = db.Column(db.String(128), nullable=False)
    service = db.Column(db.String(64), nullable=False)
    state = db.Column(db.String(64), nullable=False)
    action = db.Column(db.String(128), nullable=False)
    result = db.Column(db.String(64), nullable=False)
    verification = db.Column(db.String(32), nullable=False)
    duration_ms = db.Column(db.Integer, default=0)
    details = db.Column(db.Text, default="")

    def to_dict(self):
        return {
            "id": self.id,
            "ts": self.ts,
            "host": self.host,
            "service": self.service,
            "state": self.state,
            "action": self.action,
            "result": self.result,
            "verification": self.verification,
            "duration_ms": self.duration_ms or 0,
            "details": self.details or "",
        }
