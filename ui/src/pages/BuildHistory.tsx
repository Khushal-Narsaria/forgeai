import { Plus, Search } from "lucide-react"
import { useMemo, useState } from "react"
import { Link } from "react-router-dom"

import { Empty, ErrorNote, Loading, PageHeader, Panel, useBuilds } from "@/components/forge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { BuildTable } from "@/pages/Overview"

export function BuildHistory() {
  const q = useBuilds()
  const [text, setText] = useState("")
  const [status, setStatus] = useState("all")
  const [source, setSource] = useState("all")
  const rows = useMemo(() => (q.data || []).filter((b) => {
    if (status !== "all" && b.status !== status) return false
    if (source === "demo" && !b.source.startsWith("demo:")) return false
    if (source === "other" && b.source.startsWith("demo:")) return false
    const t = text.trim().toLowerCase()
    return !t || [b.id, b.agent, b.brief, b.tools.join(" ")].some((s) => s.toLowerCase().includes(t))
  }), [q.data, text, status, source])

  return (
    <>
      <PageHeader title="Build History" sub="Every factory run with its committed artifacts. Click a build to inspect it.">
        <Button size="sm" asChild><Link to="/new"><Plus />New build</Link></Button>
      </PageHeader>
      <div className="space-y-3 p-6">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-[320px] max-w-full">
            <Search className="absolute left-2.5 top-2 size-3.5 text-muted-foreground" />
            <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Search ID, agent, brief, tool…" className="h-8 pl-8" />
          </div>
          <Select value={status} onValueChange={setStatus}>
            <SelectTrigger size="sm" className="h-8 w-[160px]"><SelectValue /></SelectTrigger>
            <SelectContent>
              {["all", "passed", "needs review", "failed", "interrupted", "running"].map((s) => <SelectItem key={s} value={s}>{s === "all" ? "All statuses" : s}</SelectItem>)}
            </SelectContent>
          </Select>
          <Select value={source} onValueChange={setSource}>
            <SelectTrigger size="sm" className="h-8 w-[160px]"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All sources</SelectItem>
              <SelectItem value="demo">Demo builds</SelectItem>
              <SelectItem value="other">Uploads / CLI</SelectItem>
            </SelectContent>
          </Select>
          <span className="ml-auto text-xs text-muted-foreground">{rows.length} of {q.data?.length ?? 0} builds</span>
        </div>
        {q.error && <ErrorNote error={q.error} retry={() => q.refetch()} />}
        <Panel flush>
          {q.isLoading ? <Loading /> : rows.length ? <BuildTable builds={rows} /> : <Empty title="No builds match">Change the filters, or start a new build.</Empty>}
        </Panel>
        <p className="text-[11.5px] text-muted-foreground">
          Status rule: <b>passed</b> = every eval case passes (≥20 cases). <b>needs review</b> = failing cases, a disputed test to confirm, or fewer than 20 cases.
          <b> failed</b> = the pipeline raised an error (see the build's error log).
        </p>
      </div>
    </>
  )
}
