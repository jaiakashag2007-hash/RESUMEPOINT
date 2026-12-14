
import os
import sqlite3
from datetime import datetime

from flask import Flask, render_template, request, redirect, url_for
from recovery_engine import calculate_recovery

app = Flask(__name__)
app.secret_key = "resumepoint-secret-key"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, "resumepoint.db")


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def show_error(title, code, message, status):
    return render_template(
        "error.html",
        error_title=title,
        error_code=code,
        error_message=message
    ), status


def create_tables():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            subject TEXT,
            deadline TEXT,
            priority TEXT,
            status TEXT DEFAULT 'Pending'
        )
    """)

    columns = {
        row["name"]
        for row in cursor.execute(
            "PRAGMA table_info(tasks)"
        ).fetchall()
    }

    if "status" not in columns:
        cursor.execute("""
            ALTER TABLE tasks
            ADD COLUMN status TEXT DEFAULT 'Pending'
        """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS checkpoints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            what_completed TEXT NOT NULL,
            where_stopped TEXT NOT NULL,
            next_action TEXT NOT NULL,
            complexity TEXT NOT NULL,
            recall_confidence TEXT NOT NULL,
            interruption_minutes INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()


def render_dashboard(
    task_form_error=None,
    task_error=None,
    checkpoint_error=None,
    recovery_id=None
):
    conn = get_db()

    tasks = conn.execute("""
        SELECT * FROM tasks ORDER BY id DESC
    """).fetchall()

    recovery = None
    checkpoint_data = None

    if recovery_id is not None:
        try:
            recovery_id = int(recovery_id)

            if recovery_id < 1:
                conn.close()
                return show_error(
                    "Invalid Recovery Request",
                    "400",
                    "Please open a valid study recovery result.",
                    400
                )

        except (ValueError, TypeError):
            conn.close()
            return show_error(
                "Invalid Recovery Request",
                "400",
                "The recovery reference must be a valid number.",
                400
            )

        checkpoint_data = conn.execute("""
            SELECT checkpoints.*, tasks.title
            FROM checkpoints
            JOIN tasks ON checkpoints.task_id = tasks.id
            WHERE checkpoints.id = ?
        """, (recovery_id,)).fetchone()

        if checkpoint_data is None:
            conn.close()
            return show_error(
                "Checkpoint Not Found",
                "404",
                "The requested study checkpoint does not exist.",
                404
            )

        recovery = calculate_recovery(
            checkpoint_data["interruption_minutes"],
            checkpoint_data["complexity"],
            checkpoint_data["recall_confidence"]
        )

    conn.close()

    return render_template(
        "dashboard.html",
        tasks=tasks,
        recovery=recovery,
        checkpoint=checkpoint_data,
        task_form_error=task_form_error,
        task_error=task_error,
        checkpoint_error=checkpoint_error
    )


@app.route("/")
def index():
    recovery_id = request.args.get("recovery_id")

    return render_dashboard(recovery_id=recovery_id)


@app.route("/add_task", methods=["POST"])
def add_task():
    title = request.form.get("title", "").strip()
    subject = request.form.get("subject", "").strip()
    deadline = request.form.get("deadline", "").strip()
    priority = request.form.get("priority", "Low")

    if not title:
        return render_dashboard(
            task_form_error="Task title is required."
        )

    if len(title) > 150:
        return render_dashboard(
            task_form_error="Task title must not exceed 150 characters."
        )

    if len(subject) > 100:
        return render_dashboard(
            task_form_error="Subject must not exceed 100 characters."
        )

    if priority not in ["Low", "Medium", "High"]:
        return render_dashboard(
            task_form_error="Please select a valid task priority."
        )

    if deadline:
        try:
            datetime.strptime(deadline, "%Y-%m-%d")
        except ValueError:
            return render_dashboard(
                task_form_error="Please enter a valid deadline."
            )

    conn = get_db()

    conn.execute("""
        INSERT INTO tasks (title, subject, deadline, priority)
        VALUES (?, ?, ?, ?)
    """, (title, subject, deadline, priority))

    conn.commit()
    conn.close()

    return redirect(url_for("index") + "#tasks")


@app.route("/complete_task/<int:task_id>")
def complete_task(task_id):
    conn = get_db()

    task = conn.execute(
        "SELECT id FROM tasks WHERE id = ?",
        (task_id,)
    ).fetchone()

    if task is None:
        conn.close()
        return render_dashboard(
            task_error="The task you are trying to complete does not exist."
        )

    conn.execute(
        "UPDATE tasks SET status = 'Completed' WHERE id = ?",
        (task_id,)
    )

    conn.commit()
    conn.close()

    return redirect(url_for("index") + "#tasks-list")


@app.route("/delete_task/<int:task_id>")
def delete_task(task_id):
    conn = get_db()

    task = conn.execute(
        "SELECT id FROM tasks WHERE id = ?",
        (task_id,)
    ).fetchone()

    if task is None:
        conn.close()
        return render_dashboard(
            task_error="The task you are trying to delete does not exist."
        )

    conn.execute(
        "DELETE FROM checkpoints WHERE task_id = ?",
        (task_id,)
    )

    conn.execute(
        "DELETE FROM tasks WHERE id = ?",
        (task_id,)
    )

    conn.commit()
    conn.close()

    return redirect(url_for("index") + "#tasks-list")


@app.route("/save_checkpoint", methods=["POST"])
def save_checkpoint():
    task_id = request.form.get("task_id", "").strip()
    what_completed = request.form.get(
        "what_completed", ""
    ).strip()
    where_stopped = request.form.get(
        "where_stopped", ""
    ).strip()
    next_action = request.form.get(
        "next_action", ""
    ).strip()
    complexity = request.form.get("complexity", "").strip()
    recall_confidence = request.form.get(
        "recall_confidence", ""
    ).strip()
    interruption_value = request.form.get(
        "interruption_minutes", ""
    ).strip()

    if not all([
        task_id,
        what_completed,
        where_stopped,
        next_action,
        complexity,
        recall_confidence,
        interruption_value
    ]):
        return render_dashboard(
            checkpoint_error="Please complete all Study Checkpoint fields."
        )

    try:
        task_id = int(task_id)

        if task_id < 1:
            raise ValueError

    except ValueError:
        return render_dashboard(
            checkpoint_error="Please select a valid study task."
        )

    try:
        interruption_minutes = int(interruption_value)

        if interruption_minutes < 1 or interruption_minutes > 1440:
            raise ValueError

    except ValueError:
        return render_dashboard(
            checkpoint_error=(
                "Interruption duration must be between 1 and 1440 minutes."
            )
        )

    if complexity not in ["low", "medium", "high"]:
        return render_dashboard(
            checkpoint_error="Please select a valid task complexity."
        )

    if recall_confidence not in ["low", "medium", "high"]:
        return render_dashboard(
            checkpoint_error="Please select a valid recall confidence level."
        )

    if (
        len(what_completed) > 1000
        or len(where_stopped) > 1000
        or len(next_action) > 1000
    ):
        return render_dashboard(
            checkpoint_error=(
                "Each checkpoint description must not exceed 1000 characters."
            )
        )

    conn = get_db()

    task = conn.execute("""
        SELECT id, status
        FROM tasks
        WHERE id = ?
    """, (task_id,)).fetchone()

    if task is None:
        conn.close()
        return render_dashboard(
            checkpoint_error="Selected task does not exist. Please choose another task."
        )

    if task["status"] == "Completed":
        conn.close()
        return render_dashboard(
            checkpoint_error="This task is already completed. Select a pending task."
        )

    cursor = conn.execute("""
        INSERT INTO checkpoints (
            task_id,
            what_completed,
            where_stopped,
            next_action,
            complexity,
            recall_confidence,
            interruption_minutes
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        task_id,
        what_completed,
        where_stopped,
        next_action,
        complexity,
        recall_confidence,
        interruption_minutes
    ))

    checkpoint_id = cursor.lastrowid

    conn.commit()
    conn.close()

    return redirect(
        url_for("index", recovery_id=checkpoint_id) + "#recovery"
    )


@app.errorhandler(404)
def page_not_found(error):
    return show_error(
        "Page Not Found",
        "404",
        "The page you are looking for does not exist.",
        404
    )


@app.errorhandler(500)
def internal_server_error(error):
    app.logger.exception("An internal server error occurred")

    return show_error(
        "Something Went Wrong",
        "500",
        "An unexpected error occurred. Please return to the dashboard and try again.",
        500
    )


if __name__ == "__main__":
    create_tables()
    app.run(debug=False)
