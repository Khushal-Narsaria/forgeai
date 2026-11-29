/* eslint-disable @typescript-eslint/no-explicit-any */
import { useQuery } from "@tanstack/react-query"
import { ArrowDownRight, ArrowRight, ArrowUpRight, Minus } from "lucide-react"
import { Link } from "react-router-dom"

import { Bar, BuildPicker, Empty, ErrorNote, Loading, Note, PageHeader, Panel, Pill } from "@/components/forge"
import { Button } from "@/components/ui/button"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { api } from "@/lib/api"
import { FAILURE_LABEL, pct } from "@/lib/format"
import { cn } from "@/lib/utils"
import { useSelected } from "@/pages/EvalLab"

const CAT: Record<string, string> = { ...FAILURE_LABEL, "wrong_refusal:under": "Wrong refusal (answered, should refuse)", "wrong_refusal:over": "Wrong refusal (refused, should answer)" }

function Delta({ before, after }: { before: number | null; after: number | null }) {
  if (before === null || after === null || before === undefined || after === undefined) return <span className="text-muted-foreground">–</span>
  const d = after - before
  const Icon = d > 0 ? ArrowUpRight : d < 0 ? ArrowDownRight : Minus
  return <span className={cn("inline-flex items-center gap-1 tabular font-medium", d > 0 ? "text-ok" : d < 0 ? "text-bad" : "text-muted-foreground")}><Icon className="size-3.5" />{d > 0 ? "+" : ""}{(d * 100).toFixed(0)} pts</span>
}

