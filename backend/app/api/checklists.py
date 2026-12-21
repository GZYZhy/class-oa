"""电子名单：内部协作登记，不向学生开放，也不接收附件或自助提交。"""
import io
import json
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Checklist, ChecklistMember, ChecklistColumn, ChecklistCell, ChecklistEvent, Student, User
from ..schemas.checklist import ChecklistInput, ChecklistCellsInput, ChecklistArchiveInput
from ..services.attendance_scope import target_scope
from ..services.log_service import display_name, log_operation, log_user_file_access
from .deps import committee_required, is_admin

router = APIRouter(prefix='/api/checklists', tags=['电子名单'])
STATUS_LABELS = {'pending': '未完成', 'done': '已完成', 'na': '不涉及'}


def _owner(sheet, user):
    return is_admin(user) or sheet.creator_no == user.student_no


def _can_write(sheet, user):
    return _owner(sheet, user) or user.student_no in json.loads(sheet.manager_nos)


def _load(db, sheet_id, user, owner=False, write=False):
    sheet = db.get(Checklist, sheet_id)
    if sheet is None:
        raise HTTPException(404, '电子名单不存在或无权访问')
    if write and not _can_write(sheet, user):
        raise HTTPException(403, '只有创建人、共同管理人或管理员可以登记')
    if owner and not _owner(sheet, user):
        raise HTTPException(403, '只有创建人或管理员可以调整名单、授权、归档或删除')
    return sheet


def _lock(db, sheet, revision=None, allow_archived=False):
    """先锁定名单，串行化结构、归档与写入；格子的版本另做条件更新。"""
    query = db.query(Checklist).filter(Checklist.id == sheet.id)
    if revision is not None:
        query = query.filter(Checklist.revision == revision)
    if not allow_archived:
        query = query.filter(Checklist.archived.is_(False))
    if query.update({Checklist.revision: Checklist.revision + 1, Checklist.updated_at: datetime.now()}, synchronize_session=False) != 1:
        db.rollback()
        raise HTTPException(409, '名单已更新、归档或删除，请刷新后重试')
    db.refresh(sheet)


def _event(db, sheet, user, action, detail):
    db.add(ChecklistEvent(checklist_id=sheet.id, operator_no=user.student_no,
                          operator_name=display_name(db, user), action=action, detail=detail))


def _audit(db, sheet, user, action, detail=''):
    _event(db, sheet, user, action, detail)
    log_operation(db, user, action='电子名单' + action, target=sheet.title, detail=detail)


def _validate(db, data):
    title = data.title.strip()
    if not title or any(not column.title.strip() for column in data.columns):
        raise HTTPException(400, '名单标题和事项名称不能为空')
    if len({c.title.strip() for c in data.columns}) != len(data.columns):
        raise HTTPException(400, '事项名称不能重复')
    if len(set(data.targets)) != len(data.targets):
        raise HTTPException(400, '人员不能重复')
    managers = list(dict.fromkeys(data.manager_nos))
    valid = {u.student_no for u in db.query(User).filter(User.student_no.in_(managers), User.role.in_(['committee', 'admin']), User.is_frozen.is_(False)).all()}
    if set(managers) != valid:
        raise HTTPException(400, '共同管理人必须是未冻结的班委或管理员')
    return title, managers


def _members(db, sheet_id):
    return db.query(ChecklistMember).filter_by(checklist_id=sheet_id).order_by(ChecklistMember.student_no, ChecklistMember.id).all()


def _columns(db, sheet_id):
    return db.query(ChecklistColumn).filter_by(checklist_id=sheet_id).order_by(ChecklistColumn.position).all()


