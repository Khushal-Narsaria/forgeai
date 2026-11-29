/* eslint-disable @typescript-eslint/no-explicit-any */
import { useQuery } from "@tanstack/react-query"
import { Eraser, FileText, Loader2, Send } from "lucide-react"
import { useEffect, useRef, useState } from "react"
import { Link, useNavigate, useParams } from "react-router-dom"

import { Empty, ErrorNote, KV, Loading, PageHeader, Panel, Pill, StatusBadge } from "@/components/forge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { api } from "@/lib/api"
import { pct, size, TOOL_LABEL } from "@/lib/format"
import { cn } from "@/lib/utils"

type Msg = { role: "user"; text: string } | { role: "bot"; res: any } | { role: "error"; text: string }

function BotMessage({ res }: { res: any }) {
  const [open, setOpen] = useState<string | null>(null)
  const used = (res.sources || []).filter((s: any) => res.citations.includes(s.label))
  return (
    <div className={cn("max-w-[88%] self-start rounded-lg rounded-bl-sm border px-3.5 py-2.5", res.refused ? "border-warn/40 bg-warn/5" : "border-border bg-muted/40")}>
      {res.refused && <Pill tone="warn" className="mb-1.5">declined: not supported by the documents</Pill>}
      <p className="m-0 whitespace-pre-wrap leading-relaxed">{res.answer}</p>
      {res.tool_calls?.map((c: any) => (
        <pre key={c.label} className="m-0 mt-2 whitespace-pre-wrap rounded bg-[oklch(0.13_0.012_255)] p-2 font-mono text-[11.5px] text-foreground/80">{c.label} {c.tool}({JSON.stringify(c.args)}){"\n"}→ {c.result}</pre>
      ))}
      {used.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {used.map((s: any) => (
            <button key={s.label} onClick={() => setOpen(open === s.label ? null : s.label)}
              className={cn("inline-flex h-5 items-center gap-1 rounded border px-1.5 text-[11.5px]", open === s.label ? "border-info text-info" : "border-border text-muted-foreground hover:text-foreground")}>
              <FileText className="size-3" />{s.label} · {s.doc}{s.heading ? ` › ${s.heading}` : ""}
            </button>
          ))}
        </div>
      )}
      {open && <div className="mt-2 rounded border-l-2 border-info bg-background/40 p-2 text-xs text-muted-foreground">{used.find((s: any) => s.label === open)?.text}</div>}
      <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-muted-foreground">
        <span>{res.sources.length} chunks retrieved</span><span>· {res.latency_ms} ms</span>
        {res.contract?.violations?.length ? <span className="text-warn">· contract: {res.contract.violations.join("; ")}</span> : <span className="text-ok">· contract ok</span>}
        {res.contract?.rechecked_refusal && <span>· answered after refusal re-check</span>}
      </div>
    </div>
  )
}