export function Trace() {
  const id = useSelected("/trace")
  const q = useQuery({ queryKey: ["build", id], queryFn: () => api.build(id!), enabled: !!id })
  const b = q.data
  const its: any[] = b?.iterations || []
  const base = its[0]
  const final = b?.scorecard?.final
  return (
    <>
      <PageHeader title="Optimization Trace" sub="Critic → targeted fix → re-run. At most 3 iterations; a fix is kept only if the dev score does not drop.">
        <BuildPicker value={id} base="/trace" />
      </PageHeader>
      <div className="space-y-4 p-6">
        {!id && <Panel><Empty title="No builds yet" /></Panel>}
        {q.isLoading && <Loading />}
        {q.error && <ErrorNote error={q.error} />}
        {b && !its.length && <Panel><Empty title="No optimization log">This build did not reach evaluation.</Empty></Panel>}
        {b && its.length > 0 && (
          <>
            <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
              <Panel title="Outcome">
                <div className="flex flex-wrap items-center gap-6">
                  <div><div className="text-[11px] uppercase tracking-wider text-muted-foreground">Baseline (all)</div><div className="text-2xl font-semibold tabular">{pct(base.scores.all.pass_rate)}</div></div>
                  <ArrowRight className="size-4 text-muted-foreground" />
                  <div><div className="text-[11px] uppercase tracking-wider text-muted-foreground">Final (all)</div><div className="text-2xl font-semibold tabular">{pct(final?.all.pass_rate)}</div></div>
                  <div className="ml-auto text-right"><Delta before={base.scores.all.pass_rate} after={final?.all.pass_rate ?? null} /><div className="text-xs text-muted-foreground">{its.length - 1} iteration(s) · {b.run?.stop_reason}</div></div>
                </div>
                <Note className="mt-3">Held-out cases are never shown to the optimizer. Final held-out: <b>{pct(final?.holdout.pass_rate)}</b> ({final?.holdout.passed}/{final?.holdout.n}). A gap between dev and held-out is the overfitting signal.</Note>
              </Panel>
              <Panel title="Score per iteration">
                <div className="space-y-2">
                  {its.map((it) => (
                    <div key={it.iteration} className="grid grid-cols-[86px_minmax(0,1fr)_54px_78px] items-center gap-3 text-xs">
                      <span>Iteration {it.iteration}</span>
                      <div className="space-y-1"><Bar value={it.scores.dev.pass_rate} /><Bar value={it.scores.holdout.pass_rate} tone="warn" /></div>
                      <span className="text-right tabular">{pct(it.scores.dev.pass_rate)}<br /><span className="text-muted-foreground">{pct(it.scores.holdout.pass_rate)}</span></span>
                      <Pill tone={it.decision === "kept" || it.decision === "baseline" ? "ok" : it.decision === "reverted" ? "bad" : "muted"}>{it.decision}</Pill>
                    </div>
                  ))}
                  <div className="flex gap-4 pt-1 text-[11px] text-muted-foreground"><span><span className="mr-1 inline-block size-2 rounded-sm bg-info" />dev</span><span><span className="mr-1 inline-block size-2 rounded-sm bg-warn" />held-out</span></div>
                </div>
              </Panel>
            </div>

            {b.tournament && b.tournament.length > 1 && (
              <Panel title="Prompt tournament (before iteration 1)" flush>
                <Table><TableHeader><TableRow className="hover:bg-transparent"><TableHead className="pl-4">Candidate style</TableHead><TableHead className="text-right">Dev</TableHead><TableHead className="text-right">Held-out</TableHead><TableHead className="text-right">Grounded</TableHead><TableHead className="text-right">Words</TableHead><TableHead className="pr-4" /></TableRow></TableHeader>
                  <TableBody>{b.tournament.map((t: any) => (
                    <TableRow key={t.style}><TableCell className="pl-4 font-medium">{t.style}</TableCell><TableCell className="text-right tabular">{pct(t.dev.pass_rate)}</TableCell><TableCell className="text-right tabular">{pct(t.holdout.pass_rate)}</TableCell>
                      <TableCell className="text-right tabular">{pct(t.all.grounded_rate)}</TableCell><TableCell className="text-right tabular">{t.words}</TableCell><TableCell className="pr-4">{t.winner && <Pill tone="ok">winner</Pill>}</TableCell></TableRow>
                  ))}</TableBody></Table>
                <div className="border-t border-border px-4 py-2 text-[11.5px] text-muted-foreground">Picked on dev score only; ties broken by grounded rate, then the shorter prompt.</div>
              </Panel>
            )}

            {its.map((it) => (
              <section key={it.iteration} className="rounded-lg border border-border bg-card">
                <div className="flex flex-wrap items-center gap-3 border-b border-border px-4 py-2.5">
                  <h2 className="text-[13px] font-semibold">{it.iteration === 0 ? "Baseline" : `Iteration ${it.iteration}`}</h2>
                  <Pill tone={it.decision === "kept" || it.decision === "baseline" ? "ok" : it.decision === "reverted" ? "bad" : "muted"}>{it.decision}</Pill>
                  <span className="ml-auto text-xs text-muted-foreground">
                    {it.score_before !== null && it.score_before !== undefined
                      ? <>dev <b className="tabular text-foreground">{pct(it.score_before)}</b> → <b className="tabular text-foreground">{pct(it.score_after)}</b> <Delta before={it.score_before} after={it.score_after} /></>
                      : <>dev {pct(it.scores.dev.pass_rate)} · all {pct(it.scores.all.pass_rate)}</>}
                  </span>
                </div>
                <div className="grid lg:grid-cols-[260px_minmax(0,1fr)]">
                  <div className="space-y-3 border-b border-border p-4 lg:border-b-0 lg:border-r">
                    <div>
                      <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Failure categories (dev)</div>
                      {Object.keys(it.failure_categories || {}).length ? Object.entries(it.failure_categories).map(([k, v]) => (
                        <div key={k} className="flex justify-between text-xs"><span>{CAT[k] ?? k}</span><span className="tabular">×{String(v)}</span></div>
                      )) : <span className="text-xs text-muted-foreground">none</span>}
                    </div>
                    <div>
                      <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Failed cases {it.iteration === 0 ? "" : "(after)"}</div>
                      <div className="flex flex-wrap gap-1">{(it.failed_cases || []).map((c: string) => <Link key={c} to={`/evals/${encodeURIComponent(id!)}`}><Pill tone="bad">{c}</Pill></Link>)}
                        {!(it.failed_cases || []).length && <span className="text-xs text-muted-foreground">{it.failed_cases ? "none" : "not recorded for this build"}</span>}</div>
                    </div>
                    {!!it.broke?.length && <Note tone="bad">Regressions caused: {it.broke.join(", ")}</Note>}
                  </div>
                  <div className="p-4">
                    {it.iteration === 0 ? (
                      <p className="m-0 text-xs text-muted-foreground">Starting point: the winning prompt with the generated retrieval settings ({it.retrieval?.method}, top_k {it.retrieval?.top_k}, chunks of {it.chunking?.chunk_words} words). No changes yet.</p>
                    ) : (it.changes || []).length ? it.changes.map((c: any, i: number) => (
                      <div key={i} className={cn("mb-2 rounded-md border p-3 last:mb-0", c.rejected ? "border-bad/30 bg-bad/5" : "border-border bg-muted/30")}>
                        <div className="mb-1 flex flex-wrap items-center gap-2">
                          <Pill tone={c.rejected ? "bad" : "info"}>{c.rejected ? "rejected" : (CAT[c.category] ?? c.category)}</Pill>
                          {c.fix && <span className="font-mono text-[11px] text-muted-foreground">{c.fix}</span>}
                          {!c.rejected && c.addresses && <span className="ml-auto text-xs text-muted-foreground">fixed {(c.fixed || []).length}/{c.addresses.length} targeted</span>}
                        </div>
                        <div className="break-words font-mono text-[12px]">{c.change}</div>
                        {c.why && <div className="mt-1 text-xs text-muted-foreground"><b className="font-medium text-foreground/80">Diagnosis:</b> {c.why}</div>}
                        {c.addresses && <div className="mt-1 text-[11.5px] text-muted-foreground">Targets: {c.addresses.join(", ")}</div>}
                      </div>
                    )) : <p className="m-0 text-xs text-muted-foreground">No applicable targeted fix was left.</p>}
                  </div>
                </div>
              </section>
            ))}
            <div className="flex gap-2"><Button size="sm" variant="outline" asChild><Link to={`/builds/${encodeURIComponent(id!)}/report`}>Read the final report</Link></Button></div>
          </>
        )}
      </div>
    </>
  )
}