def _detail(db, sheet, user):
    members, columns = _members(db, sheet.id), _columns(db, sheet.id)
    cells = db.query(ChecklistCell).filter_by(checklist_id=sheet.id).all()
    users = {u.student_no: u for u in db.query(User).filter(User.student_no.in_(json.loads(sheet.manager_nos))).all()}
    return {'id': sheet.id, 'title': sheet.title, 'description': sheet.description,
            'creator_no': sheet.creator_no, 'creator_name': sheet.creator_name,
            'manager_nos': json.loads(sheet.manager_nos),
            'managers': [{'student_no': no, 'name': display_name(db, users[no]) if no in users else no} for no in json.loads(sheet.manager_nos)],
            'scope_label': sheet.scope_label, 'archived': sheet.archived, 'revision': sheet.revision,
            'created_at': sheet.created_at, 'updated_at': sheet.updated_at, 'can_configure': _owner(sheet, user), 'can_write': _can_write(sheet, user),
            'members': [{'id': m.id, 'student_no': m.student_no, 'student_name': m.student_name} for m in members],
            'columns': [{'id': c.id, 'title': c.title, 'description': c.description, 'kind': c.kind} for c in columns],
            'cells': [{'id': c.id, 'member_id': c.member_id, 'column_id': c.column_id, 'status': c.status,
                       'note': c.note, 'text': c.text, 'version': c.version, 'updated_at': c.updated_at, 'updated_by': c.updated_by} for c in cells]}


def _sync_structure(db, sheet, data, user, initial=False):
    """保留仍在名单中的行列及状态；新增行列生成空格，移出仅删除当前记录，历史独立保留。"""
    old_members = {m.student_no: m for m in _members(db, sheet.id)}
    old_columns = {c.id: c for c in _columns(db, sheet.id)}
    requested_ids = [c.id for c in data.columns if c.id is not None]
    if len(requested_ids) != len(set(requested_ids)) or any(cid not in old_columns for cid in requested_ids):
        raise HTTPException(400, '事项不存在或重复，请刷新后重试')
    added_nos = set(data.targets) - set(old_members)
    students = {s.student_no: s for s in db.query(Student).filter(Student.student_no.in_(added_nos), Student.school_status == '正常').all()}
    if added_nos != set(students):
        raise HTTPException(400, '新增人员必须是当前正常在校学生，请重新选择')
    removed_members = [m for no, m in old_members.items() if no not in data.targets]
    removed_columns = [c for cid, c in old_columns.items() if cid not in requested_ids]
    for member in removed_members:
        db.query(ChecklistCell).filter_by(member_id=member.id).delete(synchronize_session=False)
        _event(db, sheet, user, '移出人员', f'{member.student_name}（{member.student_no}）已移出，原登记见修改历史')
        db.delete(member)
    for column in removed_columns:
        db.query(ChecklistCell).filter_by(column_id=column.id).delete(synchronize_session=False)
        _event(db, sheet, user, '移除事项', f'移除事项「{column.title}」，原登记见修改历史')
        db.delete(column)
    members = [m for no, m in old_members.items() if no in data.targets]
    for no in data.targets:
        if no not in old_members:
            member = ChecklistMember(checklist_id=sheet.id, student_no=no, student_name=students[no].name or no)
            db.add(member)
            members.append(member)
            if not initial:
                _event(db, sheet, user, '加入人员', f'{member.student_name}（{no}）加入，事项均为未完成')
    columns = []
    for position, item in enumerate(data.columns):
        column = old_columns.get(item.id)
        if column is None:
            column = ChecklistColumn(checklist_id=sheet.id, title=item.title.strip(), description=item.description.strip(), position=position)
            db.add(column)
            if not initial:
                _event(db, sheet, user, '新增事项', f'新增「{item.title.strip()}」，所有人员默认未完成')
        elif column.kind != item.kind:
            raise HTTPException(400, '已有事项不能直接切换类型，请新增事项后移除旧事项')
        elif column.title != item.title.strip() or column.description != item.description.strip():
            _event(db, sheet, user, '修改事项', f'「{column.title}」→「{item.title.strip()}」；要求：{column.description or "无"} → {item.description.strip() or "无"}')
        column.title, column.description, column.position, column.kind = item.title.strip(), item.description.strip(), position, item.kind
        columns.append(column)
    db.flush()
    existing = {(c.member_id, c.column_id) for c in db.query(ChecklistCell).filter_by(checklist_id=sheet.id).all()}
    for member in members:
        for column in columns:
            if (member.id, column.id) not in existing:
                db.add(ChecklistCell(checklist_id=sheet.id, member_id=member.id, column_id=column.id))
    if initial:
        sheet.scope_label = target_scope(db, data.targets)
    elif set(data.targets) != set(old_members):
        sheet.scope_label = f'{len(data.targets)}人'


