/* eslint-disable @typescript-eslint/no-explicit-any */
import NumberFlow from "@number-flow/react"
import { useQuery } from "@tanstack/react-query"
import { AlertTriangle, Loader2, X } from "lucide-react"
import type { ReactNode } from "react"
import ReactMarkdown from "react-markdown"
import { useNavigate } from "react-router-dom"
import remarkGfm from "remark-gfm"
import { Drawer } from "vaul"

import { Button } from "@/components/ui/button"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { api, type BuildStatus, type BuildSummary } from "@/lib/api"
import { cn } from "@/lib/utils"

/* ------------------------------------------------------------------ status */
const TONE: Record<string, string> = {
  ok: "bg-ok/12 text-ok border-ok/30",
  warn: "bg-warn/12 text-warn border-warn/30",
  bad: "bg-bad/12 text-bad border-bad/30",
  info: "bg-info/12 text-info border-info/30",
  violet: "bg-violet/12 text-violet border-violet/30",
  muted: "bg-muted text-muted-foreground border-border",
}

export function Pill({ tone = "muted", children, dot, pulse, className, title }:
  { tone?: keyof typeof TONE; children: ReactNode; dot?: boolean; pulse?: boolean; className?: string; title?: string }) {
  return (
    <span title={title} className={cn("inline-flex h-5 items-center gap-1.5 whitespace-nowrap rounded-[5px] border px-1.5 text-[11.5px] font-medium", TONE[tone], className)}>
      {dot && <span className={cn("size-1.5 rounded-full bg-current", pulse && "animate-pulse")} />}
      {children}
    </span>
  )
}

const STATUS_TONE: Record<BuildStatus, keyof typeof TONE> = {
  passed: "ok", "needs review": "warn", failed: "bad", interrupted: "bad", running: "info",
}

export function StatusBadge({ status, reason }: { status: BuildStatus; reason?: string }) {
  const pill = <Pill tone={STATUS_TONE[status]} dot pulse={status === "running"}>{status}</Pill>
  if (!reason) return pill
  return (
    <Tooltip>
      <TooltipTrigger asChild><span>{pill}</span></TooltipTrigger>
      <TooltipContent className="max-w-xs">{reason}</TooltipContent>
    </Tooltip>
  )
}

export function SourceTag({ source }: { source: string }) {
  if (source?.startsWith("demo:")) return <Pill tone="violet" title="Built from a committed demo document set">DEMO · {source.slice(5).replace(" (unattended)", "")}</Pill>
  return <Pill>{source?.replace(" (unattended)", "") || "cli"}</Pill>
}

/* ------------------------------------------------------------------ stats */
export function Stat({ label, value, format = "int", hint, tone }:
  { label: string; value: number | null | undefined; format?: "int" | "pct" | "dec"; hint?: ReactNode; tone?: "ok" | "warn" | "bad" }) {
  const has = value !== null && value !== undefined && !Number.isNaN(value)
  return (
    <div className="min-w-0 border-r border-border px-4 py-3 last:border-r-0">
      <div className="truncate text-[11px] font-medium uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className={cn("mt-0.5 text-xl font-semibold tabular text-foreground", tone === "ok" && "text-ok", tone === "warn" && "text-warn", tone === "bad" && "text-bad")}>
        {has ? (
          <NumberFlow value={value as number}
            format={format === "pct" ? { style: "percent", maximumFractionDigits: 0 } : format === "dec" ? { maximumFractionDigits: 2 } : {}} />
        ) : "–"}
      </div>
      {hint && <div className="truncate text-[11px] text-muted-foreground">{hint}</div>}
    </div>
  )
}

export function StatStrip({ children }: { children: ReactNode }) {
  return <div className="grid grid-cols-2 overflow-hidden rounded-lg border border-border bg-card sm:grid-cols-[repeat(auto-fit,minmax(130px,1fr))]">{children}</div>
}

/* ------------------------------------------------------------------ layout */
export function PageHeader({ title, sub, children }: { title: string; sub?: ReactNode; children?: ReactNode }) {
  return (
    <header className="sticky top-0 z-20 flex min-h-14 flex-wrap items-center gap-3 border-b border-border bg-background/90 px-6 py-2.5 backdrop-blur">
      <div className="min-w-0">
        <h1 className="text-[15px] font-semibold leading-tight">{title}</h1>
        {sub && <div className="truncate text-xs text-muted-foreground">{sub}</div>}
      </div>
      <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2 sm:ml-auto">{children}</div>
    </header>
  )
}

export function Panel({ title, actions, children, className, flush }:
  { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; flush?: boolean }) {
  return (
    <section className={cn("min-w-0 rounded-lg border border-border bg-card", className)}>
      {(title || actions) && (
        <div className="flex min-h-10 items-center gap-2 border-b border-border px-4 py-2">
          <h2 className="text-[13px] font-semibold">{title}</h2>
          <div className="ml-auto flex items-center gap-2">{actions}</div>
        </div>
      )}
      <div className={flush ? "" : "p-4"}>{children}</div>
    </section>
  )
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-1.5 px-6 py-10 text-center">
      <div className="text-[13px] font-semibold text-foreground/80">{title}</div>
      {children && <div className="max-w-md text-xs text-muted-foreground">{children}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  )
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return <div className="flex items-center gap-2 px-6 py-10 text-xs text-muted-foreground"><Loader2 className="size-3.5 animate-spin" />{label}…</div>
}

