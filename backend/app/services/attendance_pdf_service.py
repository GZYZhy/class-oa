"""管理员专用考勤签字记录：当前状态、签字图快照、版本校验与双栏 PDF。"""
import hashlib
import io
import math
from datetime import datetime, time
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

from fastapi import HTTPException
from fastapi.responses import Response
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak

from ..models import AttendanceRecord, AttendanceItem, Checkin, CheckinTarget, LeaveRequest, Student
from ..utils.pdf_kit import _font, _title_font, material_canvasmaker
from ..utils.pdf_download import watermark_pdf_bytes
from .checkin_service import finalize_due, closing_time
from .student_photo_service import sign_photo_path
from .material_check_service import (
    material_version_and_code, remember_material_snapshot, load_material_snapshot,
)
from .ballot_pdf_service import check_code_matches
from .pdf_watermark_service import make_watermark_token
from .log_service import log_user_file_access

KIND_ATTENDANCE_SHEET = 'attendance_sheet'
KIND_CHECKIN_SHEET = 'checkin_sheet'
ATTENDANCE_SHEET_KINDS = frozenset({KIND_ATTENDANCE_SHEET, KIND_CHECKIN_SHEET})
SHEET_SOURCES = {KIND_ATTENDANCE_SHEET: 'att', KIND_CHECKIN_SHEET: 'chk'}
STATUS_NAMES = {'present': '到', 'late': '迟到', 'leave': '请假', 'absent': '无应答'}


def load_sheet(db, kind, record_id):
    """结算后以考勤明细为准；未结束签到按当前已签事实生成快照，不提前结算。"""
    finalize_due(db)
    model = AttendanceRecord if kind == KIND_ATTENDANCE_SHEET else Checkin
    record = db.get(model, record_id)
    if record is None:
        raise HTTPException(404, '对应考勤或签到记录不存在')
    if kind == KIND_ATTENDANCE_SHEET:
        moment = record.called_at or datetime.combine(record.call_date, time.min)
        title = record.remark or record.scope or '点名'
        rows = db.query(AttendanceItem).filter_by(record_id=record.id).order_by(AttendanceItem.student_no).all()
        states = [(r.student_no, r.student_name, r.status) for r in rows]
        anchor = record.called_at
        activity_day = moment.date()
    else:
        moment = closing_time(record)
        activity_day = record.end_at.date()
        title = record.title or '签到'
        targets = db.query(CheckinTarget).filter_by(checkin_id=record.id).order_by(CheckinTarget.student_no).all()
        final = dict(db.query(AttendanceItem.student_no, AttendanceItem.status).filter_by(record_id=record.attendance_record_id).all()) if record.attendance_record_id else {}
        states = [(t.student_no, t.student_name, final.get(t.student_no) or ((t.attendance_status or 'present') if t.signed_at else 'absent')) for t in targets]
        anchor = record.created_at
    if not states:
        raise HTTPException(400, '本场没有可导出的考勤明细')
    numbers = [r[0] for r in states]
    students = {s.student_no: s for s in db.query(Student).filter(Student.student_no.in_(numbers)).all()}
    leaves = db.query(LeaveRequest).filter(
        LeaveRequest.student_no.in_(numbers), LeaveRequest.status == 'approved',
        LeaveRequest.start_at <= moment, LeaveRequest.end_at >= moment,
    ).order_by(LeaveRequest.id.desc()).all()
    leave_types = {}
    for leave in leaves:
        leave_types.setdefault(leave.student_no, leave.leave_type or '请假')
    paths, items = {}, []
    for no, name, status in states:
        # 未结束签到也按本场参考时刻识别请假；已结算状态和人工修正优先。
        if kind == KIND_CHECKIN_SHEET and not record.attendance_record_id and status == 'absent' and no in leave_types:
            status = 'leave'
        mark, digest = '', ''
        if status == 'absent':
            mark = '-'
        elif status == 'leave':
            mark = f'（{leave_types.get(no, "请假")}）'
        else:
            path = sign_photo_path(students[no]) if no in students else None
            if path and path.is_file():
                paths[no] = path
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
        items.append({'student_no': no, 'student_name': name or '', 'status': status,
                      'mark': mark, 'sign_digest': digest})
    snapshot = {'schema': 1, 'title': title.strip(), 'activity_date': activity_day.isoformat(),
                'items': items}
    return {'kind': kind, 'record': record, 'anchor': anchor, 'snapshot': snapshot, 'paths': paths}