@router.get('', summary='电子名单列表（班委只读，管理员及名单管理人可管理）')
def list_checklists(keyword: str = '', state: str = Query('all', pattern='^(all|active|archived)$'),
                    page: int = Query(1, ge=1), user: User = Depends(committee_required), db: Session = Depends(get_db)):
    query = db.query(Checklist)
    if keyword.strip():
        from ..services.list_filters import keyword_like
        query = query.filter(keyword_like(keyword, Checklist.title))
    if state != 'all':
        query = query.filter(Checklist.archived.is_(state == 'archived'))
    total = query.count()
    sheets = query.order_by(Checklist.updated_at.desc(), Checklist.id.desc()).offset((page - 1) * 20).limit(20).all()
    ids = [s.id for s in sheets]
    members = dict(db.query(ChecklistMember.checklist_id, func.count()).filter(ChecklistMember.checklist_id.in_(ids)).group_by(ChecklistMember.checklist_id).all())
    columns = dict(db.query(ChecklistColumn.checklist_id, func.count()).filter(ChecklistColumn.checklist_id.in_(ids)).group_by(ChecklistColumn.checklist_id).all())
    counts = {}
    for sid, status, count in db.query(ChecklistCell.checklist_id, ChecklistCell.status, func.count()).filter(ChecklistCell.checklist_id.in_(ids)).group_by(ChecklistCell.checklist_id, ChecklistCell.status).all():
        counts.setdefault(sid, {})[status] = count
    return {'total': total, 'items': [{'id': s.id, 'title': s.title, 'description': s.description,
            'creator_name': s.creator_name, 'scope_label': s.scope_label, 'archived': s.archived,
            'updated_at': s.updated_at, 'member_count': members.get(s.id, 0), 'column_count': columns.get(s.id, 0),
            'done': counts.get(s.id, {}).get('done', 0), 'pending': counts.get(s.id, {}).get('pending', 0)} for s in sheets]}


@router.post('', summary='新建电子名单（班委及以上）')
def create_checklist(data: ChecklistInput, user: User = Depends(committee_required), db: Session = Depends(get_db)):
    title, managers = _validate(db, data)
    if any(c.id is not None for c in data.columns):
        raise HTTPException(400, '新建名单不能包含已有事项编号')
    sheet = Checklist(title=title, description=data.description.strip(), creator_no=user.student_no,
                      creator_name=display_name(db, user), manager_nos=json.dumps(managers), scope_label='')
    db.add(sheet)
    db.flush()
    _sync_structure(db, sheet, data, user, initial=True)
    _audit(db, sheet, user, '创建', f'{len(data.targets)}人，{len(data.columns)}项；共同管理人：{"、".join(managers) or "无"}')
    db.commit()
    return _detail(db, sheet, user)


@router.get('/{sheet_id}', summary='电子名单详情（班委及以上）')
def get_checklist(sheet_id: int, user: User = Depends(committee_required), db: Session = Depends(get_db)):
    return _detail(db, _load(db, sheet_id, user), user)


@router.get('/{sheet_id}/status', summary='电子名单状态（归档名单监听重新开放）')
def get_checklist_status(sheet_id: int, user: User = Depends(committee_required), db: Session = Depends(get_db)):
    sheet = _load(db, sheet_id, user)
    return {'id': sheet.id, 'archived': sheet.archived, 'revision': sheet.revision}


@router.put('/{sheet_id}', summary='调整电子名单及共同管理人（创建人或管理员）')
def update_checklist(sheet_id: int, data: ChecklistInput, user: User = Depends(committee_required), db: Session = Depends(get_db)):
    sheet = _load(db, sheet_id, user, owner=True)
    if data.revision is None:
        raise HTTPException(400, '缺少名单版本，请刷新后重试')
    title, managers = _validate(db, data)
    _lock(db, sheet, data.revision)
    before = f'标题：{sheet.title}；说明：{sheet.description}；共同管理人：{sheet.manager_nos}；事项顺序：' + '、'.join(c.title for c in _columns(db, sheet.id))
    _sync_structure(db, sheet, data, user)
    sheet.title, sheet.description, sheet.manager_nos = title, data.description.strip(), json.dumps(managers)
    _audit(db, sheet, user, '调整设置', before + f' → 标题：{title}；说明：{sheet.description}；共同管理人：{sheet.manager_nos}；事项顺序：{"、".join(c.title.strip() for c in data.columns)}')
    db.commit()
    return _detail(db, sheet, user)