export function ErrorNote({ error, retry }: { error: unknown; retry?: () => void }) {
  return (
    <div className="flex items-start gap-2 rounded-md border border-bad/30 bg-bad/10 px-3 py-2 text-[12.5px] text-bad">
      <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
      <div className="min-w-0 flex-1 break-words">{error instanceof Error ? error.message : String(error)}</div>
      {retry && <Button size="xs" variant="outline" onClick={retry}>Retry</Button>}
    </div>
  )
}

export function Note({ tone = "muted", children, className }: { tone?: "muted" | "warn" | "bad" | "info" | "ok"; children: ReactNode; className?: string }) {
  const t = { muted: "border-border bg-muted/50 text-muted-foreground", warn: "border-warn/30 bg-warn/10 text-warn", bad: "border-bad/30 bg-bad/10 text-bad",
    info: "border-info/30 bg-info/10 text-info", ok: "border-ok/30 bg-ok/10 text-ok" }[tone]
  return <div className={cn("rounded-md border px-3 py-2 text-[12.5px]", t, className)}>{children}</div>
}

export function KV({ rows }: { rows: [ReactNode, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[160px_minmax(0,1fr)] text-[12.5px]">
      {rows.map(([k, v], i) => (
        <div key={i} className="contents">
          <dt className="border-b border-border py-1.5 text-muted-foreground last-of-type:border-0">{k}</dt>
          <dd className="m-0 min-w-0 break-words border-b border-border py-1.5">{v}</dd>
        </div>
      ))}
    </dl>
  )
}

export function Markdown({ children }: { children: string }) {
  return <div className="prose-report text-[13px]"><ReactMarkdown remarkPlugins={[remarkGfm]}>{children}</ReactMarkdown></div>
}

export function Mono({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cn("font-mono text-[12px]", className)}>{children}</span>
}

export function CodeBlock({ children, className }: { children: string; className?: string }) {
  return <pre className={cn("m-0 max-h-[560px] overflow-auto whitespace-pre-wrap break-words bg-[oklch(0.13_0.012_255)] p-3 font-mono text-[12px] leading-relaxed text-foreground/85", className)}>{children}</pre>
}

/* ------------------------------------------------------------------ build picker */
export function useBuilds() {
  return useQuery({ queryKey: ["builds"], queryFn: api.builds, refetchInterval: 8000 })
}

export const SELECTED_KEY = "forge.selectedBuild"

export function pickDefault(builds: BuildSummary[] | undefined, wanted?: string) {
  const usable = (builds || []).filter((b) => b.has_agent && b.status !== "running")
  if (wanted && usable.some((b) => b.id === wanted)) return wanted
  const stored = localStorage.getItem(SELECTED_KEY)
  if (stored && usable.some((b) => b.id === stored)) return stored
  return usable[0]?.id
}

export function BuildPicker({ value, base }: { value?: string; base: string }) {
  const { data } = useBuilds()
  const nav = useNavigate()
  const usable = (data || []).filter((b) => b.has_agent && b.status !== "running")
  return (
    <Select value={value} onValueChange={(v) => { localStorage.setItem(SELECTED_KEY, v); nav(`${base}/${encodeURIComponent(v)}`) }}>
      <SelectTrigger size="sm" className="h-8 w-full min-w-0 max-w-[420px] sm:w-auto sm:min-w-[260px]"><SelectValue placeholder="Select a build" /></SelectTrigger>
      <SelectContent>
        {usable.map((b) => (
          <SelectItem key={b.id} value={b.id}>
            <span className="font-mono text-[12px]">{b.id}</span>
            <span className="ml-2 truncate text-muted-foreground">{b.agent}</span>
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

/* ------------------------------------------------------------------ side drawer (Vaul) */
export function SideDrawer({ open, onOpenChange, title, sub, children, actions }:
  { open: boolean; onOpenChange: (o: boolean) => void; title: ReactNode; sub?: ReactNode; children: ReactNode; actions?: ReactNode }) {
  return (
    <Drawer.Root open={open} onOpenChange={onOpenChange} direction="right">
      <Drawer.Portal>
        <Drawer.Overlay className="fixed inset-0 z-40 bg-black/50" />
        <Drawer.Content className="fixed inset-y-0 right-0 z-50 flex w-[min(680px,100vw)] flex-col border-l border-border bg-card outline-none">
          <div className="flex items-start gap-3 border-b border-border px-5 py-3">
            <div className="min-w-0">
              <Drawer.Title className="text-[14px] font-semibold">{title}</Drawer.Title>
              {sub && <Drawer.Description className="mt-0.5 text-xs text-muted-foreground">{sub}</Drawer.Description>}
            </div>
            <div className="ml-auto flex items-center gap-2">
              {actions}
              <Button size="icon-sm" variant="ghost" onClick={() => onOpenChange(false)} aria-label="Close"><X /></Button>
            </div>
          </div>
          <div className="min-h-0 flex-1 overflow-auto px-5 py-4" data-vaul-no-drag>{children}</div>
        </Drawer.Content>
      </Drawer.Portal>
    </Drawer.Root>
  )
}

export function Section({ title, children, className }: { title: string; children: ReactNode; className?: string }) {
  return (
    <div className={cn("space-y-1.5", className)}>
      <h3 className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">{title}</h3>
      {children}
    </div>
  )
}

export function Bar({ value, tone = "info" }: { value: number | null | undefined; tone?: "info" | "ok" | "warn" | "bad" }) {
  const c = { info: "bg-info", ok: "bg-ok", warn: "bg-warn", bad: "bg-bad" }[tone]
  return <div className="h-1.5 w-full overflow-hidden rounded bg-muted"><div className={cn("h-full rounded", c)} style={{ width: `${Math.round((value || 0) * 100)}%` }} /></div>
}

export type AnyObj = Record<string, any>
