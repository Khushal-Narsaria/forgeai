// Typed client for the ForgeAI FastAPI backend. Every value the UI shows comes from here.
/* eslint-disable @typescript-eslint/no-explicit-any */

export type BuildStatus = "passed" | "needs review" | "failed" | "interrupted" | "running"

export interface Score {
  n: number
  passed: number
  pass_rate: number
  ci95: [number, number]
  answerable_correct: number | null
  grounded_rate: number | null
  mean_fact_recall: number | null
  refusal_accuracy: number | null
  over_refusals: number
  by_type: Record<string, string>
  disputed_tests?: number
  pass_rate_if_disputed_tests_are_wrong?: number | null
}

export interface BuildSummary {
  id: string
  agent: string
  brief: string
  created: string
  documents: number | null
  score: number | null
  passed: number | null
  n: number | null
  ci95: [number, number] | null
  iterations: number | null
  status: BuildStatus
  status_reason: string
  source: string
  tools: string[]
  has_agent: boolean
  edited: boolean
  disputed: number
}

export interface Stage {
  key: string
  label: string
  status: "pending" | "running" | "done" | "failed" | "skipped"
  detail: string
  started?: number
  ended?: number
}

export interface DocItem {
  name: string
  size: number
  ext: string
  status: "parsed" | "error"
  error?: string
  kind?: string
  words?: number
  pages?: number
  rows?: number | null
  columns?: string[] | null
  chunks?: number
  sha256?: string
  preview?: string
}

export interface LogEvent { t: string; stage: string; msg: string }

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init)
  if (!r.ok) {
    let msg = r.statusText
    try {
      const j = await r.json()
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail)
    } catch { /* not json */ }
    throw new ApiError(r.status, msg)
  }
  return r.json() as Promise<T>
}

const json = (method: string, body: unknown): RequestInit => ({
  method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
})

export const api = {
  health: () => req<{ model: string; judge_model: string; provider: string; base_url: string; model_server: boolean; active_jobs: number }>("/api/health"),
  overview: () => req<any>("/api/overview"),
  builds: () => req<BuildSummary[]>("/api/builds"),
  build: (id: string) => req<any>(`/api/builds/${encodeURIComponent(id)}`),
  evals: (id: string) => req<any>(`/api/builds/${encodeURIComponent(id)}/evals`),
  document: (id: string, name: string) => req<any>(`/api/builds/${encodeURIComponent(id)}/documents/${encodeURIComponent(name)}`),
  savePrompt: (id: string, system_prompt: string) => req<any>(`/api/builds/${encodeURIComponent(id)}/system_prompt`, json("PUT", { system_prompt })),
  restoreDefinition: (id: string) => req<any>(`/api/builds/${encodeURIComponent(id)}/restore_factory_definition`, { method: "POST" }),
  reevaluate: (id: string) => req<{ job: string }>(`/api/builds/${encodeURIComponent(id)}/reevaluate`, { method: "POST" }),
  exportUrl: (id: string) => `/api/builds/${encodeURIComponent(id)}/export`,
  fileUrl: (id: string, path: string) => `/api/builds/${encodeURIComponent(id)}/file/${path.split("/").map(encodeURIComponent).join("/")}`,
  demos: () => req<{ name: string; brief: string; files: string[] }[]>("/api/demos"),
  demoSession: (demo: string) => req<any>(`/api/uploads/demo/${encodeURIComponent(demo)}`, { method: "POST" }),
  createUpload: (files: File[]) => {
    const fd = new FormData()
    files.forEach((f) => fd.append("files", f))
    return req<any>("/api/uploads", { method: "POST", body: fd })
  },
  addFiles: (sid: string, files: File[]) => {
    const fd = new FormData()
    files.forEach((f) => fd.append("files", f))
    return req<any>(`/api/uploads/${sid}/files`, { method: "POST", body: fd })
  },
  removeFile: (sid: string, name: string) => req<any>(`/api/uploads/${sid}/files/${encodeURIComponent(name)}`, { method: "DELETE" }),
  session: (sid: string) => req<any>(`/api/uploads/${sid}`),
  precheck: (brief: string) => req<any>("/api/brief/precheck", json("POST", { brief })),
  startBuild: (body: { brief: string; upload_id: string; interactive: boolean; tournament: boolean; name: string }) =>
    req<{ job: string; build: string }>("/api/jobs", json("POST", body)),
  jobs: () => req<{ id: string; kind: string; build: string; status: string }[]>("/api/jobs"),
  job: (id: string, since = 0) => req<any>(`/api/jobs/${id}?since=${since}`),
  respond: (id: string, reply: unknown) => req<any>(`/api/jobs/${id}/respond`, json("POST", { reply })),
  tools: () => req<any[]>("/api/tools"),
  tryTool: (name: string, args: Record<string, unknown>, build?: string) => req<{ result: string; ms: number }>(`/api/tools/${name}/try`, json("POST", { args, build })),
  agents: () => req<any[]>("/api/agents"),
  agentDefinition: (key: string) => req<any>(`/api/agents/${encodeURIComponent(key)}/definition`),
  chat: (agent: string, question: string, history: { role: string; content: string }[]) => req<any>("/api/chat", json("POST", { agent, question, history })),
}
