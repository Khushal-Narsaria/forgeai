/* eslint-disable @typescript-eslint/no-explicit-any */
import { useQuery } from "@tanstack/react-query"
import { Download, ExternalLink, FileText } from "lucide-react"
import { useState } from "react"
import { Link, useNavigate, useParams } from "react-router-dom"

import { CodeBlock, Empty, ErrorNote, KV, Loading, Markdown, Note, PageHeader, Panel, Pill, SideDrawer, SourceTag, Stat, StatStrip, StatusBadge } from "@/components/forge"
import { Button } from "@/components/ui/button"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { api } from "@/lib/api"
import { CATEGORY_LABEL, dur, pct, size, when } from "@/lib/format"
import { GroundabilityTable, RequirementsView } from "@/pages/NewBuild"
import { cn } from "@/lib/utils"

function DocPreview({ id, name, onClose }: { id: string; name: string | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["doc", id, name], queryFn: () => api.document(id, name!), enabled: !!name })
  const [view, setView] = useState<"text" | "chunks">("text")
  return (
    <SideDrawer open={!!name} onOpenChange={(o) => !o && onClose()} title={name ?? ""} sub={q.data ? `${q.data.kind} · ${q.data.words} words · ${q.data.chunks.length} chunks with this agent's chunking` : "loading"}
      actions={<Button size="xs" variant="outline" asChild><a href={api.fileUrl(id, `knowledge/${name}`)} target="_blank" rel="noreferrer"><ExternalLink />Original</a></Button>}>
      {q.isLoading && <Loading />}
      {q.data && (
        <div className="space-y-3">
          <div className="flex gap-1">
            <Button size="xs" variant={view === "text" ? "secondary" : "ghost"} onClick={() => setView("text")}>Extracted text</Button>
            <Button size="xs" variant={view === "chunks" ? "secondary" : "ghost"} onClick={() => setView("chunks")}>Chunks ({q.data.chunks.length})</Button>
          </div>
          {view === "text" && (q.data.kind === "csv" ? (
            <div className="overflow-auto rounded-md border border-border">
              <Table><TableHeader><TableRow>{q.data.columns.map((c: string) => <TableHead key={c}>{c}</TableHead>)}</TableRow></TableHeader>
                <TableBody>{q.data.rows.map((r: any, i: number) => <TableRow key={i}>{q.data.columns.map((c: string) => <TableCell key={c} className="whitespace-nowrap text-xs">{r[c]}</TableCell>)}</TableRow>)}</TableBody></Table>
            </div>
          ) : <div className="overflow-hidden rounded-md border border-border"><CodeBlock>{q.data.text}</CodeBlock></div>)}
          {view === "chunks" && q.data.chunks.map((c: any) => (
            <div key={c.id} className="rounded-md border border-border bg-muted/30 p-2.5">
              <div className="mb-1 flex gap-2 text-[11.5px]"><span className="font-mono text-info">{c.id}</span><span className="text-muted-foreground">{c.heading}</span></div>
              <div className="text-xs text-muted-foreground">{c.text}</div>
            </div>
          ))}
        </div>
      )}
    </SideDrawer>
  )
}

