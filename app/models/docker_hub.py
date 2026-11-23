from typing import Optional
from pydantic import BaseModel, Field


class DockerHubTagMetadata(BaseModel):
    namespace: str
    repository: str
    tag: str
    exists: bool = False
    digest: Optional[str] = None
    size_bytes: Optional[int] = None
    last_pushed: Optional[str] = None
    is_late: Optional[bool] = None
    lateness_minutes: Optional[float] = None
    error: Optional[str] = None
