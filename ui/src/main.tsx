import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { createHashRouter, Navigate, RouterProvider, useRouteError } from "react-router-dom"
import { Toaster } from "sonner"

import { Shell } from "@/components/Shell"
import { TooltipProvider } from "@/components/ui/tooltip"
import "./index.css"
import { BuildDetail } from "@/pages/BuildDetail"
import { BuildHistory } from "@/pages/BuildHistory"
import { ConfigPage } from "@/pages/Config"
import { EvalLab } from "@/pages/EvalLab"
import { NewBuild } from "@/pages/NewBuild"
import { Overview } from "@/pages/Overview"
import { Playground } from "@/pages/Playground"
import { ToolRegistry } from "@/pages/Tools"
import { Trace } from "@/pages/Trace"

document.documentElement.classList.add("dark")

const qc = new QueryClient({ defaultOptions: { queries: { staleTime: 3000, retry: 1, refetchOnWindowFocus: false } } })

function RouteError() {
  const err = useRouteError()
  return (
    <div className="grid min-h-screen place-items-center bg-background p-6">
      <div className="max-w-lg rounded-lg border border-bad/30 bg-card p-5">
        <h1 className="text-[15px] font-semibold">This page hit an error</h1>
        <p className="mt-1 text-xs text-muted-foreground">The factory and its artifacts are unaffected; this is a display error.</p>
        <pre className="mt-3 whitespace-pre-wrap rounded bg-muted p-2 font-mono text-[11.5px] text-bad">{err instanceof Error ? err.message : String(err)}</pre>
        <div className="mt-4 flex gap-2">
          <a className="rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground" href="#/overview" onClick={() => setTimeout(() => location.reload(), 0)}>Back to overview</a>
          <button className="rounded-md border border-border px-3 py-1.5 text-xs" onClick={() => location.reload()}>Reload</button>
        </div>
      </div>
    </div>
  )
}

const router = createHashRouter([
  {
    path: "/", element: <Shell />, errorElement: <RouteError />, children: [
      { index: true, element: <Navigate to="/overview" replace /> },
      { path: "overview", element: <Overview /> },
      { path: "new", element: <NewBuild /> },
      { path: "builds", element: <BuildHistory /> },
      { path: "builds/:id", element: <BuildDetail /> },
      { path: "builds/:id/:tab", element: <BuildDetail /> },
      { path: "evals", element: <EvalLab /> },
      { path: "evals/:id", element: <EvalLab /> },
      { path: "trace", element: <Trace /> },
      { path: "trace/:id", element: <Trace /> },
      { path: "config", element: <ConfigPage /> },
      { path: "config/:id", element: <ConfigPage /> },
      { path: "config/:id/:tab", element: <ConfigPage /> },
      { path: "playground", element: <Playground /> },
      { path: "playground/:key", element: <Playground /> },
      { path: "tools", element: <ToolRegistry /> },
      { path: "*", element: <Navigate to="/overview" replace /> },
    ],
  },
])

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <TooltipProvider delayDuration={250}>
        <RouterProvider router={router} />
        <Toaster theme="dark" position="bottom-right" richColors closeButton />
      </TooltipProvider>
    </QueryClientProvider>
  </StrictMode>,
)
