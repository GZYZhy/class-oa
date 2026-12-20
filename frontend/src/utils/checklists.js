export const CHECKLIST_STATES = {
  pending: '未完成',
  done: '已完成',
  na: '不涉及',
}

export function checklistProgress(cells) {
  const applicable = cells.filter((cell) => cell.status !== 'na')
  const done = applicable.filter((cell) => cell.status === 'done').length
  return {
    done,
    total: applicable.length,
    pending: applicable.length - done,
    label: applicable.length ? `${done}/${applicable.length}` : '无需办理',
  }
}

/** 同名必须使用学号，不能因粘贴一个姓名同时选中多人。 */
export function checklistStudents(text, roster) {
  const values = new Set(),
    unknown = []
  for (const line of text
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean)) {
    const no = line.match(/\d{6,}/)?.[0]
    const matches = no
      ? roster.filter((s) => s.student_no === no)
      : roster.filter((s) => s.name === line)
    if (matches.length !== 1)
      unknown.push(matches.length > 1 ? `${line}（同名，请用学号）` : line)
    else values.add(matches[0].student_no)
  }
  return { values: [...values], unknown }
}
