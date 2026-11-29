/* eslint-disable @typescript-eslint/no-explicit-any */
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { Download, RotateCcw, Save } from "lucide-react"
import { useEffect, useState } from "react"
import { Link, useNavigate, useParams } from "react-router-dom"
import { toast } from "sonner"

import { BuildPicker, CodeBlock, Empty, ErrorNote, KV, Loading, Note, PageHeader, Panel, Pill } from "@/components/forge"
import { Button } from "@/components/ui/button"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Textarea } from "@/components/ui/textarea"
import { api } from "@/lib/api"
import { pct, TOOL_LABEL } from "@/lib/format"
import { useSelected } from "@/pages/EvalLab"
import { RequirementsView } from "@/pages/NewBuild"

export function ConfigPage() {
  const id = useSelected("/config")
  const { tab = "prompt" } = useParams()
  const nav = useNavigate()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ["build", id], queryFn: () => api.build(id!), enabled: !!id })
  const tools = useQuery({ queryKey: ["tools"], queryFn: api.tools })
  const a = q.data?.agent
  const [draft, setDraft] = useState("")
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (a) setDraft(a.system_prompt) }, [a?.system_prompt]) // eslint-disable-line react-hooks/exhaustive-deps
  const dirty = !!a && draft.trim() !== a.system_prompt.trim()

  const save = async () => {
    setBusy(true)
    try {
      const r = await api.savePrompt(id!, draft)
      if (r.saved) toast.success("System prompt saved to agent.json. Re-run the evaluation to measure the change.", { action: { label: "Evaluation Lab", onClick: () => nav(`/evals/${encodeURIComponent(id!)}`) } })
      await qc.invalidateQueries({ queryKey: ["build", id] }); qc.invalidateQueries({ queryKey: ["builds"] })
    } catch (e) { toast.error((e as Error).message) }
    setBusy(false)
  }
  const restore = async () => {
    try { await api.restoreDefinition(id!); toast.success("Restored the factory-generated definition"); await qc.invalidateQueries({ queryKey: ["build", id] }) } catch (e) { toast.error((e as Error).message) }
  }

  const sel = q.data?.tool_selection || []
  const k = a?.knowledge
  return (
    <>
      <PageHeader title="Agent Configurations" sub="The declarative definition the generic runner loads: inspect, edit, export">
        <BuildPicker value={id} base="/config" />
        {a && <Button size="sm" variant="outline" asChild><a href={api.fileUrl(id!, "agent.json")} download={`${id}-agent.json`}><Download />agent.json</a></Button>}
        {a && <Button size="sm" variant="outline" asChild><a href={api.exportUrl(id!)}><Download />Full build (.zip)</a></Button>}
      </PageHeader>
      <div className="space-y-4 p-6">
        {!id && <Panel><Empty title="No agent definitions yet" /></Panel>}
        {q.isLoading && <Loading />}
        {q.error && <ErrorNote error={q.error} />}
        {a && (
          <>
            {a.edits?.length > 0 && (
              <Note tone="warn">This definition was edited after the factory evaluated it ({a.edits.length} edit{a.edits.length > 1 ? "s" : ""}, last {new Date(a.edits.at(-1).time).toLocaleString()}). The build's scores describe the factory version until you re-run the evaluation.
                <span className="ml-2 inline-flex gap-2"><Button size="xs" variant="outline" asChild><Link to={`/evals/${encodeURIComponent(id!)}`}>Re-run evaluation</Link></Button><Button size="xs" variant="outline" onClick={restore}><RotateCcw />Restore factory version</Button></span>
              </Note>
            )}
            <Panel flush>
              <Tabs value={tab} onValueChange={(t) => nav(`/config/${encodeURIComponent(id!)}/${t}`)} className="gap-0">
                <TabsList variant="line" className="w-full justify-start overflow-x-auto border-b border-border px-3">
                  <TabsTrigger value="prompt">System prompt</TabsTrigger><TabsTrigger value="requirements">Requirements</TabsTrigger><TabsTrigger value="retrieval">Retrieval</TabsTrigger>
                  <TabsTrigger value="tools">Tools</TabsTrigger><TabsTrigger value="contract">Output contract</TabsTrigger><TabsTrigger value="eval">Evaluation settings</TabsTrigger>
                </TabsList>

                <TabsContent value="prompt" className="grid gap-4 p-4 xl:grid-cols-[minmax(0,1fr)_360px]">
                  <div className="space-y-2">
                    <div className="flex items-center gap-2 text-xs text-muted-foreground">
                      <span>Winning style: <Pill tone="info">{a.factory?.prompt_style ?? "–"}</Pill></span><span>{draft.split(/\s+/).filter(Boolean).length} words</span>
                      {dirty && <Pill tone="warn">unsaved changes</Pill>}
                      <div className="ml-auto flex gap-2">
                        <Button size="sm" variant="ghost" onClick={() => setDraft(a.system_prompt)} disabled={!dirty}>Discard</Button>
                        <Button size="sm" onClick={save} disabled={!dirty || busy}><Save />Save to agent.json</Button>
                      </div>
                    </div>
                    <Textarea value={draft} onChange={(e) => setDraft(e.target.value)} rows={18} className="font-mono text-[12.5px] leading-relaxed" />
                  </div>
                  <div className="space-y-3">
                    <h3 className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Targeted patches kept by the optimizer</h3>
                    {a.prompt_patches?.length ? a.prompt_patches.map((p: any) => (
                      <div key={p.id} className="rounded-md border border-info/30 bg-info/5 p-2.5 text-xs"><b className="font-mono">{p.id}</b> {p.rule}<div className="mt-1 text-muted-foreground">{p.source}</div></div>
                    )) : <p className="text-xs text-muted-foreground">None: no prompt patch improved the dev score, so none were kept.</p>}
                    <h3 className="pt-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Runtime switches</h3>
                    <KV rows={[["Extractive answers", a.generation?.extractive ? "on" : "off"], ["Refusal re-check", a.generation?.refusal_recheck ? `on (BM25 ≥ ${a.generation.refusal_recheck})` : "off"],
                      ["Temperature", a.generation?.temperature], ["Max tokens", a.generation?.max_tokens], ["Model", <span className="font-mono">{a.generation?.model}</span>]]} />
                  </div>
                </TabsContent>

                <TabsContent value="requirements" className="p-4"><RequirementsView req={q.data?.requirements} /></TabsContent>

                <TabsContent value="retrieval" className="p-4">
                  <div className="grid gap-4 lg:grid-cols-2">
                    <KV rows={[
                      ["Retrieval method", "BM25 (lexical), with title/heading boost"], ["Embedding model", <span>none. Lexical retrieval: no embedding model is downloaded or used</span>],
                      ["Chunk size", `${k.chunking.chunk_words} words`], ["Chunk overlap", `${k.chunking.overlap_words} words`], ["Chunking strategy", k.chunking.strategy],
                      ["CSV rows per chunk", k.chunking.csv_rows_per_chunk], ["Top-k", k.retrieval.top_k],
                      ["Similarity threshold", k.retrieval.min_score ? `BM25 ≥ ${k.retrieval.min_score} (low-evidence warning)` : "off"],
                      ["Query rewrite", k.retrieval.query_rewrite ? "on (LLM multi-query)" : "off"], ["Title boost", `×${k.retrieval.title_boost}`],
                    ]} />
                    <div className="space-y-2">
                      <Note>{k.rationale}</Note>
                      <h3 className="pt-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Knowledge base ({k.documents.length} documents)</h3>
                      {k.documents.map((d: any) => <div key={d.file} className="flex justify-between border-b border-border py-1 text-xs"><span className="font-mono">{d.file}</span><span className="text-muted-foreground">{d.kind} · {d.sha256?.slice(0, 10)}</span></div>)}
                    </div>
                  </div>
                </TabsContent>

                <TabsContent value="tools" className="p-0">
                  <Table><TableHeader><TableRow className="hover:bg-transparent"><TableHead className="pl-4">Tool</TableHead><TableHead>Category</TableHead><TableHead>Attached</TableHead><TableHead>Model vote</TableHead><TableHead>Brief evidence</TableHead><TableHead className="pr-4">Why</TableHead></TableRow></TableHeader>
                    <TableBody>{sel.map((t: any) => {
                      const reg = (tools.data || []).find((x) => x.name === t.tool)
                      return (
                        <TableRow key={t.tool}><TableCell className="pl-4 font-medium">{TOOL_LABEL[t.tool]}</TableCell><TableCell className="text-muted-foreground">{reg?.category}</TableCell>
                          <TableCell><Pill tone={t.attach ? "ok" : "muted"}>{t.attach ? "attached" : "not attached"}</Pill></TableCell>
                          <TableCell className="text-xs">{t.model_vote ? "attach" : "skip"}{t.model_evidence && <div className="text-muted-foreground">“{t.model_evidence}” {t.evidence_verified ? "(verified)" : "(not found in brief)"}</div>}</TableCell>
                          <TableCell className="text-xs">{t.brief_terms.join(", ") || "–"}</TableCell>
                          <TableCell className="max-w-[340px] whitespace-normal pr-4 text-xs text-muted-foreground">{t.rule}</TableCell></TableRow>
                      )
                    })}</TableBody></Table>
                </TabsContent>

                <TabsContent value="contract" className="grid gap-4 p-4 lg:grid-cols-2">
                  <div className="overflow-hidden rounded-md border border-border"><CodeBlock>{JSON.stringify(a.output_contract, null, 2)}</CodeBlock></div>
                  <div className="space-y-2 text-xs">
                    <KV rows={[["Format", "JSON object {answer, citations, refused}"], ["Citation rule", "≥1 source label unless refused; unknown labels are stripped and logged"],
                      ["Number check", a.output_contract.enforce_number_check ? "enforced: unverifiable figures block the answer" : "reported as a contract violation"],
                      ["Max answer words", a.output_contract.max_answer_words], ["Refusal message", <i>“{a.scope.refusal_message}”</i>]]} />
                    <Note>Enforced at runtime by <span className="font-mono">Agent._enforce</span>; violations are returned with every answer (see the Playground).</Note>
                  </div>
                </TabsContent>

                <TabsContent value="eval" className="p-4">
                  <KV rows={[
                    ["Judge model", <span className="font-mono">{q.data?.run?.judge_model ?? "–"}</span>],
                    ["Judge audit", q.data?.judge_audit?.controls ? `${pct(q.data.judge_audit.accuracy)} on ${q.data.judge_audit.controls} known-answer controls → LLM judge ${q.data.judge_audit.enabled ? "on" : "off"} (${q.data.judge_audit.order_dependent ?? 0} order-dependent verdicts)` : "–"],
                    ["Grading order", "deterministic fact/number match first; LLM judge only for paraphrases, both orders, span verified"],
                    ["Pass rule", "answer cases: all expected facts (≥66% when 3+) and grounded; refusal cases: refused"],
                    ["Split", `${q.data?.evalset?.cases?.filter((c: any) => c.split === "holdout").length ?? 0} held-out / ${q.data?.evalset?.cases?.length ?? 0} cases (~25%, stratified by category)`],
                    ["Max iterations", "3"], ["Early stop", "two consecutive iterations gaining < 2 points on dev"],
                    ["Budget", "FORGE_MAX_TOKENS (default 2.5M) / FORGE_MAX_MINUTES (default 120)"],
                    ["Tokens used", q.data?.run?.usage?.total_tokens?.toLocaleString() ?? "–"],
                  ]} />
                </TabsContent>
              </Tabs>
            </Panel>
          </>
        )}
      </div>
    </>
  )
}
