"use client"

import { useEffect, useRef, useState } from "react"

export function ProjectNameDialog({ onCreate, onClose }: { onCreate: (name: string) => void; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const [name, setName] = useState("")

  useEffect(() => {
    const element = dialog.current
    if (!element) return
    element.showModal()
    input.current?.focus()
    return () => element.close()
  }, [])

  return (
    <dialog className="project-name-dialog" ref={dialog} aria-labelledby="new-project-title"
      onCancel={(event) => { event.preventDefault(); onClose() }}>
      <form onSubmit={(event) => { event.preventDefault(); if (name.trim()) onCreate(name.trim()) }}>
        <header><h2 id="new-project-title">新建工程</h2></header>
        <label htmlFor="new-project-name">工程名称</label>
        <input id="new-project-name" ref={input} value={name} onChange={(event) => setName(event.target.value)}
          placeholder="输入工程名称" maxLength={80} required />
        <footer>
          <button className="small-button" type="button" onClick={onClose}>取消</button>
          <button className="settings-done" type="submit" disabled={!name.trim()}>创建工程</button>
        </footer>
      </form>
    </dialog>
  )
}
