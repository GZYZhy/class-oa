"""电子名单：权限、快照、逐格版本冲突、结构调整、历史与导出。"""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

from openpyxl import load_workbook
from test_certificate_api import cp, ADMIN, CM, APPLICANT, CLASSMATE, as_student


def create(cp, client=None, **overrides):
    response = (client or cp.b.client).post('/api/checklists', json={
        'title': '评奖材料收取', 'description': '核对原件后打钩',
        'targets': [ADMIN, CM, APPLICANT, CLASSMATE],
        'columns': [{'title': '申请表'}, {'title': '成绩单', 'description': '盖章原件'}],
        'manager_nos': [CM], **overrides,
    })
    assert response.status_code == 200, response.text
    return response.json()


def cell(sheet, member=0, column=0):
    return next(c for c in sheet['cells'] if c['member_id'] == sheet['members'][member]['id'] and c['column_id'] == sheet['columns'][column]['id'])


def register(client, sheet, cells):
    return client.patch(f"/api/checklists/{sheet['id']}/cells", json={'cells': cells})


def update(c, status='done', note=''):
    return {k: c[k] for k in ('id', 'version')} | {'status': status, 'note': note}


def settings(sheet, **overrides):
    return {'title': sheet['title'], 'description': sheet['description'],
            'targets': [m['student_no'] for m in sheet['members']], 'columns': sheet['columns'],
            'manager_nos': sheet['manager_nos'], 'revision': sheet['revision'], **overrides}


def test_permissions_and_grants(cp):
    sheet = create(cp, client=cp.cm, manager_nos=[])
    sid = sheet['id']
    assert cp.applicant.post('/api/checklists', json={}).status_code == 403
    for client in (cp.applicant, cp.classmate):
        for path in ('', '/history', '/export'):
            assert client.get(f'/api/checklists/{sid}' + path).status_code == 403
    # 另一个班委也不能因角色相同而查看别人的名单。
    cp.b.client.put(f'/api/admin/users/{CLASSMATE}/role', json={'role': 'committee'})
    cp.classmate = as_student(cp.b, CLASSMATE)
    assert cp.classmate.get('/api/checklists').json()['total'] == 1
    readonly = cp.classmate.get(f'/api/checklists/{sid}').json()
    assert not readonly['can_write']
    assert register(cp.classmate, readonly, [update(cell(readonly))]).status_code == 403
    changed = cp.cm.put(f'/api/checklists/{sid}', json=settings(sheet, manager_nos=[CLASSMATE])).json()
    assert cp.classmate.get(f'/api/checklists/{sid}').status_code == 200
    assert register(cp.classmate, changed, [update(cell(changed))]).status_code == 200
    current = cp.cm.get(f'/api/checklists/{sid}').json()
    assert cp.classmate.put(f'/api/checklists/{sid}', json=settings(current)).status_code == 403
    assert cp.classmate.post(f'/api/checklists/{sid}/archive', json={'archived': True, 'revision': current['revision']}).status_code == 403
    assert cp.classmate.delete(f'/api/checklists/{sid}', params={'revision': current['revision']}).status_code == 403
    changed = cp.cm.put(f'/api/checklists/{sid}', json=settings(current, manager_nos=[])).json()
    assert cp.classmate.get(f'/api/checklists/{sid}/export').status_code == 200
    assert register(cp.classmate, changed, [update(cell(changed))]).status_code == 403
    # 管理员无需被授权；创建人失去班委角色后也不能继续管理。
    assert cp.b.client.get(f'/api/checklists/{sid}').status_code == 200
    cp.b.client.put(f'/api/admin/users/{CM}/role', json={'role': 'student'})
    assert cp.cm.get(f'/api/checklists/{sid}').status_code in (401, 403)


