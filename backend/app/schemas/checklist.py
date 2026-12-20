from typing import Literal
from pydantic import BaseModel, Field


class ChecklistColumnInput(BaseModel):
    id: int | None = None
    title: str = Field(min_length=1, max_length=80)
    kind: Literal['check', 'text'] = 'check'
    description: str = Field(default='', max_length=300)


class ChecklistInput(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default='', max_length=2000)
    targets: list[str] = Field(min_length=1, max_length=500)
    columns: list[ChecklistColumnInput] = Field(min_length=1, max_length=20)
    manager_nos: list[str] = Field(default_factory=list, max_length=100)
    revision: int | None = None


class ChecklistCellInput(BaseModel):
    id: int
    version: int = Field(ge=1)
    status: Literal['pending', 'done', 'na']
    note: str = Field(default='', max_length=300)
    text: str = Field(default='', max_length=500)


class ChecklistCellsInput(BaseModel):
    cells: list[ChecklistCellInput] = Field(min_length=1, max_length=500)


class ChecklistArchiveInput(BaseModel):
    archived: bool
    revision: int = Field(ge=1)
