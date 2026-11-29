import { useQuery } from "@tanstack/react-query"
import { Activity, Beaker, Boxes, FlaskConical, GitBranch, History, LayoutDashboard, MessagesSquare, Plus, Search, SlidersHorizontal, Wrench } from "lucide-react"
import { useEffect, useState } from "react"
import { NavLink, Outlet, useNavigate } from "react-router-dom"

import { useBuilds } from "@/components/forge"
import { Command, CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList, CommandShortcut } from "@/components/ui/command"
import { api } from "@/lib/api"
import { pct } from "@/lib/format"
import { cn } from "@/lib/utils"

export const ACTIVE_JOB_KEY = "forge.activeJob"

const NAV = [
  { group: "Factory", items: [
    { to: "/overview", label: "Factory Overview", icon: LayoutDashboard },
    { to: "/new", label: "New Agent Build", icon: Plus, live: true },
    { to: "/builds", label: "Build History", icon: History },
  ] },
  { group: "Quality", items: [
    { to: "/evals", label: "Evaluation Lab", icon: FlaskConical },
    { to: "/trace", label: "Optimization Trace", icon: GitBranch },
  ] },
  { group: "Agents", items: [
    { to: "/config", label: "Agent Configurations", icon: SlidersHorizontal },
    { to: "/playground", label: "Agent Playground", icon: MessagesSquare },
    { to: "/tools", label: "Tool Registry", icon: Wrench },
  ] },
]

export function useActiveJob() {
  const { data: jobs } = useQuery({ queryKey: ["jobs"], queryFn: api.jobs, refetchInterval: 4000 })
  return (jobs || []).find((j) => j.kind === "build" && j.status === "running")
}

export function Shell() {
  const [open, setOpen] = useState(false)
  const { data: health } = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 15000 })
  const running = useActiveJob()

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.key === "k" || e.key === "K") && (e.metaKey || e.ctrlKey)) { e.preventDefault(); setOpen((o) => !o) }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [])

  return (
    <div className="grid min-h-screen grid-cols-1 md:grid-cols-[232px_minmax(0,1fr)]">
      <aside className="flex flex-col border-b border-sidebar-border bg-sidebar md:sticky md:top-0 md:h-screen md:border-b-0 md:border-r">
        <div className="flex items-center gap-2.5 border-b border-sidebar-border px-4 py-3.5">
          <div className="grid size-7 place-items-center rounded-md bg-primary/15 text-primary"><Boxes className="size-4" /></div>
          <div className="leading-tight">
            <div className="text-[13.5px] font-semibold">ForgeAI</div>
            <div className="text-[11px] text-muted-foreground">Agent engineering workbench</div>
          </div>
        </div>
        <button onClick={() => setOpen(true)}
          className="mx-3 mt-3 flex h-8 items-center gap-2 rounded-md border border-sidebar-border bg-background/40 px-2.5 text-left text-xs text-muted-foreground hover:bg-sidebar-accent">
          <Search className="size-3.5" />Jump to…<kbd className="ml-auto rounded border border-sidebar-border px-1 font-mono text-[10px]">Ctrl K</kbd>
        </button>
        <nav className="flex-1 overflow-auto px-2 py-1">
          {NAV.map((g) => (
            <div key={g.group}>
              <div className="px-2.5 pb-1 pt-4 text-[10.5px] font-semibold uppercase tracking-wider text-muted-foreground/80">{g.group}</div>
              {g.items.map((it) => (
                <NavLink key={it.to} to={it.to}
                  className={({ isActive }) => cn("flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13px] font-medium text-sidebar-foreground/80 hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
                    isActive && "bg-sidebar-accent text-sidebar-accent-foreground shadow-[inset_2px_0_0_var(--primary)]")}>
                  <it.icon className="size-4 opacity-80" />{it.label}
                  {it.live && running && <span className="ml-auto size-1.5 animate-pulse rounded-full bg-info" title="A build is running" />}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="space-y-2 border-t border-sidebar-border p-3">
          {running && (
            <NavLink to="/new" className="flex items-center gap-2 rounded-md border border-info/30 bg-info/10 px-2.5 py-1.5 text-xs text-info">
              <Activity className="size-3.5 animate-pulse" /><span className="truncate">Building {running.build}</span>
            </NavLink>
          )}
          <div className="flex items-center gap-2.5 px-1">
            <span className={cn("size-2 shrink-0 rounded-full", health === undefined ? "bg-muted-foreground" : health.model_server ? "bg-ok shadow-[0_0_0_3px_color-mix(in_oklch,var(--ok)_20%,transparent)]" : "bg-bad")} />
            <div className="min-w-0 leading-tight">
              <div className="truncate font-mono text-[11.5px]">{health?.model ?? "checking…"}</div>
              <div className="truncate text-[11px] text-muted-foreground">
                {health === undefined ? "connecting to API" : health.model_server ? `${health.provider} · model server online` : "model server offline"}
              </div>
            </div>
          </div>
        </div>
      </aside>
      <main className="min-w-0"><Outlet /></main>
      <CommandMenu open={open} setOpen={setOpen} />
    </div>
  )
}

function CommandMenu({ open, setOpen }: { open: boolean; setOpen: (o: boolean) => void }) {
  const nav = useNavigate()
  const { data: builds } = useBuilds()
  const go = (to: string) => { setOpen(false); nav(to) }
  return (
    <CommandDialog open={open} onOpenChange={setOpen} title="Jump to" description="Search pages and builds">
      <Command className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wider">
      <CommandInput placeholder="Search pages, builds, agents…" />
      <CommandList>
        <CommandEmpty>No match.</CommandEmpty>
        <CommandGroup heading="Pages">
          {NAV.flatMap((g) => g.items).map((it) => (
            <CommandItem key={it.to} value={`page ${it.label}`} onSelect={() => go(it.to)}><it.icon />{it.label}</CommandItem>
          ))}
        </CommandGroup>
        <CommandGroup heading="Builds">
          {(builds || []).map((b) => (
            <CommandItem key={b.id} value={`build ${b.id} ${b.agent}`} onSelect={() => go(`/builds/${encodeURIComponent(b.id)}`)}>
              <Beaker /><span className="font-mono text-[12px]">{b.id}</span><span className="truncate text-muted-foreground">{b.agent}</span>
              <CommandShortcut>{b.score !== null ? pct(b.score) : b.status}</CommandShortcut>
            </CommandItem>
          ))}
        </CommandGroup>
        <CommandGroup heading="Actions">
          {(builds || []).filter((b) => b.has_agent && b.status !== "running").slice(0, 6).map((b) => (
            <CommandItem key={`chat-${b.id}`} value={`chat playground ${b.id} ${b.agent}`} onSelect={() => go(`/playground/${encodeURIComponent(b.id)}`)}>
              <MessagesSquare />Chat with {b.agent}<CommandShortcut className="font-mono">{b.id}</CommandShortcut>
            </CommandItem>
          ))}
        </CommandGroup>
      </CommandList>
      </Command>
    </CommandDialog>
  )
}
