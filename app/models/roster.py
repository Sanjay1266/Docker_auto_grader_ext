from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class Student(BaseModel):
    roll_number: str = Field(..., description="Student identification or roll number")
    name: Optional[str] = Field(None, description="Full student name")
    image_name: Optional[str] = Field(None, description="Docker image repository and tag")
    docker_username: Optional[str] = Field(None, description="Docker Hub username or profile handle")
    extra_columns: Dict[str, Any] = Field(default_factory=dict, description="All raw columns preserved from the uploaded Excel row")


class RosterItem(BaseModel):
    roll_number: str
    name: Optional[str] = None
    image_name: Optional[str] = None
    docker_username: Optional[str] = None
    tag: Optional[str] = "latest"
    extra_columns: Dict[str, Any] = Field(default_factory=dict)


class RosterUploadResponse(BaseModel):
    roster_id: str
    filename: str
    student_count: int
    columns: List[str] = Field(default_factory=list, description="All column headers read from the uploaded Excel")
    column_mapping: Dict[str, Optional[str]] = Field(default_factory=dict, description="Auto-detected mapping of Excel columns to grader fields")
    students: List[Student]
    uploaded_at: str
