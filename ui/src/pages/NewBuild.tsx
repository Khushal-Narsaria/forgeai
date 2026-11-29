/* eslint-disable @typescript-eslint/no-explicit-any */
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { AlertTriangle, Check, Circle, CircleDashed, Eye, FileText, Loader2, Play, RotateCcw, Trash2, Upload, X } from "lucide-react"
import { useEffect, useMemo, useRef, useState } from "react"
import { Link } from "react-router-dom"
import { toast } from "sonner"

import { CodeBlock, Empty, ErrorNote, KV, Note, PageHeader, Panel, Pill, SideDrawer, Stat, StatStrip } from "@/components/forge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Progress } from "@/components/ui/progress"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Textarea } from "@/components/ui/textarea"
import { api, type DocItem, type LogEvent, type Stage } from "@/lib/api"
import { dur, pct, size, TOOL_LABEL } from "@/lib/format"
import { cn } from "@/lib/utils"

const JOB_KEY = "forge.job"
const UPLOAD_KEY = "forge.upload"
const BRIEF_KEY = "forge.brief"

const STAGE_HELP: Record<string, string> = {
  inspect_brief: "Validate the brief; check the model server is reachable",
  inspect_documents: "Copy and parse every document (PDF, CSV, TXT, MD, DOCX)",
  requirements: "Ask ≤5 clarifying questions, then write the requirements document",
  groundability: "Check every requested topic against the documents; human checkpoint",
  indexing: "Choose chunking from document statistics; build the BM25 index",
  definition: "Select tools (two-signal gate) and draft system-prompt candidates",
  evalgen: "Generate ≥20 test cases from the documents; verify each one",
  evaluate: "Audit the judge, then run every prompt candidate on the eval set",
  diagnose: "Classify each dev failure: retrieval / prompt / hallucination / refusal",
  optimize: "Apply one targeted fix per failure class; keep only if dev improves (≤3)",
  report: "Audit failing tests, write scorecard, agent.json and REPORT.md",
}
const STAGE_ORDER = Object.keys(STAGE_HELP)

function StageIcon({ s, waiting }: { s: Stage["status"]; waiting?: boolean }) {
  if (waiting) return <CircleDashed className="size-4 text-warn" />
  if (s === "done") return <span className="grid size-4 place-items-center rounded-full bg-ok text-background"><Check className="size-3" strokeWidth={3} /></span>
  if (s === "running") return <Loader2 className="size-4 animate-spin text-info" />
  if (s === "failed") return <span className="grid size-4 place-items-center rounded-full bg-bad text-background"><X className="size-3" strokeWidth={3} /></span>
  if (s === "skipped") return <CircleDashed className="size-4 text-muted-foreground" />
  return <Circle className="size-4 text-muted-foreground/50" />
}

function StageList({ stages, waitingKey }: { stages: Stage[]; waitingKey?: string }) {
  return (
    <ol>
      {stages.map((s, i) => {
        const waiting = waitingKey === s.key && s.status === "running"
        return (
          <li key={s.key} className={cn("grid grid-cols-[18px_18px_minmax(0,1fr)_auto] items-start gap-2.5 border-b border-border px-4 py-2 last:border-0", s.status === "running" && "bg-info/5")}>
            <span className="pt-px font-mono text-[11px] text-muted-foreground">{String(i + 1).padStart(2, "0")}</span>
            <span className="pt-px"><StageIcon s={s.status} waiting={waiting} /></span>
            <div className="min-w-0">
              <div className={cn("font-medium", s.status === "pending" && "text-muted-foreground")}>{s.label}{waiting && <span className="ml-2 text-xs font-normal text-warn">waiting for you</span>}</div>
              <div className={cn("break-words text-xs text-muted-foreground", s.status === "failed" && "text-bad")}>{s.detail || STAGE_HELP[s.key]}</div>
            </div>
            <span className="pt-px font-mono text-[11px] text-muted-foreground">{s.started ? dur(s.started, s.ended) : ""}</span>
          </li>
        )
      })}
    </ol>
  )
}

