import { cp, lstat, mkdir, mkdtemp, realpath, rename, rm, stat } from "node:fs/promises"
import path from "node:path"

type ArtifactKind = "plans" | "scenarios" | "scenario-runs"
type ArtifactExport = { exportPath?: string; exportWarning?: string }

const outputVariables = {
  plans: "AFSIM_PLAN_OUTPUT_DIR",
  scenarios: "AFSIM_SCENARIO_OUTPUT_DIR",
  "scenario-runs": "AFSIM_SCENARIO_OUTPUT_DIR",
} as const

/** Copy a completed workspace version to an operator-configured directory. */
export async function exportArtifact(kind: ArtifactKind, version: string): Promise<ArtifactExport> {
  const variable = outputVariables[kind]
  const configured = process.env[variable]?.trim()
  if (!configured) return {}

  try {
    const segments = version.split("/")
    const expectedPath = kind === "scenario-runs"
      ? segments.length === 7 && segments[3] === "scenarios" && segments[5] === "runs"
      : segments.length === 5 && segments[3] === kind
    if (!expectedPath || segments[0] !== "projects" ||
        !segments.every((segment) => /^[a-zA-Z0-9_-]+$/.test(segment))) {
      throw new Error("版本路径无效")
    }
    if (!path.isAbsolute(configured)) {
      throw new Error("请使用后端系统的绝对路径")
    }

    const workspace = await realpath(path.join(process.cwd(), "workspace"))
    const source = path.join(workspace, ...segments)
    if (await realpath(source) !== source) throw new Error("工作区版本路径包含符号链接")

    const root = await realpath(configured)
    if (!(await stat(root)).isDirectory()) throw new Error("导出位置必须是已有目录")
    if (root === workspace || root.startsWith(workspace + path.sep)) {
      throw new Error("请指定 B4 工作区之外的目录")
    }

    // Retain the workspace's owner/thread partition in the export tree.
    let parent = root
    for (const segment of segments.slice(0, -1)) {
      parent = path.join(parent, segment)
      await mkdir(parent).catch((error: NodeJS.ErrnoException) => {
        if (error.code !== "EEXIST") throw error
      })
      if (!(await lstat(parent)).isDirectory()) throw new Error("导出目录包含链接或非目录文件")
    }

    const target = path.join(parent, segments.at(-1)!)
    const staging = await mkdtemp(path.join(parent, ".export-"))
    try {
      const bundle = path.join(staging, "bundle")
      await cp(source, bundle, {
        recursive: true,
        filter: async (file) => {
          const entry = await lstat(file)
          if (!entry.isFile() && !entry.isDirectory()) throw new Error("版本包含链接或非普通文件")
          return true
        },
      })
      await rename(bundle, target)
    } finally {
      // Remove only the temporary directory owned by this export.
      await rm(staging, { recursive: true, force: true }).catch(() => {})
    }
    return { exportPath: target }
  } catch (error) {
    const detail = (error as NodeJS.ErrnoException).code
    const message = detail === "ENOENT" ? "目录不存在" :
      detail === "EACCES" || detail === "EPERM" ? "后端无权访问目录" :
      detail ? "文件复制失败" : error instanceof Error ? error.message : "文件复制失败"
    return { exportWarning: `${variable} 导出失败（${message}），工作区版本已保存` }
  }
}