export function BuildDetail() {
  const { id = "", tab = "summary" } = useParams()
  const nav = useNavigate()
  const q = useQuery({ queryKey: ["build", id], queryFn: () => api.build(id), refetchInterval: (qq) => (qq.state.data?.summary?.status === "running" ? 3000 : false) })
  const [doc, setDoc] = useState<string | null>(null)
  if (q.isLoading) return <><PageHeader title="Build" sub={id} /><Loading /></>
  if (q.error || !q.data) return <><PageHeader title="Build" sub={id} /><div className="p-6"><ErrorNote error={q.error || "not found"} /></div></>
  const b = q.data
  const s = b.summary
  const final = b.scorecard?.final
  const extraTabs = Object.keys(b.extras || {})
  const setTab = (t: string) => nav(`/builds/${encodeURIComponent(id)}/${t}`)

  return (
    <>
      <PageHeader title={s.agent} sub={<span className="flex items-center gap-2"><span className="font-mono">{id}</span>· created {when(s.created)}</span>}>
        <SourceTag source={s.source} />
        <StatusBadge status={s.status} reason={s.status_reason} />
        {b.agent && <Button size="sm" variant="outline" asChild><Link to={`/playground/${encodeURIComponent(id)}`}>Open in playground</Link></Button>}
        <Button size="sm" variant="outline" asChild><a href={api.exportUrl(id)}><Download />Export build (.zip)</a></Button>
      </PageHeader>
      <div className="space-y-4 p-6">
        {b.error && <ErrorNote error={`Failed in “${b.error.stage_label}”: ${b.error.error}`} />}
        {final && (
          <StatStrip>
            <Stat label="Eval score (strict)" value={final.all.pass_rate} format="pct" hint={`${final.all.passed}/${final.all.n} · CI ${pct(final.all.ci95[0])}–${pct(final.all.ci95[1])}`} />
            <Stat label="Dev" value={final.dev.pass_rate} format="pct" />
            <Stat label="Held-out" value={final.holdout.pass_rate} format="pct" hint="never seen by optimizer" />
            <Stat label="Grounded" value={final.all.grounded_rate} format="pct" />
            <Stat label="Refusal accuracy" value={final.all.refusal_accuracy} format="pct" />
            <Stat label="Iterations" value={s.iterations} hint={b.run?.stop_reason} />
            <Stat label="Disputed tests" value={final.all.disputed_tests ?? 0} tone={final.all.disputed_tests ? "warn" : undefined} />
          </StatStrip>
        )}
        <Panel flush>
          <Tabs value={tab} onValueChange={setTab} className="gap-0">
            <TabsList variant="line" className="w-full justify-start overflow-x-auto border-b border-border px-3">
              {[["summary", "Summary"], ["requirements", "Requirements"], ["documents", "Documents"], ["definition", "Agent definition"], ["evalset", "Eval set"],
                ["results", "Eval results"], ["optimization", "Optimization log"], ["report", "Final report"], ...extraTabs.map((k) => [k, k === "REGRESSION.md" ? "Regression" : "vs Human baseline"]), ["files", "Files"]]
                .map(([k, l]) => <TabsTrigger key={k} value={k}>{l}</TabsTrigger>)}
            </TabsList>

            <TabsContent value="summary" className="grid gap-4 p-4 xl:grid-cols-2">
              <div className="space-y-3">
                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Brief</h3>
                <p className="m-0 rounded-md border border-border bg-muted/30 p-3 leading-relaxed">{b.brief}</p>
                <KV rows={[["Model", <span className="font-mono">{b.run?.model ?? b.build?.model ?? "–"}</span>], ["Judge model", <span className="font-mono">{b.run?.judge_model ?? "–"}</span>],
                  ["Interaction", b.run?.interaction ?? b.build?.interaction ?? "–"], ["Stop reason", b.run?.stop_reason ?? "–"],
                  ["Tokens", b.run?.usage?.total_tokens?.toLocaleString() ?? "–"], ["Wall clock", b.run ? `${(b.run.usage.elapsed_s / 60).toFixed(1)} min` : "–"],
                  ["Status reason", s.status_reason]]} />
              </div>
              <div>
                <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Stage log</h3>
                {b.stages ? (
                  <ol className="rounded-md border border-border">
                    {b.stages.map((st: any, i: number) => (
                      <li key={st.key} className="grid grid-cols-[22px_minmax(0,1fr)_auto] gap-2 border-b border-border px-3 py-1.5 last:border-0">
                        <span className="font-mono text-[11px] text-muted-foreground">{i + 1}</span>
                        <div className="min-w-0"><span className="font-medium">{st.label}</span> <Pill tone={st.status === "done" ? "ok" : st.status === "failed" ? "bad" : "muted"} className="ml-1">{st.status}</Pill>
                          <div className={cn("text-xs text-muted-foreground", st.status === "failed" && "text-bad")}>{st.detail}</div></div>
                        <span className="font-mono text-[11px] text-muted-foreground">{dur(st.started, st.ended)}</span>
                      </li>
                    ))}
                  </ol>
                ) : <Note>This build predates per-stage logging; see the Files tab for events.jsonl.</Note>}
              </div>
            </TabsContent>

            <TabsContent value="requirements" className="space-y-4 p-4">
              <RequirementsView req={b.requirements} />
              <div className="overflow-hidden rounded-md border border-border"><GroundabilityTable req={b.requirements} /></div>
            </TabsContent>

            <TabsContent value="documents" className="p-0">
              <Table>
                <TableHeader><TableRow className="hover:bg-transparent"><TableHead className="pl-4">Document</TableHead><TableHead>Type</TableHead><TableHead className="text-right">Size</TableHead>
                  <TableHead className="text-right">Words</TableHead><TableHead className="text-right">Pages / rows</TableHead><TableHead className="text-right">Chunks</TableHead><TableHead>SHA-256</TableHead><TableHead className="pr-4" /></TableRow></TableHeader>
                <TableBody>
                  {b.documents.map((d: any) => (
                    <TableRow key={d.name} className="cursor-pointer" onClick={() => setDoc(d.name)}>
                      <TableCell className="pl-4"><FileText className="mr-1.5 inline size-3.5 text-muted-foreground" />{d.name}</TableCell>
                      <TableCell>{d.kind ?? d.ext}</TableCell><TableCell className="text-right tabular">{size(d.size)}</TableCell>
                      <TableCell className="text-right tabular">{d.words?.toLocaleString() ?? "–"}</TableCell>
                      <TableCell className="text-right tabular">{d.pages || d.rows || "–"}</TableCell>
                      <TableCell className="text-right tabular">{d.chunks ?? "–"}</TableCell>
                      <TableCell className="font-mono text-[11.5px] text-muted-foreground">{d.sha256 ?? d.error}</TableCell>
                      <TableCell className="pr-4 text-right"><Button size="xs" variant="ghost">Preview</Button></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TabsContent>

            <TabsContent value="definition" className="p-0">
              {b.agent ? (
                <>
                  <div className="flex items-center gap-2 border-b border-border px-4 py-2">
                    <span className="text-xs text-muted-foreground">agent.json: the declarative definition the runner loads</span>
                    <Button size="xs" variant="outline" className="ml-auto" asChild><a href={api.fileUrl(id, "agent.json")} download={`${id}-agent.json`}><Download />Download</a></Button>
                    <Button size="xs" variant="outline" asChild><Link to={`/config/${encodeURIComponent(id)}`}>Open in Configurations</Link></Button>
                  </div>
                  <CodeBlock>{JSON.stringify(b.agent, null, 2)}</CodeBlock>
                </>
              ) : <Empty title="No agent definition">This build did not reach the definition stage.</Empty>}
            </TabsContent>

            <TabsContent value="evalset" className="p-0">
              {b.evalset ? (
                <>
                  <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-2 text-xs text-muted-foreground">
                    {b.evalset.cases.length} cases generated from the documents with the committed prompts ({b.evalset.prompts.join(", ")}). {b.evalset.rejected.length} candidates rejected by verification.
                    <Button size="xs" variant="outline" className="ml-auto" asChild><Link to={`/evals/${encodeURIComponent(id)}`}>Open in Evaluation Lab</Link></Button>
                  </div>
                  <div className="max-h-[560px] overflow-auto">
                    <Table>
                      <TableHeader><TableRow className="hover:bg-transparent"><TableHead className="pl-4">ID</TableHead><TableHead>Category</TableHead><TableHead>Split</TableHead><TableHead>Question</TableHead><TableHead className="pr-4">Expected</TableHead></TableRow></TableHeader>
                      <TableBody>{b.evalset.cases.map((c: any) => (
                        <TableRow key={c.id}><TableCell className="pl-4 font-mono text-[12px]">{c.id}</TableCell><TableCell>{CATEGORY_LABEL[c.type]}</TableCell><TableCell><Pill tone={c.split === "holdout" ? "warn" : "muted"}>{c.split}</Pill></TableCell>
                          <TableCell className="max-w-[420px] whitespace-normal">{c.question}</TableCell>
                          <TableCell className="max-w-[300px] whitespace-normal pr-4 text-xs">{c.expected.refuse ? <Pill tone="warn">must refuse</Pill> : c.expected.key_facts.join(" · ")}<div className="text-muted-foreground">{c.expected.sources.join(", ")}</div></TableCell></TableRow>
                      ))}</TableBody>
                    </Table>
                  </div>
                  <details className="border-t border-border px-4 py-3">
                    <summary className="cursor-pointer text-xs font-medium">Rejected candidates ({b.evalset.rejected.length}): why the generator's output was thrown away</summary>
                    <div className="mt-2 max-h-[320px] overflow-auto">
                      <Table><TableBody>{b.evalset.rejected.map((r: any, i: number) => (
                        <TableRow key={i}><TableCell className="w-[110px] text-xs">{r.type}</TableCell><TableCell className="whitespace-normal text-xs">{r.reason}</TableCell>
                          <TableCell className="max-w-[360px] whitespace-normal text-[11px] text-muted-foreground">{typeof r.detail === "string" ? r.detail : JSON.stringify(r.detail)}</TableCell></TableRow>
                      ))}</TableBody></Table>
                    </div>
                  </details>
                </>
              ) : <Empty title="No eval set" />}
            </TabsContent>

            <TabsContent value="results" className="p-4">
              {final ? (
                <div className="space-y-3">
                  <KV rows={Object.entries(final.all.by_type).map(([k, v]) => [CATEGORY_LABEL[k] ?? k, String(v)])} />
                  <Button size="sm" asChild><Link to={`/evals/${encodeURIComponent(id)}`}>Inspect every case in the Evaluation Lab</Link></Button>
                </div>
              ) : <Empty title="No evaluation results" />}
            </TabsContent>

            <TabsContent value="optimization" className="p-4">
              {b.iterations ? (
                <div className="space-y-3">
                  <Table><TableHeader><TableRow className="hover:bg-transparent"><TableHead>Iteration</TableHead><TableHead>Decision</TableHead><TableHead>Changes</TableHead><TableHead className="text-right">Dev before → after</TableHead></TableRow></TableHeader>
                    <TableBody>{b.iterations.map((it: any) => (
                      <TableRow key={it.iteration}><TableCell>{it.iteration}</TableCell><TableCell><Pill tone={it.decision === "kept" ? "ok" : it.decision === "reverted" ? "bad" : "muted"}>{it.decision}</Pill></TableCell>
                        <TableCell className="max-w-[520px] whitespace-normal text-xs">{it.changes.map((c: any) => c.change).join(" · ") || "–"}</TableCell>
                        <TableCell className="text-right tabular">{it.score_before !== null ? `${pct(it.score_before)} → ${pct(it.score_after)}` : pct(it.scores.dev.pass_rate)}</TableCell></TableRow>
                    ))}</TableBody></Table>
                  <Button size="sm" asChild><Link to={`/trace/${encodeURIComponent(id)}`}>Open full optimization trace</Link></Button>
                </div>
              ) : <Empty title="No iteration log" />}
            </TabsContent>

            <TabsContent value="report" className="p-5">{b.report ? <Markdown>{b.report}</Markdown> : <Empty title="No report">The report is written in the last stage.</Empty>}</TabsContent>
            {extraTabs.map((k) => <TabsContent key={k} value={k} className="p-5"><Markdown>{b.extras[k].markdown}</Markdown></TabsContent>)}

            <TabsContent value="files" className="p-4">
              <div className="grid gap-x-6 gap-y-1 font-mono text-[12px] md:grid-cols-2">
                {b.files.map((f: string) => <a key={f} href={api.fileUrl(id, f)} target="_blank" rel="noreferrer" className="truncate text-info hover:underline">{f}</a>)}
              </div>
            </TabsContent>
          </Tabs>
        </Panel>
      </div>
      <DocPreview id={id} name={doc} onClose={() => setDoc(null)} />
    </>
  )
}
