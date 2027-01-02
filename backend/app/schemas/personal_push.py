"""管理员向个人空间下发文件的请求/响应结构。"""

from datetime import datetime

from pydantic import BaseModel


class PersonalPushResultItem(BaseModel):
    student_no: str
    name: str = ""
    success: bool
    error: str = ""


class PersonalPushRecord(BaseModel):
    id: int
    filename: str
    size: int
    target_dir: str
    created_by_no: str
    created_by_name: str = ""
    notified: bool
    success_count: int
    failure_count: int
    created_at: datetime
    download_url: str


class PersonalPushCreated(PersonalPushRecord):
    results: list[PersonalPushResultItem] = []