function LogView({ events, filter }: { events: LogEvent[]; filter?: string }) {
  const ref = useRef<HTMLDivElement>(null)
  const shown = filter ? events.filter((e) => e.msg.toLowerCase().includes(filter.toLowerCase())) : events
  useEffect(() => { if (ref.current) ref.current.scrollTop = ref.current.scrollHeight }, [shown.length])
  return (
    <div ref={ref} className="max-h-[440px] overflow-auto bg-[oklch(0.13_0.012_255)] px-3 py-2 font-mono text-[11.5px] leading-relaxed">
      {shown.length === 0 && <div className="text-muted-foreground">No log lines{filter ? " match the filter" : " yet"}.</div>}
      {shown.map((e, i) => (
        <div key={i} className={cn("whitespace-pre-wrap break-words text-foreground/75", e.msg.startsWith("---") && "mt-1.5 font-semibold text-foreground",
          /FAILED|error/i.test(e.msg) && "text-bad", e.msg.startsWith("fix:") && "text-ok", /rejected/.test(e.msg) && "text-warn")}>
          <span className="mr-2 text-muted-foreground/70">{e.t}</span>{e.msg.replace(/^---\s*/, "▸ ")}
        </div>
      ))}
    </div>
  )
}

function verdictTone(v: string) {
  return v === "supported" ? "ok" : v === "partial" ? "warn" : v === "tool" ? "info" : "bad"
}

