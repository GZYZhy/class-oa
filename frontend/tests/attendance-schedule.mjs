import assert from 'node:assert/strict'
import { checkinDefaultsFromSchedule, scheduleReference } from '../src/utils/attendance-schedule.js'
for (const [at, before] of [
  ['2030-01-08T18:00:00', '2030-01-08 17:50'],
  ['2030-01-08T00:05:00', '2030-01-07 23:55'],
  ['2030-01-01T00:00:00', '2029-12-31 23:50']
]) {
  const event = { id: 8, instance_date: at.slice(0,10), title: '晚自习', start_time: at, target_student_nos: ['1','2'] }
  const result = checkinDefaultsFromSchedule(event)
  assert.equal(result.title, event.title)
  assert.equal(result.start_at, before)
  assert.equal(result.end_at, at.slice(0,16).replace('T',' '))
  assert.equal(result.grace_minutes, 5)
  assert.equal(result.late_minutes, 5)
  assert.deepEqual(result.targets, ['1','2'])
  result.targets.push('3')
  assert.deepEqual(event.target_student_nos, ['1','2'])
  assert.deepEqual(scheduleReference(event), { schedule_id: 8, instance_date: at.slice(0,10) })
}
assert.equal(scheduleReference(null), null)
assert.throws(() => checkinDefaultsFromSchedule({start_time:'无效日期'}))
console.log('日程关联默认值检查通过：标题、范围、5分钟时段与跨日跨年边界')