@router.patch('/{sheet_id}/cells', summary='登记单格或批量登记（名单管理人，版本冲突整批拒绝）')
def update_cells(sheet_id: int, data: ChecklistCellsInput, user: User = Depends(committee_required), db: Session = Depends(get_db)):
    sheet = _load(db, sheet_id, user, write=True)
    _lock(db, sheet)
    if not _can_write(sheet, user):
        raise HTTPException(403, '管理授权已撤回，当前只能查看')
    ids = [item.id for item in data.cells]
    if len(set(ids)) != len(ids):
        raise HTTPException(400, '不能重复修改同一个格子')
    cells = {c.id: c for c in db.query(ChecklistCell).filter(ChecklistCell.checklist_id == sheet.id, ChecklistCell.id.in_(ids)).all()}
    if set(ids) != set(cells):
        raise HTTPException(409, '人员或事项已调整，请刷新后重新登记')
    members = {m.id: m for m in _members(db, sheet.id)}
    columns = {c.id: c for c in _columns(db, sheet.id)}
    name, now = display_name(db, user), datetime.now()
    changed = 0
    for item in data.cells:
        cell = cells[item.id]
        if cell.version != item.version:
            db.rollback()
            raise HTTPException(409, '有人更新了选中的格子，本次登记未保存，请刷新确认后重试')
        note, text_value = item.note.strip(), item.text.strip()
        column = columns[cell.column_id]
        status = item.status
        if column.kind == 'text':
            status = 'done' if text_value else ('na' if item.status == 'na' else 'pending')
        elif text_value:
            raise HTTPException(400, '勾选事项不能填写文字内容')
        if cell.status == status and cell.note == note and cell.text == text_value:
            continue
        before_status, before_note, before_text = cell.status, cell.note, cell.text
        count = db.query(ChecklistCell).filter_by(id=cell.id, version=item.version).update({
            ChecklistCell.status: status, ChecklistCell.note: note, ChecklistCell.text: text_value, ChecklistCell.version: ChecklistCell.version + 1,
            ChecklistCell.updated_at: now, ChecklistCell.updated_by: name,
        }, synchronize_session=False)
        if count != 1:
            db.rollback()
            raise HTTPException(409, '有人更新了选中的格子，本次登记未保存，请刷新后重试')
        member, column = members[cell.member_id], columns[cell.column_id]
        detail = f'{member.student_name}（{member.student_no}）／{column.title}：{STATUS_LABELS[before_status]} → {STATUS_LABELS[status]}'
        if before_text != text_value:
            detail += f'；内容：{before_text or "空"} → {text_value or "空"}'
        if before_note != note:
            detail += f'；备注：{before_note or "无"} → {note or "无"}'
        if len(data.cells) > 1:
            detail += f'；同批登记 {len(data.cells)} 格'
        _event(db, sheet, user, '登记', detail)
        changed += 1
    log_operation(db, user, action='电子名单登记', target=sheet.title, detail=f'修改 {changed} 格')
    db.commit()
    # 条件更新后刷新身份映射，返回已确认的服务端状态。
    db.expire_all()
    return _detail(db, sheet, user)


@router.post('/{sheet_id}/archive', summary='归档或重新开放电子名单（创建人或管理员）')
def archive_checklist(sheet_id: int, data: ChecklistArchiveInput, user: User = Depends(committee_required), db: Session = Depends(get_db)):
    sheet = _load(db, sheet_id, user, owner=True)
    _lock(db, sheet, data.revision, allow_archived=True)
    sheet.archived = data.archived
    _audit(db, sheet, user, '归档' if data.archived else '重新开放')
    db.commit()
    return _detail(db, sheet, user)


