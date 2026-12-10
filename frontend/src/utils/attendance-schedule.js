/** 日程返回本地墙上时间；用UTC做纯算术，避免浏览器时区影响跨日的前10分钟。 */
export function checkinDefaultsFromSchedule(event) {
  const wallTime = event.start_time.replace(' ', 'T')
  const instant = new Date(wallTime.endsWith('Z') ? wallTime : wallTime + 'Z')
  if (Number.isNaN(instant.getTime())) throw new Error('日程开始时间无效')
  const format = (date) => date.toISOString().slice(0, 16).replace('T', ' ')
  return { title: event.title, start_at: format(new Date(instant.getTime() - 10 * 60000)), end_at: format(instant), grace_minutes: 5, late_minutes: 5, targets: [...event.target_student_nos] }
}
export function scheduleReference(event) {
  return event ? { schedule_id: event.id, instance_date: event.instance_date } : null
}
