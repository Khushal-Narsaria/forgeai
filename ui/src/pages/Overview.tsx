import { useQuery } from "@tanstack/react-query"
import { ArrowRight, CircleCheck, CircleX, Plus } from "lucide-react"
import { Link, useNavigate } from "react-router-dom"

import { Empty, ErrorNote, Loading, PageHeader, Panel, SourceTag, Stat, StatStrip, StatusBadge } from "@/components/forge"
import { Button } from "@/components/ui/button"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { api, type BuildSummary } from "@/lib/api"
import { ago, pct, when } from "@/lib/format"
import { cn } from "@/lib/utils"

export function BuildTable({ builds, compact }: { builds: BuildSummary[]; compact?: boolean }) {
  const nav = useNavigate()
  return (
    <Table>
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          <TableHead className="pl-4">Build ID</TableHead>
          <TableHead>Agent</TableHead>
          <TableHead>Created</TableHead>
          <TableHead className="text-right">Documents</TableHead>
          <TableHead className="text-right">Eval score</TableHead>
          <TableHead className="text-right">Iterations</TableHead>
          <TableHead className="pr-4">Status</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {builds.map((b) => (
          <TableRow key={b.id} className="cursor-pointer" onClick={() => nav(`/builds/${encodeURIComponent(b.id)}`)}>
            <TableCell className="pl-4 font-mono text-[12px]">{b.id}</TableCell>
            <TableCell className="max-w-[340px]">
              <div className="truncate font-medium">{b.agent}</div>
              {!compact && <div className="mt-0.5 flex items-center gap-1.5"><SourceTag source={b.source} />{b.edited && <span className="text-[11px] text-warn">definition edited</span>}</div>}
            </TableCell>
            <TableCell className="whitespace-nowrap text-muted-foreground">{when(b.created)}</TableCell>
            <TableCell className="text-right tabular">{b.documents ?? "–"}</TableCell>
            <TableCell className="text-right tabular">
              {b.score !== null ? <span>{pct(b.score)} <span className="text-muted-foreground">({b.passed}/{b.n})</span></span> : "–"}
            </TableCell>
            <TableCell className="text-right tabular">{b.iterations ?? "–"}</TableCell>
            <TableCell className="pr-4"><StatusBadge status={b.status} reason={b.status_reason} /></TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

export function Overview() {
  const q = useQuery({ queryKey: ["overview"], queryFn: api.overview, refetchInterval: 6000 })
  const o = q.data
  return (
    <>
      <PageHeader title="Factory Overview" sub="Every build the factory has run on this workspace, read from its committed artifacts">
        <Button size="sm" asChild><Link to="/new"><Plus />New agent build</Link></Button>
      </PageHeader>
      <div className="space-y-4 p-6">
        {q.error && <ErrorNote error={q.error} retry={() => q.refetch()} />}
        {q.isLoading && <Loading />}
        {o && (
          <>
            <StatStrip>
              <Stat label="Total builds" value={o.total} hint={o.running ? `${o.running} running` : undefined} />
              <Stat label="Passed" value={o.passed} tone="ok" hint="all eval cases pass" />
              <Stat label="Needs review" value={o.needs_review} tone={o.needs_review ? "warn" : undefined} hint="failures or disputed tests" />
              <Stat label="Failed" value={o.failed} tone={o.failed ? "bad" : undefined} hint="pipeline error" />
              <Stat label="Avg eval score" value={o.avg_score} format="pct" hint="strict, finished builds" />
              <Stat label="Avg iterations" value={o.avg_iterations} format="dec" hint="optimizer, max 3" />
              <Stat label="Eval cases run" value={o.eval_cases} hint="final evaluations" />
            </StatStrip>

            <div className="grid gap-4 2xl:grid-cols-[minmax(0,1fr)_400px]">
              <Panel title="Recent builds" flush actions={<Button size="xs" variant="ghost" asChild><Link to="/builds">All builds <ArrowRight /></Link></Button>}>
                {o.recent.length ? <BuildTable builds={o.recent} /> : (
                  <Empty title="No builds yet" action={<Button size="sm" asChild><Link to="/new">Start a build</Link></Button>}>
                    Builds appear here as soon as the factory starts writing artifacts.
                  </Empty>
                )}
              </Panel>
              <Panel title="Factory activity" flush>
                {o.activity.length ? (
                  <ol className="grid max-h-[520px] overflow-auto md:grid-cols-2 2xl:grid-cols-1">
                    {o.activity.map((a: { build: string; time: number; status: string; label: string; detail: string }, i: number) => (
                      <li key={i} className="flex gap-2.5 border-b border-border px-4 py-2.5 last:border-0">
                        {a.status === "done" ? <CircleCheck className="mt-0.5 size-3.5 shrink-0 text-ok" /> : <CircleX className="mt-0.5 size-3.5 shrink-0 text-bad" />}
                        <div className="min-w-0 flex-1">
                          <div className="flex items-baseline gap-2">
                            <span className={cn("font-medium", a.status !== "done" && "text-bad")}>{a.label}</span>
                            <span className="ml-auto shrink-0 text-[11px] text-muted-foreground">{ago(a.time)}</span>
                          </div>
                          <div className="truncate text-xs text-muted-foreground" title={a.detail}>{a.detail}</div>
                          <Link to={`/builds/${encodeURIComponent(a.build)}`} className="font-mono text-[11px] text-info hover:underline">{a.build}</Link>
                        </div>
                      </li>
                    ))}
                  </ol>
                ) : (
                  <Empty title="No stage logs yet">Activity is read from each build's stage log (stages.json), written as the pipeline runs.</Empty>
                )}
              </Panel>
            </div>
          </>
        )}
      </div>
    </>
  )
}
