from typing import Optional, List
from pydantic import BaseModel, Field


class Student(BaseModel):
    roll_number: str = Field(..., description="Student identification or roll number")
    name: Optional[str] = Field(None, description="Full student name")
    image_name: Optional[str] = Field(None, description="Docker image repository and tag")
    docker_username: Optional[str] = Field(None, description="Docker Hub username or profile handle")


class RosterItem(BaseModel):
    roll_number: str
    name: Optional[str] = None
    image_name: Optional[str] = None
    docker_username: Optional[str] = None
    tag: Optional[str] = "latest"


class RosterUploadResponse(BaseModel):
    roster_id: str
    filename: str
    student_count: int
    students: List[Student]
    uploaded_at: str