def test_conflicts_and_atomic_bulk(cp):
    sheet = create(cp)
    first, second = cell(sheet), cell(sheet, 1)
    one = register(cp.cm, sheet, [update(first)])
    assert one.status_code == 200, one.text
    assert register(cp.b.client, sheet, [update(first, 'pending')]).status_code == 409
    # 先更新另一个格子、后遇上冲突，整批应回滚。
    r = register(cp.b.client, sheet, [update(second), update(first)])
    assert r.status_code == 409
    current = cp.b.client.get(f"/api/checklists/{sheet['id']}").json()
    assert cell(current, 1)['status'] == 'pending'
    assert cell(current)['status'] == 'done'
    assert register(cp.b.client, sheet, [update(first), update(first)]).status_code == 400
    history = cp.b.client.get(f"/api/checklists/{sheet['id']}/history").json()
    assert len([e for e in history['items'] if e['action'] == '登记']) == 1
    # 不同格子使用独立版本，不因另一个格子的变化而冲突。
    assert register(cp.b.client, sheet, [update(second, 'na')]).status_code == 200


def test_simultaneous_same_cell_has_one_winner(cp):
    sheet = create(cp)
    target = cell(sheet)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda client: register(client, sheet, [update(target)]), [cp.b.client, cp.cm]))
    assert sorted(r.status_code for r in responses) == [200, 409]


def test_structure_and_member_snapshots(cp):
    sheet = create(cp)
    sheet = register(cp.cm, sheet, [update(cell(sheet), note='收到两份')]).json()
    cp.b.run('UPDATE students SET name=? WHERE student_no=?', '改名后', ADMIN)
    unchanged = cp.b.client.get(f"/api/checklists/{sheet['id']}").json()
    assert unchanged['members'][0]['student_name'] == '甲'
    assert unchanged['scope_label'] == sheet['scope_label']
    data = settings(sheet, title='报送材料收取', columns=[sheet['columns'][1], {**sheet['columns'][0], 'title': '申请表原件'}, {'title': '承诺书'}], targets=[ADMIN, CM, APPLICANT])
    response = cp.b.client.put(f"/api/checklists/{sheet['id']}", json=data)
    assert response.status_code == 200, response.text
    changed = response.json()
    assert changed['scope_label'] == '3人' and len(changed['cells']) == 9
    assert cell(changed, 0, 1)['status'] == 'done' and cell(changed, 0, 1)['note'] == '收到两份'
    assert all(c['status'] == 'pending' for c in changed['cells'] if c['column_id'] == changed['columns'][2]['id'])
    assert cp.b.client.put(f"/api/checklists/{sheet['id']}", json=data).status_code == 409
    # 再加入被移出的人是新行，不恢复旧登记。
    response = cp.b.client.put(f"/api/checklists/{sheet['id']}", json=settings(changed, targets=[ADMIN, CM, APPLICANT, CLASSMATE]))
    assert response.status_code == 200, response.text
    assert all(cell(response.json(), 3, col)['status'] == 'pending' for col in range(3))
    history = cp.b.client.get(f"/api/checklists/{sheet['id']}/history").json()['items']
    assert any(e['action'] == '移出人员' for e in history)
    assert any('收到两份' in e['detail'] for e in history)


def test_archive_history_survives_system_log_clear_and_delete(cp):
    sheet = create(cp)
    current = register(cp.cm, sheet, [update(cell(sheet), note='缺少签名，待补')]).json()
    sid = sheet['id']
    archived = cp.b.client.post(f'/api/checklists/{sid}/archive', json={'archived': True, 'revision': current['revision']}).json()
    assert archived['archived']
    assert cp.cm.get(f'/api/checklists/{sid}/status').json() == {'id': sid, 'archived': True, 'revision': archived['revision']}
    assert register(cp.cm, archived, [update(cell(archived), 'pending')]).status_code == 409
    assert cp.b.client.put(f'/api/checklists/{sid}', json=settings(archived)).status_code == 409
    assert cp.cm.get(f'/api/checklists/{sid}/export').status_code == 200
    cp.b.client.delete('/api/admin/logs')
    history = cp.cm.get(f'/api/checklists/{sid}/history').json()
    assert any('缺少签名' in e['detail'] for e in history['items'])
    opened = cp.b.client.post(f'/api/checklists/{sid}/archive', json={'archived': False, 'revision': archived['revision']}).json()
    assert not opened['archived']
    assert cp.cm.get(f'/api/checklists/{sid}/status').json()['archived'] is False
    assert cp.b.client.delete(f'/api/checklists/{sid}', params={'revision': opened['revision']}).status_code == 200
    for table in ('checklists', 'checklist_cells', 'checklist_members', 'checklist_columns', 'checklist_events'):
        assert cp.b.rows(f'SELECT count(*) FROM {table}')[0][0] == 0
    assert cp.cm.get(f'/api/checklists/{sid}').status_code == 404


