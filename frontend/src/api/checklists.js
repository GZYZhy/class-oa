import request from '@/utils/request'
export const listChecklists = (params) =>
  request({ url: '/checklists', params })
export const getChecklist = (id) => request({ url: `/checklists/${id}` })
export const getChecklistStatus = (id) => request({ url: `/checklists/${id}/status` })
export const createChecklist = (data) =>
  request({ url: '/checklists', method: 'post', data })
export const configureChecklist = (id, data) =>
  request({ url: `/checklists/${id}`, method: 'put', data })
export const registerChecklist = (id, cells) =>
  request({ url: `/checklists/${id}/cells`, method: 'patch', data: { cells } })
export const archiveChecklist = (id, data) =>
  request({ url: `/checklists/${id}/archive`, method: 'post', data })
export const deleteChecklist = (id, revision) =>
  request({ url: `/checklists/${id}`, method: 'delete', params: { revision } })
export const checklistHistory = (id, page) =>
  request({ url: `/checklists/${id}/history`, params: { page } })