def _signature(path, width=69, height=22):
    if not path:
        return ''
    try:
        w, h = ImageReader(str(path)).getSize()
        ratio = min(width / w, height / h)
        image = Image(str(path), width=w * ratio, height=h * ratio)
        image.hAlign = 'CENTER'
        return image
    except Exception:
        return ''


def render_sheet(snapshot, paths, code):
    """按每页先左后右编号，长名单分页；沿用请假审批表的校验码和多页页脚。"""
    font, title_font = _font(), _title_font()
    width = A4[0] - 72
    title_style = ParagraphStyle('attendance-title', fontName=title_font, fontSize=20, leading=28, alignment=TA_CENTER)
    body = ParagraphStyle('attendance-cell', fontName=font, fontSize=11, leading=15, alignment=TA_CENTER)
    text = ParagraphStyle('attendance-date', parent=body, fontSize=13, leading=20, alignment=TA_LEFT)
    summary_title = ParagraphStyle('attendance-summary-title', fontName=title_font, fontSize=16, leading=22, alignment=TA_LEFT)
    heading = Paragraph(escape(snapshot['title']) + '签到记录', title_style)
    _, title_height = heading.wrap(width, 1000)
    items, story = snapshot['items'], []
    # 长姓名、较长假别允许换行，行高同步扩展，防止文字压到表格边线。
    row_height = 26
    for item in items:
        for value, cell_width in [(item['student_no'], 98), (item['student_name'], 54), (item['mark'], width / 2 - 180)]:
            _, height = Paragraph(escape(value), body).wrap(cell_width - 6, 1000)
            row_height = max(row_height, height + 6)
    per_column = min(22, max(1, int((A4[1] - 84 - title_height - 12 - 20 - 16 - 26 - 24 - 18) / row_height)))
    def cell(item, number):
        if item is None:
            return ['', '', '', '']
        return [str(number), Paragraph(escape(item['student_no']), body),
                Paragraph(escape(item['student_name']), body),
                Paragraph(escape(item['mark']), body) if item['mark'] else _signature(paths.get(item['student_no']))]
    for start in range(0, len(items), per_column * 2):
        if start:
            story.append(PageBreak())
        chunk = items[start:start + per_column * 2]
        half = math.ceil(len(chunk) / 2)
        rows = [['序号', '学号', '姓名', '签到'] * 2]
        for index in range(half):
            left = cell(chunk[index], start + index + 1)
            j = half + index
            rows.append(left + cell(chunk[j] if j < len(chunk) else None, start + j + 1))
        half_width = width / 2
        table = Table(rows, colWidths=[28, 98, 54, half_width - 180] * 2, rowHeights=[26] + [row_height] * half)
        table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), font), ('FONTSIZE', (0, 0), (-1, -1), 11),
            ('GRID', (0, 0), (-1, -1), .7, colors.black),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 3), ('RIGHTPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ]))
        story += [Paragraph(escape(snapshot['title']) + '签到记录', title_style), Spacer(1, 12),
                  Paragraph('时间：' + snapshot['activity_date'], text), Spacer(1, 16), table]
    # 尾部出勤统计：实到含迟到，出勤率按实到/应到；备注留空供手写
    expected = len(items)
    attended = sum(1 for item in items if item.get('status') in ('present', 'late'))
    leave = sum(1 for item in items if item.get('status') == 'leave')
    rate = f'{attended / expected * 100:.1f}%' if expected else '—'
    summary = Table(
        [['应到人数', '实到人数', '请假人数', '出勤率', '备注'],
         [str(expected), str(attended), str(leave), rate, '']],
        colWidths=[width / 5] * 5, rowHeights=[30, 32],
    )
    summary.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), font), ('FONTSIZE', (0, 0), (-1, -1), 11),
        ('GRID', (0, 0), (-1, -1), .7, colors.black),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 3), ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))
    story += [Spacer(1, 22), Paragraph('出勤情况统计', summary_title), Spacer(1, 10), summary]
    output = io.BytesIO()
    SimpleDocTemplate(output, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=36).build(story, canvasmaker=material_canvasmaker(code))
    return output.getvalue()


