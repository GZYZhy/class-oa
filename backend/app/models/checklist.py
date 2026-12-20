"""电子名单：人员和事项快照、逐格状态及独立修改历史。"""
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text, UniqueConstraint

from ..database import Base


class Checklist(Base):
    __tablename__ = 'checklists'
    __table_args__ = {'sqlite_autoincrement': True}
    id = Column(Integer, primary_key=True)
    title = Column(String(120), nullable=False)
    description = Column(Text, nullable=False, default='')
    creator_no = Column(String(20), nullable=False, index=True)
    creator_name = Column(String(50), nullable=False)
    manager_nos = Column(Text, nullable=False, default='[]')
    scope_label = Column(String(30), nullable=False)
    archived = Column(Boolean, nullable=False, default=False)
    revision = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    updated_at = Column(DateTime, nullable=False, default=datetime.now)


class ChecklistMember(Base):
    __tablename__ = 'checklist_members'
    __table_args__ = {'sqlite_autoincrement': True}
    id = Column(Integer, primary_key=True)
    checklist_id = Column(Integer, nullable=False, index=True)
    student_no = Column(String(20), nullable=False)
    student_name = Column(String(50), nullable=False)


class ChecklistColumn(Base):
    __tablename__ = 'checklist_columns'
    __table_args__ = {'sqlite_autoincrement': True}
    id = Column(Integer, primary_key=True)
    checklist_id = Column(Integer, nullable=False, index=True)
    title = Column(String(80), nullable=False)
    description = Column(String(300), nullable=False, default='')
    kind = Column(String(10), nullable=False, default='check')
    position = Column(Integer, nullable=False)


class ChecklistCell(Base):
    __tablename__ = 'checklist_cells'
    __table_args__ = (UniqueConstraint('member_id', 'column_id', name='uq_checklist_cell'), {'sqlite_autoincrement': True})
    id = Column(Integer, primary_key=True)
    checklist_id = Column(Integer, nullable=False, index=True)
    member_id = Column(Integer, nullable=False, index=True)
    column_id = Column(Integer, nullable=False, index=True)
    status = Column(String(12), nullable=False, default='pending')
    note = Column(String(300), nullable=False, default='')
    text = Column(String(500), nullable=False, default='')
    version = Column(Integer, nullable=False, default=1)
    updated_at = Column(DateTime, nullable=True)
    updated_by = Column(String(50), nullable=False, default='')


class ChecklistEvent(Base):
    __tablename__ = 'checklist_events'
    id = Column(Integer, primary_key=True)
    checklist_id = Column(Integer, nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=datetime.now)
    operator_no = Column(String(20), nullable=False)
    operator_name = Column(String(50), nullable=False)
    action = Column(String(40), nullable=False)
    detail = Column(Text, nullable=False)
