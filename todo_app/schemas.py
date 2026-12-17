"""Pydantic v2 schemas for the Paperline To-Do List API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Priority = Literal["low", "medium", "high", "urgent"]
TaskStatus = Literal["todo", "in_progress", "done"]
Recurrence = Literal["none", "daily", "weekly", "monthly"]


class SubtaskItem(BaseModel):
    id: int
    task_id: int
    title: str
    completed: bool


class SubtaskCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=300)


class TaskCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=300)
    description: str = ""
    priority: Priority = "medium"
    status: TaskStatus = "todo"
    category: str = "General"
    tags: list[str] | str = Field(default_factory=list)
    due_date: str | None = None
    reminder_at: str | None = None
    recurrence: Recurrence = "none"
    completed: bool = False
    subtasks: list[str | dict] = Field(default_factory=list)


class QuickTaskCreate(BaseModel):
    text: str = Field(..., min_length=1, max_length=400)
    default_category: str = "General"
    default_due_today: bool = False


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    completed: bool | None = None
    status: TaskStatus | None = None
    priority: Priority | None = None
    category: str | None = None
    tags: list[str] | str | None = None
    due_date: str | None = None
    reminder_at: str | None = None
    reminder_dismissed: bool | None = None
    recurrence: Recurrence | None = None
    position: float | None = None


class ReorderItem(BaseModel):
    id: int
    position: float
    status: TaskStatus | None = None


class ReorderRequest(BaseModel):
    items: list[ReorderItem]


class SnoozeRequest(BaseModel):
    minutes: int = Field(default=10, ge=1, le=1440)


class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    color: str = "#D94E2A"