export function GroundabilityTable({ req }: { req: any }) {
  const topics = req?.groundability?.topics || []
  if (!topics.length) return <Empty title="Not checked yet">Groundability runs after the requirements are written.</Empty>
  return (
    <Table>
      <TableHeader><TableRow className="hover:bg-transparent"><TableHead className="pl-4">Requested topic</TableHead><TableHead>Verdict</TableHead><TableHead>Evidence</TableHead><TableHead className="pr-4">Method</TableHead></TableRow></TableHeader>
      <TableBody>
        {topics.map((t: any) => (
          <TableRow key={t.topic}>
            <TableCell className="max-w-[240px] pl-4 align-top font-medium">{t.topic}</TableCell>
            <TableCell className="align-top"><Pill tone={verdictTone(t.verdict) as any}>{t.verdict === "tool" ? "via tool" : t.verdict}</Pill></TableCell>
            <TableCell className="max-w-[360px] align-top text-xs">
              {t.evidence_doc && <div className="font-mono text-[11.5px] text-info">{t.evidence_doc}</div>}
              {t.quote ? <div className="mt-0.5 border-l-2 border-info/60 pl-2 text-muted-foreground">“{t.quote}”</div> : <div className="text-muted-foreground">{t.reason}</div>}
            </TableCell>
            <TableCell className="max-w-[200px] pr-4 align-top text-xs text-muted-foreground">{t.method}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

export function RequirementsView({ req }: { req: any }) {
  if (!req) return <Empty title="No requirements yet">They are written by the intake interviewer after the clarifying questions.</Empty>
  const list = (xs: string[]) => <div className="flex flex-wrap gap-1">{(xs || []).map((x) => <Pill key={x}>{x}</Pill>)}{!xs?.length && <span className="text-muted-foreground">none</span>}</div>
  return (
    <div className="space-y-4">
      <KV rows={[
        ["Agent", req.agent_name], ["Scope", req.scope], ["Audience", req.audience], ["Tone", req.tone],
        ["Must answer", list(req.must_answer_topics)], ["Must refuse", list(req.must_refuse_topics)],
        ["Refusal message", <span className="italic">“{req.refusal_message}”</span>],
        ["Requested (as phrased)", list(req.requested_capabilities)],
        ["Style wishes", list(req.style_requirements || [])],
        ["Checkpoint", req.checkpoint || <span className="text-warn">awaiting approval</span>],
      ]} />
      {!!req.clarifications?.length && (
        <div className="space-y-2">
          <h3 className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Clarifying questions</h3>
          {req.clarifications.map((c: any, i: number) => (
            <div key={i} className="rounded-md border border-border bg-muted/40 px-3 py-2">
              <div className="font-medium">{c.question}</div>
              <div className="mt-0.5 text-xs"><Pill tone={c.source === "requester" ? "ok" : "warn"}>{c.source === "requester" ? "answered by requester" : "assumption (not confirmed)"}</Pill> <span className="text-muted-foreground">{c.answer}</span></div>
            </div>
          ))}
        </div>
      )}
      {(req.groundability?.flags || []).map((f: string, i: number) => <Note key={i} tone="warn"><AlertTriangle className="mr-1.5 inline size-3.5" />{f}</Note>)}
    </div>
  )
}

function QuestionsForm({ jobId, questions }: { jobId: string; questions: any[] }) {
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const submit = async () => {
    setBusy(true)
    try { await api.respond(jobId, answers); toast.success("Answers sent to the interviewer") } catch (e) { toast.error(String((e as Error).message)) }
    setBusy(false)
  }
  return (
    <Panel title={`The interviewer has ${questions.length} clarifying question${questions.length === 1 ? "" : "s"}`} className="border-warn/40"
      actions={<Pill tone="warn" dot pulse>build paused</Pill>}>
      <p className="mb-3 text-xs text-muted-foreground">Answer what you know. An empty answer falls back to the interviewer's stated assumption, and it is recorded as an <b>assumption</b>, not as your answer.</p>
      <div className="space-y-3">
        {questions.map((q, i) => (
          <div key={i}>
            <Label className="mb-1 block text-[13px]">{i + 1}. {q.question}</Label>
            {q.why && <div className="mb-1.5 text-xs text-muted-foreground">Why: {q.why}</div>}
            <Input value={answers[String(i)] || ""} onChange={(e) => setAnswers({ ...answers, [String(i)]: e.target.value })} placeholder={`Default assumption: ${q.default_assumption}`} />
          </div>
        ))}
      </div>
      <div className="mt-4 flex gap-2"><Button size="sm" onClick={submit} disabled={busy}>{busy && <Loader2 className="animate-spin" />}Send answers</Button></div>
    </Panel>
  )
}

function ApprovalForm({ jobId, req }: { jobId: string; req: any }) {
  const [draft, setDraft] = useState(() => ({
    agent_name: req.agent_name, scope: req.scope, audience: req.audience, tone: req.tone, refusal_message: req.refusal_message,
    must_answer_topics: (req.must_answer_topics || []).join("\n"), must_refuse_topics: (req.must_refuse_topics || []).join("\n"),
  }))
  const [busy, setBusy] = useState(false)
  const send = async (decision: "approve" | "reject") => {
    setBusy(true)
    const lines = (v: string) => String(v).split("\n").map((s: string) => s.trim()).filter(Boolean)
    const requirements = { ...req, ...draft, must_answer_topics: lines(draft.must_answer_topics), must_refuse_topics: lines(draft.must_refuse_topics) }
    try {
      await api.respond(jobId, decision === "approve" ? { decision, requirements } : { decision })
      toast.success(decision === "approve" ? "Requirements approved, generation continues" : "Requirements rejected, build stopped")
    } catch (e) { toast.error(String((e as Error).message)) }
    setBusy(false)
  }
  const field = (k: keyof typeof draft, label: string, multi = false, rows = 3) => (
    <div>
      <Label className="mb-1 block text-xs text-muted-foreground">{label}</Label>
      {multi ? <Textarea rows={rows} value={draft[k]} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} />
        : <Input value={draft[k]} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} />}
    </div>
  )
  return (
    <Panel title="Human checkpoint: approve the requirements" className="border-warn/40" actions={<Pill tone="warn" dot pulse>build paused</Pill>}>
      <p className="mb-3 text-xs text-muted-foreground">Nothing is generated until you approve. Edits are saved into the requirements document and logged as “approved with edits”.</p>
      {(req.groundability?.flags || []).map((f: string, i: number) => <Note key={i} tone="warn" className="mb-2"><AlertTriangle className="mr-1.5 inline size-3.5" />{f}</Note>)}
      <div className="grid gap-3 md:grid-cols-2">
        {field("agent_name", "Agent name")}{field("audience", "Audience")}
        <div className="md:col-span-2">{field("scope", "Scope", true, 3)}</div>
        {field("must_answer_topics", "Must answer (one per line)", true, 5)}{field("must_refuse_topics", "Must refuse (one per line)", true, 5)}
        {field("tone", "Tone")}{field("refusal_message", "Refusal message")}
      </div>
      <div className="mt-4 flex gap-2">
        <Button size="sm" onClick={() => send("approve")} disabled={busy}>Approve and build</Button>
        <Button size="sm" variant="outline" className="text-bad" onClick={() => send("reject")} disabled={busy}>Reject</Button>
      </div>
    </Panel>
  )
}

export function NewBuild() {
  const qc = useQueryClient()
  const [brief, setBrief] = useState(() => localStorage.getItem(BRIEF_KEY) || "")
  const [sid, setSid] = useState<string | null>(() => localStorage.getItem(UPLOAD_KEY))
  const [docs, setDocs] = useState<DocItem[]>([])
  const [source, setSource] = useState("upload")
  const [uploading, setUploading] = useState(false)
  const [interactive, setInteractive] = useState(true)
  const [tournament, setTournament] = useState(true)
  const [name, setName] = useState("")
  const [jobId, setJobId] = useState<string | null>(() => localStorage.getItem(JOB_KEY))
  const [events, setEvents] = useState<LogEvent[]>([])
  const [logFilter, setLogFilter] = useState("")
  const [preview, setPreview] = useState<DocItem | null>(null)
  const [over, setOver] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
  const nextRef = useRef(0)

  const demos = useQuery({ queryKey: ["demos"], queryFn: api.demos })
  const health = useQuery({ queryKey: ["health"], queryFn: api.health })

  useEffect(() => { localStorage.setItem(BRIEF_KEY, brief) }, [brief])
  useEffect(() => {
    if (!sid) return
    api.session(sid).then((s) => { setDocs(s.documents); setSource(s.source) }).catch(() => { localStorage.removeItem(UPLOAD_KEY); setSid(null) })
  }, [sid])

  // deterministic pre-check of the brief (debounced)
  const [pre, setPre] = useState<any>(null)
  useEffect(() => {
    const t = setTimeout(() => { if (brief.trim()) api.precheck(brief).then(setPre).catch(() => setPre(null)); else setPre(null) }, 350)
    return () => clearTimeout(t)
  }, [brief])

  // job polling
  const job = useQuery({
    queryKey: ["job", jobId], enabled: !!jobId,
    queryFn: async () => {
      const j = await api.job(jobId!, nextRef.current)
      if (j.events?.length) setEvents((e) => [...e, ...j.events])
      nextRef.current = j.next ?? nextRef.current
      return j
    },
    refetchInterval: (q) => (q.state.data?.status === "running" ? 1200 : false),
    retry: false,
  })
  useEffect(() => {
    if (job.error && (job.error as any).status === 404) { localStorage.removeItem(JOB_KEY); setJobId(null) }
  }, [job.error])
  const j = job.data
  useEffect(() => {
    if (j?.status === "done") { qc.invalidateQueries({ queryKey: ["builds"] }); qc.invalidateQueries({ queryKey: ["overview"] }) }
  }, [j?.status, qc])

  const setSession = (s: any) => { setSid(s.upload_id); localStorage.setItem(UPLOAD_KEY, s.upload_id); setDocs(s.documents); setSource(s.source) }

  const upload = async (files: File[]) => {
    if (!files.length) return
    setUploading(true)
    try {
      const s = sid && !source.startsWith("demo:") ? await api.addFiles(sid, files) : await api.createUpload(files)
      setSession(s)
      const bad = s.documents.filter((d: DocItem) => d.status === "error")
      if (bad.length) toast.error(`${bad.length} document(s) could not be parsed`)
      else toast.success(`${files.length} document(s) uploaded and parsed`)
    } catch (e) { toast.error((e as Error).message) }
    setUploading(false)
  }

  const loadDemo = async (name: string) => {
    try {
      const s = await api.demoSession(name)
      setSession(s)
      setBrief(s.brief || "")
      setName("")
      toast.success(`Loaded demo “${name}”: ${s.documents.length} documents parsed`)
    } catch (e) { toast.error((e as Error).message) }
  }

  const remove = async (n: string) => {
    if (!sid) return
    try { setSession(await api.removeFile(sid, n)) } catch (e) { toast.error((e as Error).message) }
  }

  const reset = () => {
    localStorage.removeItem(JOB_KEY); localStorage.removeItem(UPLOAD_KEY)
    setJobId(null); setSid(null); setDocs([]); setSource("upload"); setEvents([]); nextRef.current = 0
  }

  const parsed = docs.filter((d) => d.status === "parsed")
  const failedDocs = docs.filter((d) => d.status === "error")
  const running = j?.status === "running"
  const blockers = useMemo(() => {
    const b: string[] = []
    if ((pre?.words ?? 0) < 8) b.push("brief needs at least 8 words")
    if (!parsed.length) b.push("upload at least one readable document")
    if (failedDocs.length) b.push("remove documents that failed to parse")
    if (health.data && !health.data.model_server) b.push("model server is offline")
    if (running) b.push("a build is already running")
    return b
  }, [pre, parsed.length, failedDocs.length, health.data, running])

  const start = async (override?: any) => {
    const body = override || { brief, upload_id: sid!, interactive, tournament, name }
    try {
      const r = await api.startBuild(body)
      localStorage.setItem(JOB_KEY, r.job)
      setEvents([]); nextRef.current = 0
      setJobId(r.job)
      toast.success(`Build ${r.build} started`)
      qc.invalidateQueries({ queryKey: ["jobs"] })
    } catch (e) { toast.error((e as Error).message) }
  }

  const stages: Stage[] = j?.stages || STAGE_ORDER.map((k) => ({ key: k, label: k, status: "pending", detail: "" }))
  const done = stages.filter((s) => s.status === "done" || s.status === "skipped").length
  const pending = j?.pending
  const live = j?.live || {}

  return (
    <>
      <PageHeader title="New Agent Build" sub="Brief + documents in; a tested agent definition, eval set and honest report out">
        <Select onValueChange={loadDemo}>
          <SelectTrigger size="sm" className="h-8 w-[230px]"><SelectValue placeholder="Load a demo document set…" /></SelectTrigger>
          <SelectContent>{(demos.data || []).map((d) => <SelectItem key={d.name} value={d.name}>Demo: {d.name === "hr" ? "HR Policy Assistant" : d.name === "spares" ? "Ship-Spares Procurement" : d.name} ({d.files.length} files)</SelectItem>)}</SelectContent>
        </Select>
        {(jobId || sid) && !running && <Button size="sm" variant="outline" onClick={reset}><RotateCcw />New workspace</Button>}
      </PageHeader>

      <div className="grid gap-4 p-6 xl:grid-cols-[360px_minmax(0,1fr)]">
        {/* ------------------------------------------------ inputs */}
        <div className="space-y-4">
          <Panel title="Business brief" actions={<span className="text-[11px] text-muted-foreground">{pre?.words ?? 0} words</span>}>
            <Textarea rows={7} value={brief} onChange={(e) => setBrief(e.target.value)} disabled={running}
              placeholder="One paragraph: who the assistant serves, what it must answer, what it must not do." />
            {source.startsWith("demo:") && <div className="mt-2"><Pill tone="violet">DEMO input · {source.slice(5)}</Pill></div>}
          </Panel>

          <Panel title="Documents" actions={<span className="text-[11px] text-muted-foreground">{parsed.length}/{docs.length} parsed</span>}>
            <label onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
              onDrop={(e) => { e.preventDefault(); setOver(false); upload([...e.dataTransfer.files]) }}
              className={cn("flex cursor-pointer flex-col items-center gap-1 rounded-md border border-dashed border-border px-3 py-4 text-center text-xs text-muted-foreground hover:border-info hover:bg-info/5", over && "border-info bg-info/5", running && "pointer-events-none opacity-50")}>
              {uploading ? <Loader2 className="size-4 animate-spin" /> : <Upload className="size-4" />}
              <span><b className="text-foreground">Drop files</b> or click to upload</span>
              <span>PDF · CSV · TXT · MD · DOCX, up to 15 MB each</span>
              <input ref={fileRef} type="file" multiple hidden accept=".pdf,.csv,.txt,.md,.docx" onChange={(e) => { upload([...(e.target.files || [])]); e.target.value = "" }} />
            </label>
            <div className="mt-2">
              {docs.map((d) => (
                <div key={d.name} className="grid grid-cols-[34px_minmax(0,1fr)_auto] items-center gap-2 border-b border-border py-2 last:border-0">
                  <span className="rounded border border-border bg-muted py-0.5 text-center font-mono text-[9.5px] font-semibold uppercase text-muted-foreground">{d.ext}</span>
                  <div className="min-w-0">
                    <div className="truncate text-[12.5px]" title={d.name}>{d.name}</div>
                    <div className="text-[11px] text-muted-foreground">
                      {size(d.size)} · {d.status === "parsed"
                        ? <span className="text-ok">parsed · {d.kind === "csv" ? `${d.rows} rows, ${d.columns?.length} cols` : `${d.words?.toLocaleString()} words${d.pages ? `, ${d.pages}p` : ""}`} · {d.chunks} chunks</span>
                        : <span className="text-bad">{d.error}</span>}
                    </div>
                  </div>
                  <div className="flex">
                    {d.status === "parsed" && <Button size="icon-sm" variant="ghost" onClick={() => setPreview(d)} title="Preview extracted text"><Eye /></Button>}
                    <Button size="icon-sm" variant="ghost" onClick={() => remove(d.name)} disabled={running} title="Remove document"><Trash2 /></Button>
                  </div>
                </div>
              ))}
              {!docs.length && <div className="py-3 text-center text-xs text-muted-foreground">No documents yet. Upload files or load a demo set.</div>}
            </div>
          </Panel>

          <Panel title="Build options">
            <label className="flex cursor-pointer items-start gap-3 py-1.5">
              <Switch checked={interactive} onCheckedChange={setInteractive} disabled={running} className="mt-0.5" />
              <span><span className="block font-medium">Interview me and wait for approval</span>
                <span className="block text-xs text-muted-foreground">Answer the clarifying questions and approve the requirements. Off = unattended review mode; assumptions are labelled.</span></span>
            </label>
            <label className="flex cursor-pointer items-start gap-3 py-1.5">
              <Switch checked={tournament} onCheckedChange={setTournament} disabled={running} className="mt-0.5" />
              <span><span className="block font-medium">Prompt tournament</span>
                <span className="block text-xs text-muted-foreground">Three system-prompt styles; the dev eval set picks the winner (3× baseline eval time).</span></span>
            </label>
            <Label className="mb-1 mt-2 block text-xs text-muted-foreground">Build name (optional)</Label>
            <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. hr-policy" disabled={running} />
            <Button className="mt-4 w-full" onClick={() => start()} disabled={blockers.length > 0}><Play />Build agent</Button>
            {blockers.length > 0 && <ul className="mt-2 space-y-0.5 text-[11.5px] text-muted-foreground">{blockers.map((b) => <li key={b}>· {b}</li>)}</ul>}
          </Panel>
        </div>

        {/* ------------------------------------------------ main */}
        <div className="min-w-0 space-y-4">
          {!j && (
            <>
              <Panel title="Brief analysis" actions={<span className="text-[11px] text-muted-foreground">deterministic pre-check · no model call</span>}>
                {!pre?.words ? <div className="text-xs text-muted-foreground">Write or load a brief to see what the factory will look for.</div> : (
                  <div className="grid gap-4 md:grid-cols-3">
                    <div>
                      <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Needs records / actions</h3>
                      {pre.needs_records_or_actions.length ? pre.needs_records_or_actions.map((r: string) => <div key={r}><Pill tone="bad">{r}</Pill></div>)
                        : <span className="text-xs text-muted-foreground">none detected</span>}
                      <p className="mt-1.5 text-[11px] text-muted-foreground">Personal records, live systems and predictions can't come from documents; the guard will flag them.</p>
                    </div>
                    <div>
                      <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Tool signals in the brief</h3>
                      {pre.tool_hints.length ? pre.tool_hints.map((h: any) => <div key={h.tool} className="mb-1"><Pill tone="info">{TOOL_LABEL[h.tool]}</Pill> <span className="text-[11px] text-muted-foreground">{h.terms.join(", ")}</span></div>)
                        : <span className="text-xs text-muted-foreground">none: expect no tools</span>}
                      <p className="mt-1.5 text-[11px] text-muted-foreground">One signal only; a tool is attached when the model's vote and this evidence agree.</p>
                    </div>
                    <div>
                      <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Style wishes</h3>
                      {pre.style_terms.length ? <div className="flex flex-wrap gap-1">{pre.style_terms.map((s: string) => <Pill key={s}>{s}</Pill>)}</div> : <span className="text-xs text-muted-foreground">none</span>}
                      <p className="mt-1.5 text-[11px] text-muted-foreground">Tone wishes are kept out of the groundability check.</p>
                    </div>
                  </div>
                )}
              </Panel>
              <Panel title="Pipeline" flush actions={<span className="text-[11px] text-muted-foreground">11 stages · each is marked by the code that does the work</span>}>
                <StageList stages={STAGE_ORDER.map((k) => ({ key: k, label: ({ inspect_brief: "Inspecting brief", inspect_documents: "Inspecting documents", requirements: "Generating requirements", groundability: "Groundability analysis", indexing: "Indexing documents", definition: "Generating agent definition", evalgen: "Generating evaluations", evaluate: "Running evaluations", diagnose: "Diagnosing failures", optimize: "Optimizing", report: "Generating final report" } as Record<string, string>)[k], status: "pending", detail: "" }))} />
              </Panel>
            </>
          )}

          {j && (
            <>
              <Panel title={<span className="flex items-center gap-2">Build <span className="font-mono text-[12.5px]">{j.build}</span></span>}
                actions={<>
                  <Pill tone={j.status === "done" ? "ok" : j.status === "failed" ? "bad" : "info"} dot pulse={running}>{running ? (pending ? "waiting for input" : "running") : j.status}</Pill>
                  {j.status !== "running" && <Button size="xs" variant="outline" asChild><Link to={`/builds/${encodeURIComponent(j.build)}`}>Inspect artifacts</Link></Button>}
                </>}>
                <div className="flex items-center gap-3">
                  <Progress value={(done / 11) * 100} className="h-1.5 flex-1" />
                  <span className="font-mono text-[11.5px] text-muted-foreground">{done}/11 stages · {(j.usage?.total_tokens || 0).toLocaleString()} tokens · {((j.usage?.elapsed_s || 0) / 60).toFixed(1)} min</span>
                </div>
                {j.status === "failed" && (
                  <div className="mt-3 space-y-2">
                    <ErrorNote error={j.error} />
                    <div className="flex gap-2">
                      <Button size="sm" onClick={() => start(j.request)} disabled={!!blockers.find((b) => b.includes("offline"))}><RotateCcw />Retry build</Button>
                      <Button size="sm" variant="outline" onClick={reset}>Start over</Button>
                    </div>
                  </div>
                )}
                {j.status === "done" && j.result && (
                  <div className="mt-3 space-y-3">
                    <StatStrip>
                      <Stat label="Eval score (strict)" value={j.result.all.pass_rate} format="pct" hint={`${j.result.all.passed}/${j.result.all.n} cases`} />
                      <Stat label="Dev" value={j.result.dev.pass_rate} format="pct" />
                      <Stat label="Held-out" value={j.result.holdout.pass_rate} format="pct" hint="never shown to optimizer" />
                      <Stat label="Disputed tests" value={j.result.all.disputed_tests ?? 0} tone={j.result.all.disputed_tests ? "warn" : undefined} />
                    </StatStrip>
                    <div className="flex flex-wrap gap-2">
                      <Button size="sm" asChild><Link to={`/evals/${encodeURIComponent(j.build)}`}>Open Evaluation Lab</Link></Button>
                      <Button size="sm" variant="outline" asChild><Link to={`/trace/${encodeURIComponent(j.build)}`}>Optimization trace</Link></Button>
                      <Button size="sm" variant="outline" asChild><Link to={`/playground/${encodeURIComponent(j.build)}`}>Test in playground</Link></Button>
                      <Button size="sm" variant="outline" asChild><Link to={`/builds/${encodeURIComponent(j.build)}/report`}>Read report</Link></Button>
                    </div>
                  </div>
                )}
              </Panel>

              {pending?.kind === "questions" && <QuestionsForm key="q" jobId={jobId!} questions={pending.payload} />}
              {pending?.kind === "approve" && <ApprovalForm key="a" jobId={jobId!} req={pending.payload} />}

              <div className="grid gap-4 2xl:grid-cols-[400px_minmax(0,1fr)]">
                <Panel title="Stages" flush><StageList stages={stages} waitingKey={pending ? (pending.kind === "questions" ? "requirements" : "groundability") : undefined} /></Panel>
                <Panel flush className="min-w-0">
                  <Tabs defaultValue="requirements" className="gap-0">
                    <TabsList variant="line" className="w-full justify-start overflow-x-auto border-b border-border px-3">
                      <TabsTrigger value="requirements">Requirements</TabsTrigger>
                      <TabsTrigger value="ground">Groundability</TabsTrigger>
                      <TabsTrigger value="docs">Documents</TabsTrigger>
                      <TabsTrigger value="def">Definition</TabsTrigger>
                      <TabsTrigger value="eval">Evaluation</TabsTrigger>
                      <TabsTrigger value="log">Log <span className="ml-1 text-muted-foreground">{events.length}</span></TabsTrigger>
                    </TabsList>
                    <TabsContent value="requirements" className="p-4"><RequirementsView req={live.requirements} /></TabsContent>
                    <TabsContent value="ground" className="p-0"><GroundabilityTable req={live.requirements} /></TabsContent>
                    <TabsContent value="docs" className="p-4">
                      {live.documents ? (
                        <Table><TableHeader><TableRow className="hover:bg-transparent"><TableHead>Document</TableHead><TableHead>Kind</TableHead><TableHead className="text-right">Words</TableHead><TableHead className="text-right">Pages / rows</TableHead></TableRow></TableHeader>
                          <TableBody>{live.documents.map((d: any) => <TableRow key={d.id}><TableCell className="font-mono text-[12px]">{d.name}</TableCell><TableCell>{d.kind}</TableCell><TableCell className="text-right tabular">{d.words}</TableCell><TableCell className="text-right tabular">{d.pages ?? d.rows ?? "–"}</TableCell></TableRow>)}</TableBody></Table>
                      ) : <Empty title="Not inspected yet" />}
                      {live.indexing && <Note className="mt-3">{live.indexing.rationale} → {live.indexing.chunks} chunks indexed.</Note>}
                    </TabsContent>
                    <TabsContent value="def" className="p-4">
                      {live.tools ? (
                        <Table><TableHeader><TableRow className="hover:bg-transparent"><TableHead>Tool</TableHead><TableHead>Decision</TableHead><TableHead>Rule</TableHead></TableRow></TableHeader>
                          <TableBody>{live.tools.map((t: any) => <TableRow key={t.tool}><TableCell>{TOOL_LABEL[t.tool]}</TableCell><TableCell><Pill tone={t.attach ? "ok" : "muted"}>{t.attach ? "attached" : "not attached"}</Pill></TableCell><TableCell className="text-xs text-muted-foreground">{t.rule}</TableCell></TableRow>)}</TableBody></Table>
                      ) : <Empty title="Definition not generated yet" />}
                    </TabsContent>
                    <TabsContent value="eval" className="p-4 space-y-3">
                      {live.evalset ? (
                        <>
                          <KV rows={[["Cases kept", live.evalset.n], ["Rejected by verification", live.evalset.rejected],
                            ["By category", Object.entries(live.evalset.counts).map(([k, v]) => `${k} ${v}`).join(" · ")]]} />
                          {(live.iterations || []).length > 0 && (
                            <Table><TableHeader><TableRow className="hover:bg-transparent"><TableHead>Iteration</TableHead><TableHead>Decision</TableHead><TableHead className="text-right">Dev</TableHead><TableHead className="text-right">Held-out</TableHead><TableHead className="text-right">All</TableHead></TableRow></TableHeader>
                              <TableBody>{live.iterations.map((it: any) => <TableRow key={it.iteration}><TableCell>{it.iteration}</TableCell><TableCell>{it.decision}</TableCell><TableCell className="text-right tabular">{pct(it.scores.dev.pass_rate)}</TableCell><TableCell className="text-right tabular">{pct(it.scores.holdout.pass_rate)}</TableCell><TableCell className="text-right tabular">{pct(it.scores.all.pass_rate)}</TableCell></TableRow>)}</TableBody></Table>
                          )}
                        </>
                      ) : <Empty title="No eval set yet" />}
                    </TabsContent>
                    <TabsContent value="log" className="p-0">
                      <div className="border-b border-border p-2"><Input value={logFilter} onChange={(e) => setLogFilter(e.target.value)} placeholder="Filter log lines…" className="h-7" /></div>
                      <LogView events={events} filter={logFilter} />
                    </TabsContent>
                  </Tabs>
                </Panel>
              </div>
            </>
          )}
        </div>
      </div>

      <SideDrawer open={!!preview} onOpenChange={(o) => !o && setPreview(null)} title={preview?.name ?? ""} sub={preview ? `${preview.kind} · ${size(preview.size)} · first 600 characters of extracted text` : ""}>
        {preview && <div className="space-y-3"><KV rows={[["Kind", preview.kind], ["Words", preview.words], ["Chunks (default chunking)", preview.chunks], ["SHA-256", <span className="font-mono">{preview.sha256}</span>],
          ...(preview.columns ? [["Columns", preview.columns.join(", ")] as [string, string]] : [])]} />
          <div className="overflow-hidden rounded-md border border-border"><CodeBlock>{preview.preview || ""}</CodeBlock></div>
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><FileText className="size-3.5" />This is exactly the text the factory will index; check it before building if a PDF looks odd.</p>
        </div>}
      </SideDrawer>
    </>
  )
}