@router.get('/{sheet_id}/history', summary='电子名单独立历史（班委及以上）')
def checklist_history(sheet_id: int, page: int = Query(1, ge=1), user: User = Depends(committee_required), db: Session = Depends(get_db)):
    _load(db, sheet_id, user)
    query = db.query(ChecklistEvent).filter_by(checklist_id=sheet_id)
    total = query.count()
    return {'total': total, 'items': query.order_by(ChecklistEvent.id.desc()).offset((page - 1) * 30).limit(30).all()}


@router.delete('/{sheet_id}', summary='永久删除电子名单及其登记历史（创建人或管理员）')
def delete_checklist(sheet_id: int, revision: int = Query(..., ge=1), user: User = Depends(committee_required), db: Session = Depends(get_db)):
    sheet = _load(db, sheet_id, user, owner=True)
    _lock(db, sheet, revision, allow_archived=True)
    log_operation(db, user, action='删除电子名单', target=sheet.title, detail='永久删除名单、登记及名单内历史，无回收站')
    for model in (ChecklistCell, ChecklistMember, ChecklistColumn, ChecklistEvent):
        db.query(model).filter_by(checklist_id=sheet_id).delete(synchronize_session=False)
    db.delete(sheet)
    db.commit()
    return {'message': '已永久删除'}


@router.get('/{sheet_id}/export', response_class=Response, summary='导出当前电子名单 Excel（班委及以上）')
def export_checklist(sheet_id: int, user: User = Depends(committee_required), db: Session = Depends(get_db)):
    sheet = _load(db, sheet_id, user)
    data = _detail(db, sheet, user)
    by_key = {(c['member_id'], c['column_id']): c for c in data['cells']}
    wb = Workbook()
    ws = wb.active
    ws.title = '电子名单'
    ws.append([sheet.title])
    ws.append(['说明', sheet.description])
    ws.append(['状态', '已归档' if sheet.archived else '使用中', '导出时间', datetime.now().strftime('%Y-%m-%d %H:%M:%S')])
    ws.append(['学号', '姓名'] + [c['title'] for c in data['columns']] + ['完成情况'])
    details = wb.create_sheet('登记明细')
    details.append(['学号', '姓名', '事项', '状态', '文字内容', '备注', '最后修改人', '最后修改时间'])
    for member in data['members']:
        cells = [by_key[(member['id'], col['id'])] for col in data['columns']]
        applicable = sum(c['status'] != 'na' for c in cells)
        done = sum(c['status'] == 'done' for c in cells)
        values = [(c['text'] if col['kind'] == 'text' and c['status'] == 'done' else STATUS_LABELS[c['status']]) + (f"（{c['note']}）" if c['note'] else '') for col, c in zip(data['columns'], cells)]
        ws.append([member['student_no'], member['student_name']] + values + [f'{done}/{applicable}' if applicable else '无需办理'])
        for column, cell in zip(data['columns'], cells):
            details.append([member['student_no'], member['student_name'], column['title'], STATUS_LABELS[cell['status']], cell['text'], cell['note'], cell['updated_by'], cell['updated_at'].strftime('%Y-%m-%d %H:%M:%S') if cell['updated_at'] else ''])
    for page, header in [(ws, 4), (details, 1)]:
        page.freeze_panes = f'C{header + 1}'
        page.auto_filter.ref = f'A{header}:{page.cell(page.max_row, page.max_column).coordinate}'
        for row in page:
            for cell in row:
                # 用户文本始终按文本写入，避免名称或备注被 Excel 当作公式。
                if isinstance(cell.value, str):
                    cell.data_type = 's'
                cell.alignment = Alignment(vertical='center', wrap_text=True)
                if cell.row == header:
                    cell.font = Font(bold=True)
                    cell.fill = PatternFill('solid', fgColor='E8EEF7')
        for col in page.columns:
            page.column_dimensions[col[0].column_letter].width = 22
    output = io.BytesIO()
    wb.save(output)
    log_user_file_access(db, user, source='checklist', file_id=sheet.id, file_title=sheet.title, action='download')
    db.commit()
    return Response(output.getvalue(), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', headers={
        'Content-Disposition': "attachment; filename*=utf-8''" + quote(sheet.title + '.xlsx', safe=''), 'Cache-Control': 'no-store'})
