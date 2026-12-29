"use client"

import { useEffect, useRef, useState } from "react"
import type { ProjectEntry } from "../page"

export function DeleteProjectDialog({ project, onDelete, onClose }: {
  project: ProjectEntry
  onDelete: (project: ProjectEntry, deleteData: boolean) => Promise<void>
  onClose: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [deleteData, setDeleteData] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState("")
  useEffect(() => { const element = dialog.current; element?.showModal(); return () => element?.close() }, [])
  async function submit() {
    setPending(true); setError("")
    try { await onDelete(project, deleteData) }
    catch (error) { setError(error instanceof Error ? error.message : "删除失败，请重试") }
    finally { setPending(false) }
  }
  return <dialog ref={dialog} className="project-name-dialog delete-project-dialog" aria-labelledby="delete-project-title" onCancel={(e) => { e.preventDefault(); if (!pending) onClose() }}>
    <form onSubmit={(e) => { e.preventDefault(); void submit() }}>
      <header><h2 id="delete-project-title">删除工程</h2></header>
      <p>确定从列表中删除“{project.title}”吗？</p>
      <label className="delete-project-option"><input type="checkbox" checked={deleteData} disabled={pending} onChange={(e) => setDeleteData(e.target.checked)} /><span>同时删除工程数据（AFSIM 脚本、对话记录和规划数据）</span></label>
      <p className="delete-project-hint">{deleteData ? "勾选后将永久删除相关数据，此操作不可撤销。" : "不勾选时只从此浏览器的工程列表移除，数据会保留。"}</p>
      {error && <p role="alert" className="delete-project-error">{error}</p>}
      <footer><button type="button" className="small-button" disabled={pending} onClick={onClose}>取消</button><button type="submit" className="delete-project-confirm" disabled={pending}>{pending ? "删除中…" : "删除"}</button></footer>
    </form>
  </dialog>
}