def sheet_response(db, kind, record_id, user, download=False, ip=''):
    info = load_sheet(db, kind, record_id)
    version, code = material_version_and_code(kind, record_id, info['anchor'], info['snapshot'])
    content = render_sheet(info['snapshot'], info['paths'], code)
    remember_material_snapshot(db, kind, record_id, version, info['snapshot'])
    token = make_watermark_token(record_id, user.student_no, source=SHEET_SOURCES[kind])
    content = watermark_pdf_bytes(content, token)
    log_user_file_access(db, user, source=kind, file_id=record_id,
                         file_title=info['snapshot']['title'] + '签到记录', action='download' if download else 'view', ip=ip)
    db.commit()
    filename = info['snapshot']['title'] + '_签到记录.pdf'
    return Response(content=content, media_type='application/pdf', headers={
        'Content-Disposition': ('attachment' if download else 'inline') + "; filename*=utf-8''" + quote(filename, safe=''),
        'Content-Length': str(len(content)), 'Cache-Control': 'no-store',
    })


def sheet_changes(old, current):
    if not old:
        return []
    changes = []
    for field, label in [('title', '活动标题'), ('activity_date', '考勤日期')]:
        if old.get(field) != current.get(field):
            changes.append(label + '有更新')
    before = {row['student_no']: row for row in old.get('items', [])}
    after = {row['student_no']: row for row in current['items']}
    for no in dict.fromkeys([*before, *after]):
        a, b = before.get(no), after.get(no)
        name = (b or a)['student_name'] or no
        if not a or not b:
            changes.append(name + ('已加入本场范围' if b else '已移出本场范围'))
        else:
            if a['status'] != b['status'] or a.get('mark') != b.get('mark'):
                changes.append(f"{name}：{STATUS_NAMES.get(a['status'], a['status'])} → {STATUS_NAMES.get(b['status'], b['status'])}")
            if a['student_name'] != b['student_name']:
                changes.append(name + '的姓名有更新')
            if a.get('sign_digest') != b.get('sign_digest'):
                changes.append(name + '的签字图有更新')
    return changes


def resolve_sheet_code(db, parsed):
    kind, record_id, version, _ = parsed
    info = load_sheet(db, kind, record_id)
    if not check_code_matches(parsed, info['anchor']):
        raise HTTPException(404, '校验码无效')
    current_version, current_code = material_version_and_code(kind, record_id, info['anchor'], info['snapshot'])
    old = load_material_snapshot(db, kind, record_id, version)
    if old is None and version != current_version:
        raise HTTPException(404, '对应材料版本记录不存在')
    return {**info, 'version': version, 'current_version': current_version, 'current_code': current_code,
            'changes': sheet_changes(old, info['snapshot'])}


def sheet_lookup_payload(info, code):
    return {'kind': info['kind'], 'label': '考勤签到记录', 'pdf_label': '签到记录',
            'code': code.strip().upper(), 'current_code': info['current_code'],
            'record_id': info['record'].id, 'title': info['snapshot']['title'],
            'status': 'generated', 'status_label': '已生成', 'outdated': info['version'] != info['current_version'],
            'changes': info['changes'], 'pdf_available': True,
            'activity_date': info['snapshot']['activity_date']}
