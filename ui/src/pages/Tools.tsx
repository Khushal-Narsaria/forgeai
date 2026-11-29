/* eslint-disable @typescript-eslint/no-explicit-any */
import { useQuery } from "@tanstack/react-query"
import { Loader2, Play } from "lucide-react"
import { useState } from "react"
import { Link } from "react-router-dom"

import { ErrorNote, KV, Loading, Note, PageHeader, Panel, Pill, SideDrawer, useBuilds } from "@/components/forge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { api } from "@/lib/api"

function TryTool({ tool }: { tool: any }) {
  const builds = useBuilds()
  const csvBuilds = (builds.data || []).filter((b) => b.tools.includes("csv_lookup"))
  const [args, setArgs] = useState<Record<string, string>>({})
  const [build, setBuild] = useState<string | undefined>(csvBuilds[0]?.id)
  const [out, setOut] = useState<{ result: string; ms: number } | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const run = async () => {
    setBusy(true); setErr(null)
    try { setOut(await api.tryTool(tool.name, args, build)) } catch (e) { setErr((e as Error).message) }
    setBusy(false)
  }
  return (
    <div className="space-y-2">
      {tool.name === "csv_lookup" && (
        csvBuilds.length ? (
          <Select value={build} onValueChange={setBuild}><SelectTrigger size="sm" className="h-8 w-full"><SelectValue placeholder="Build whose CSV tables to search" /></SelectTrigger>
            <SelectContent>{csvBuilds.map((b) => <SelectItem key={b.id} value={b.id}>{b.id}</SelectItem>)}</SelectContent></Select>
        ) : <Note>No build has CSV tables attached yet.</Note>
      )}
      {Object.keys(tool.args).map((a) => (
        <div key={a}><div className="mb-0.5 font-mono text-[11.5px] text-muted-foreground">{a}: {tool.args[a]}</div>
          <Input value={args[a] || ""} onChange={(e) => setArgs({ ...args, [a]: e.target.value })} className="h-8" /></div>
      ))}
      <Button size="sm" onClick={run} disabled={busy || (tool.name === "csv_lookup" && !build)}>{busy ? <Loader2 className="animate-spin" /> : <Play />}Run tool</Button>
      {tool.network && <p className="text-[11px] text-muted-foreground">Calls the public open-meteo API over the network.</p>}
      {err && <ErrorNote error={err} />}
      {out && <pre className="m-0 whitespace-pre-wrap rounded-md bg-[oklch(0.13_0.012_255)] p-2.5 font-mono text-[12px]">{out.result}{"\n"}<span className="text-muted-foreground">({out.ms} ms)</span></pre>}
    </div>
  )
}

export function ToolRegistry() {
  const q = useQuery({ queryKey: ["tools"], queryFn: api.tools })
  const [open, setOpen] = useState<any>(null)
  return (
    <>
      <PageHeader title="Tool Registry" sub="The four tools the factory can attach. An agent gets a tool only when the brief needs it." />
      <div className="space-y-4 p-6">
        {q.error && <ErrorNote error={q.error} />}
        {q.isLoading && <Loading />}
        {q.data && (
          <Panel flush>
            <Table>
              <TableHeader><TableRow className="hover:bg-transparent"><TableHead className="pl-4">Tool</TableHead><TableHead>Category</TableHead><TableHead>Description</TableHead><TableHead>Status</TableHead>
                <TableHead>Attached to</TableHead><TableHead className="text-right">Calls in final evals</TableHead><TableHead className="pr-4" /></TableRow></TableHeader>
              <TableBody>{q.data.map((t) => (
                <TableRow key={t.name} className="cursor-pointer" onClick={() => setOpen(t)}>
                  <TableCell className="pl-4"><div className="font-medium">{t.label}</div><div className="font-mono text-[11.5px] text-muted-foreground">{t.name}</div></TableCell>
                  <TableCell>{t.category}</TableCell>
                  <TableCell className="max-w-[360px] whitespace-normal text-xs text-muted-foreground">{t.description}</TableCell>
                  <TableCell><Pill tone="ok" dot>{t.status}</Pill>{t.network && <Pill className="ml-1">network</Pill>}</TableCell>
                  <TableCell className="text-xs">{t.attached_to.length ? <span>{t.attached_to.length} build{t.attached_to.length > 1 ? "s" : ""}</span> : <span className="text-muted-foreground">none</span>}
                    <div className="text-muted-foreground">rejected in {t.not_attached.length}</div></TableCell>
                  <TableCell className="text-right tabular">{t.eval_calls}</TableCell>
                  <TableCell className="pr-4 text-right"><Button size="xs" variant="ghost">Inspect</Button></TableCell>
                </TableRow>
              ))}</TableBody>
            </Table>
          </Panel>
        )}
        <Note>Selection is a two-signal gate: the model votes (and must quote the brief), and the brief must contain the tool's evidence terms. Rejected requests (e.g. “predict failures”) can't pull a tool in. CSV lookup also requires a CSV document. Weather requires an explicit weather/sea-state mention.</Note>
      </div>
      <SideDrawer open={!!open} onOpenChange={(o) => !o && setOpen(null)} title={open?.label ?? ""} sub={open ? `${open.category} · ${open.name}` : ""}>
        {open && (
          <div className="space-y-5">
            <KV rows={[["Description", open.description], ["Needed when", open.needed_when], ["Not needed when", open.not_needed_when],
              ["Arguments", Object.keys(open.args).length ? Object.entries(open.args).map(([k, v]) => <div key={k}><span className="font-mono">{k}</span>: <span className="text-muted-foreground">{String(v)}</span></div>) : "none"],
              ["Evidence terms", <div className="flex flex-wrap gap-1">{open.evidence_terms.map((e: string) => <Pill key={e}>{e}</Pill>)}</div>],
              ["Requires CSV", open.requires_csv ? "yes" : "no"]]} />
            <div>
              <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Usage across builds</h3>
              {open.attached_to.map((b: string) => <div key={b} className="text-xs"><Pill tone="ok">attached</Pill> <Link className="font-mono text-info" to={`/config/${encodeURIComponent(b)}/tools`}>{b}</Link></div>)}
              {open.not_attached.map((r: any) => <div key={r.build} className="mt-1 text-xs"><Pill>not attached</Pill> <Link className="font-mono text-info" to={`/config/${encodeURIComponent(r.build)}/tools`}>{r.build}</Link> <span className="text-muted-foreground">· {r.rule}</span></div>)}
            </div>
            <div>
              <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Try it</h3>
              <TryTool tool={open} />
            </div>
          </div>
        )}
      </SideDrawer>
    </>
  )
}