def test_excel_status_notes_text_and_statistics(cp):
    sheet = create(cp, title='=报送材料', columns=[{'title': '=申请表'}, {'title': '成绩单'}])
    result = register(cp.cm, sheet, [update(cell(sheet), note='=1+1'), update(cell(sheet,0,1),'na')])
    assert result.status_code == 200, result.text
    response = cp.cm.get(f"/api/checklists/{sheet['id']}/export")
    assert response.status_code == 200
    wb = load_workbook(BytesIO(response.content))
    assert wb['电子名单']['A1'].value == '=报送材料' and wb['电子名单']['A1'].data_type == 's'
    assert list(wb['电子名单'].values)[4] == (ADMIN, '甲', '已完成（=1+1）', '不涉及', '1/1')
    assert wb['登记明细']['F2'].value == '=1+1' and wb['登记明细']['F2'].data_type == 's'
    row = cp.b.client.get('/api/checklists').json()['items'][0]
    assert row['done'] == 1 and row['pending'] == 6
    assert cp.b.client.get('/api/checklists', params={'keyword':'报送'}).json()['total'] == 1
    assert cp.b.client.get('/api/checklists', params={'keyword':'不存在'}).json()['total'] == 0


def test_validation_and_bad_structure_rollback(cp):
    assert cp.b.client.post('/api/checklists', json={'title':' ', 'targets':[ADMIN], 'columns':[{'title':'表'}]}).status_code == 400
    assert cp.b.client.post('/api/checklists', json={'title':'测试', 'targets':[ADMIN], 'columns':[{'title':'表'}, {'title':'表'}]}).status_code == 400
    assert cp.b.client.post('/api/checklists', json={'title':'测试', 'targets':['不存在'], 'columns':[{'title':'表'}]}).status_code == 400
    assert cp.b.rows('SELECT count(*) FROM checklists')[0][0] == 0
    sheet = create(cp)
    r = cp.b.client.put(f"/api/checklists/{sheet['id']}", json=settings(sheet, title='不应保存', columns=[{'id':99999,'title':'不存在'}]))
    assert r.status_code == 400
    current = cp.b.client.get(f"/api/checklists/{sheet['id']}").json()
    assert current['title'] == sheet['title'] and current['revision'] == sheet['revision']


def test_text_columns_completion_notes_and_type_validation(cp):
    sheet = create(cp, columns=[{'title':'快递单号','kind':'text'},{'title':'申请表','kind':'check'}])
    first=cell(sheet)
    r=register(cp.cm, sheet, [update(first, 'pending', '已核实') | {'text':'  SF123456  '}])
    assert r.status_code == 200, r.text
    current=r.json()
    assert cell(current)['text']=='SF123456' and cell(current)['status']=='done'
    response=cp.cm.get(f"/api/checklists/{sheet['id']}/export")
    wb=load_workbook(BytesIO(response.content))
    assert list(wb['电子名单'].values)[4][2]=='SF123456（已核实）'
    cleared=register(cp.cm,current,[update(cell(current),'done')|{'text':'   '}]).json()
    assert cell(cleared)['status']=='pending' and cell(cleared)['text']==''
    na=register(cp.cm,cleared,[update(cell(cleared),'na')]).json()
    assert cell(na)['status']=='na'
    assert register(cp.cm,na,[update(cell(na,0,1))|{'text':'不能写在勾选事项'}]).status_code==400
    bad=cp.b.client.put(f"/api/checklists/{sheet['id']}",json=settings(na,columns=[{**na['columns'][0],'kind':'check'},na['columns'][1]]))
    assert bad.status_code==400
    history=cp.cm.get(f"/api/checklists/{sheet['id']}/history").json()['items']
    assert any('SF123456' in e['detail'] for e in history)