export function Playground() {
  const { key } = useParams()
  const nav = useNavigate()
  const agents = useQuery({ queryKey: ["agents"], queryFn: api.agents })
  const sel = key || agents.data?.[0]?.key
  useEffect(() => { if (!key && sel) nav(`/playground/${encodeURIComponent(sel)}`, { replace: true }) }, [key, sel, nav])
  const def = useQuery({ queryKey: ["agentdef", sel], queryFn: () => api.agentDefinition(sel!), enabled: !!sel })
  const evals = useQuery({ queryKey: ["evals", sel], queryFn: () => api.evals(sel!), enabled: !!sel && !sel.startsWith("demo:"), retry: false })
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [input, setInput] = useState("")
  const [busy, setBusy] = useState(false)
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => { setMsgs([]) }, [sel])
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }) }, [msgs.length, busy])

  const history = () => msgs.flatMap((m) => m.role === "user" ? [{ role: "user", content: m.text }] : m.role === "bot" ? [{ role: "assistant", content: m.res.answer }] : [])
  const send = async (text?: string) => {
    const q = (text ?? input).trim()
    if (!q || busy || !sel) return
    setInput("")
    setMsgs((m) => [...m, { role: "user", text: q }])
    setBusy(true)
    try {
      const res = await api.chat(sel, q, history())
      setMsgs((m) => [...m, { role: "bot", res }])
    } catch (e) {
      setMsgs((m) => [...m, { role: "error", text: (e as Error).message }])
    }
    setBusy(false)
  }

  const d = def.data
  const current = (agents.data || []).find((a) => a.key === sel)
  const samples: string[] = evals.data ? Object.values((evals.data.rows as any[]).reduce((acc: any, r: any) => { acc[r.category] ||= r.question; return acc }, {})).slice(0, 4) as string[] : []

  return (
    <>
      <PageHeader title="Agent Playground" sub="Chat with a generated agent. Same runtime, retrieval, tools and output contract the evals used.">
        <Select value={sel} onValueChange={(v) => nav(`/playground/${encodeURIComponent(v)}`)}>
          <SelectTrigger size="sm" className="h-8 w-full min-w-0 sm:w-auto sm:min-w-[300px]"><SelectValue placeholder="Choose an agent" /></SelectTrigger>
          <SelectContent>{(agents.data || []).map((a) => <SelectItem key={a.key} value={a.key}><span className="font-mono text-[12px]">{a.key}</span><span className="ml-2 text-muted-foreground">{a.source === "factory" ? a.title : "hand-written baseline"}</span></SelectItem>)}</SelectContent>
        </Select>
      </PageHeader>
      <div className="grid gap-4 p-6 xl:h-[calc(100vh-56px)] xl:grid-cols-[320px_minmax(0,1fr)]">
        <div className="min-h-0 space-y-4 overflow-auto">
          {def.isLoading && <Loading />}
          {def.error && <ErrorNote error={def.error} />}
          {!sel && !agents.isLoading && <Panel><Empty title="No agents yet" action={<Button size="sm" asChild><Link to="/new">Build one</Link></Button>} /></Panel>}
          {d && (
            <>
              <Panel title="Agent">
                <div className="mb-2 font-medium">{d.title}</div>
                <div className="mb-3 flex flex-wrap gap-1.5">{current?.status && <StatusBadge status={current.status} />}{current?.score !== null && current?.score !== undefined && <Pill tone="info">eval {pct(current.score)}</Pill>}
                  {sel?.startsWith("demo:") && <Pill tone="violet">hand-written baseline</Pill>}</div>
                <p className="m-0 text-xs text-muted-foreground">{d.scope.summary}</p>
              </Panel>
              <Panel title="Attached tools">
                {d.tools.length ? d.tools.map((t: any) => <div key={t.name} className="mb-1.5"><Pill tone="info">{TOOL_LABEL[t.name]}</Pill><div className="mt-0.5 text-[11.5px] text-muted-foreground">{t.reason}</div></div>)
                  : <span className="text-xs text-muted-foreground">None. The factory found no need for tools in this brief.</span>}
              </Panel>
              <Panel title={`Document sources (${d._documents.length})`}>
                {d._documents.map((f: any) => <div key={f.name} className="flex justify-between border-b border-border py-1 text-xs last:border-0"><span className="truncate font-mono">{f.name}</span><span className="shrink-0 text-muted-foreground">{size(f.size)}</span></div>)}
              </Panel>
              <Panel title="Configuration">
                <KV rows={[["Retrieval", `BM25 · top_k ${d.knowledge.retrieval.top_k}${d.knowledge.retrieval.query_rewrite ? " · rewrite" : ""}`], ["Chunks", `${d.knowledge.chunking.chunk_words} w / ${d.knowledge.chunking.overlap_words} overlap`],
                  ["Prompt patches", d.prompt_patches.length], ["Number check", d.output_contract.enforce_number_check ? "enforced" : "reported"], ["Model", <span className="font-mono">{d.generation.model}</span>]]} />
                {!sel?.startsWith("demo:") && <Button size="xs" variant="outline" className="mt-3" asChild><Link to={`/config/${encodeURIComponent(sel!)}`}>Open full configuration</Link></Button>}
              </Panel>
            </>
          )}
        </div>

        <section className="flex min-h-[560px] flex-col rounded-lg border border-border bg-card xl:min-h-0">
          <div className="flex items-center gap-2 border-b border-border px-4 py-2">
            <h2 className="text-[13px] font-semibold">Conversation</h2><span className="text-xs text-muted-foreground">{msgs.filter((m) => m.role === "user").length} turns</span>
            <Button size="xs" variant="ghost" className="ml-auto" onClick={() => setMsgs([])} disabled={!msgs.length || busy}><Eraser />Clear conversation</Button>
          </div>
          <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-auto p-4">
            {!msgs.length && (
              <Empty title="Ask anything in this agent's scope">
                Answers cite the document chunks they used. Out-of-scope questions should be declined, not guessed.
                {samples.length > 0 && <div className="mt-3 flex flex-wrap justify-center gap-1.5">{samples.map((s) => <Button key={s} size="xs" variant="outline" className="h-auto max-w-[320px] whitespace-normal py-1 text-left" onClick={() => send(s)}>{s}</Button>)}</div>}
                {samples.length > 0 && <div className="mt-2 text-[11px]">Samples are questions from this build's generated eval set.</div>}
              </Empty>
            )}
            {msgs.map((m, i) => m.role === "user"
              ? <div key={i} className="max-w-[80%] self-end rounded-lg rounded-br-sm border border-info/30 bg-info/15 px-3.5 py-2">{m.text}</div>
              : m.role === "bot" ? <BotMessage key={i} res={m.res} />
              : <div key={i} className="self-start"><ErrorNote error={m.text} /></div>)}
            {busy && <div className="flex items-center gap-2 self-start text-xs text-muted-foreground"><Loader2 className="size-3.5 animate-spin" />retrieving, planning tools, answering…</div>}
            <div ref={end} />
          </div>
          <form className="flex gap-2 border-t border-border p-3" onSubmit={(e) => { e.preventDefault(); send() }}>
            <Input value={input} onChange={(e) => setInput(e.target.value)} placeholder={sel ? "Ask the agent…" : "Choose an agent first"} disabled={!sel || busy} className="h-9" />
            <Button type="submit" disabled={!input.trim() || busy || !sel} className="h-9"><Send />Send</Button>
          </form>
        </section>
      </div>
    </>
  )
}
