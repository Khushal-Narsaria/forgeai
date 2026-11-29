export const pct = (x: number | null | undefined, digits = 0) =>
  x === null || x === undefined || Number.isNaN(x) ? "–" : `${(x * 100).toFixed(digits)}%`

export const size = (b: number | undefined) => {
  if (b === undefined) return "–"
  if (b < 1024) return `${b} B`
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`
  return `${(b / 1024 / 1024).toFixed(1)} MB`
}

export const when = (iso: string | number | undefined | null) => {
  if (!iso) return "–"
  const d = typeof iso === "number" ? new Date(iso * 1000) : new Date(iso)
  if (Number.isNaN(d.getTime())) return String(iso)
  return d.toLocaleString(undefined, { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })
}

export const ago = (epochSeconds: number) => {
  const s = Math.max(0, Date.now() / 1000 - epochSeconds)
  if (s < 60) return `${Math.floor(s)}s ago`
  if (s < 3600) return `${Math.floor(s / 60)}m ago`
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`
  return `${Math.floor(s / 86400)}d ago`
}

export const dur = (a?: number, b?: number) => {
  if (!a) return ""
  const s = Math.max(0, (b ?? Date.now() / 1000) - a)
  return s < 60 ? `${s.toFixed(s < 10 ? 1 : 0)}s` : `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`
}

export const CATEGORY_LABEL: Record<string, string> = {
  answerable: "Answerable", out_of_scope: "Out of scope", ambiguous: "Ambiguous", multi_doc: "Multi-document", tool: "Tool / arithmetic",
}

export const FAILURE_LABEL: Record<string, string> = {
  retrieval_miss: "Retrieval miss", prompt_defect: "Prompt defect", hallucination: "Hallucination", wrong_refusal: "Wrong refusal",
}

export const TOOL_LABEL: Record<string, string> = {
  csv_lookup: "CSV lookup", calculator: "Calculator", weather: "Public HTTP API (weather)", current_date: "Current date",
}
