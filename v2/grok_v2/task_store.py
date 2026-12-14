"""Isolated local JSON task store for V2."""

import json
import os
import tempfile
import threading
import uuid
from datetime import date, datetime, timezone
from pathlib import Path


class TaskStore:
    MAX_TASKS = 500
    MAX_TITLE_LENGTH = 160
    MAX_DESCRIPTION_LENGTH = 2000
    PRIORITIES = {"low", "medium", "high"}
    STATUSES = {"pending", "completed"}

    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.RLock()

    def _read(self):
        if not self.path.exists():
            return []
        with self.path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, list) or any(not isinstance(task, dict) for task in data):
            raise ValueError("Invalid task store format")
        return data

    def list_tasks(self):
        with self._lock:
            return list(reversed(self._read()))

    def add(self, title, description="", priority="medium", due_date=None):
        title = title.strip()
        description = description.strip()
        self._validate(title, description, priority, due_date)
        with self._lock:
            tasks = self._read()
            if len(tasks) >= self.MAX_TASKS:
                raise OverflowError("Task capacity reached")
            task = {
                "id": uuid.uuid4().hex,
                "title": title,
                "description": description,
                "priority": priority,
                "status": "pending",
                "due_date": due_date or None,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            tasks.append(task)
            self._write(tasks)
            return task

    def update(self, task_id, changes):
        allowed = {"title", "description", "priority", "status", "due_date"}
        if not isinstance(changes, dict) or not changes or set(changes) - allowed:
            raise ValueError("Invalid task update")
        with self._lock:
            tasks = self._read()
            for task in tasks:
                if task.get("id") != task_id:
                    continue
                updated = dict(task)
                updated.update(changes)
                title = updated.get("title")
                description = updated.get("description", "")
                priority = updated.get("priority")
                status = updated.get("status")
                due_date = updated.get("due_date")
                if not all(isinstance(value, str) for value in (title, description, priority, status)):
                    raise ValueError("Invalid task fields")
                if not isinstance(due_date, (str, type(None))):
                    raise ValueError("Invalid due date")
                if not isinstance(status, str) or status not in self.STATUSES:
                    raise ValueError("Invalid task status")
                self._validate(title, description, priority, due_date)
                updated["updated_at"] = datetime.now(timezone.utc).isoformat()
                task.update(updated)
                self._write(tasks)
                return task
        return None

    def delete(self, task_id):
        with self._lock:
            tasks = self._read()
            updated = [task for task in tasks if task.get("id") != task_id]
            if len(updated) == len(tasks):
                return False
            self._write(updated)
            return True

    @classmethod
    def _validate(cls, title, description, priority, due_date):
        if not title or len(title) > cls.MAX_TITLE_LENGTH:
            raise ValueError("Invalid task title")
        if len(description) > cls.MAX_DESCRIPTION_LENGTH:
            raise ValueError("Invalid task description")
        if not isinstance(priority, str) or priority not in cls.PRIORITIES:
            raise ValueError("Invalid task priority")
        if due_date:
            try:
                date.fromisoformat(due_date)
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid due date") from exc

    def _write(self, tasks):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            prefix=".tasks-", suffix=".tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(tasks, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
