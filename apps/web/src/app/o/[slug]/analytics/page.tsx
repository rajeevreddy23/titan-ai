import type { Metadata } from "next";
import Link from "next/link";
import { Card, CardHeader } from "@/components/ui/card";
import { Select } from "@/components/ui/field";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { BarChart } from "@/components/titan/bar-chart";
import { Stat } from "@/components/titan/status";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { DEPARTMENTS, departmentLabel, formatDuration, formatTokens, type Agent, type Analytics, type Project } from "@/lib/titan";

export const metadata: Metadata = { title: "Analytics" };

const RANGES = [7, 30, 90];

function dayLabel(day: string) {
  return new Intl.DateTimeFormat("en", { month: "short", day: "numeric", timeZone: "UTC" }).format(new Date(`${day}T00:00:00Z`));
}

/** Fill missing days with zero so gaps read as "no activity", not as missing axis ticks. */
function series<T extends { day: string }>(rows: T[], days: number, pick: (row: T | undefined) => { value: number; detail?: string }) {
  const byDay = new Map(rows.map((r) => [r.day, r]));
  const out = [];
  const today = new Date();
  for (let i = days - 1; i >= 0; i--) {
    const d = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate() - i));
    const key = d.toISOString().slice(0, 10);
    out.push({ label: dayLabel(key), ...pick(byDay.get(key)) });
  }
  return out;
}

export default async function AnalyticsPage({ params, searchParams }: PageProps<"/o/[slug]/analytics">) {
  const { slug } = await params;
  const sp = await searchParams;
  const one = (v: string | string[] | undefined) => (typeof v === "string" && v ? v : undefined);
  const days = RANGES.includes(Number(sp.days)) ? Number(sp.days) : 30;
  const department = one(sp.department);
  const project = one(sp.project_id);
  const agent = one(sp.agent_id);
  const base = `/organizations/${encodeURIComponent(slug)}`;
  const query = new URLSearchParams({ days: String(days) });
  if (department) query.set("department", department);
  if (project) query.set("project_id", project);
  if (agent) query.set("agent_id", agent);
  const [data, projects, agents] = await Promise.all([
    api<Analytics>(`${base}/analytics?${query}`),
    api<Project[]>(`${base}/projects`),
    api<Agent[]>(`${base}/agents`),
  ]);
  const usage = data.usage;
  const totalTokens = usage.input_tokens + usage.output_tokens;
  const deptMax = Math.max(1, ...data.departments.map((d) => d.tasks));

  return (
    <>
      <PageHeader title="Analytics" description="Measured from real tasks and model usage records. Costs are estimates from configured model prices." />

      <form className="mb-6 flex flex-wrap items-center gap-2">
        <div className="flex rounded-lg border border-line p-0.5">
          {RANGES.map((r) => (
            <Link
              key={r}
              href={`/o/${slug}/analytics?${new URLSearchParams({ ...Object.fromEntries(query), days: String(r) })}`}
              className={cn("rounded-md px-3 py-1 text-[12.5px]", r === days ? "bg-surface-3 text-fg" : "text-muted hover:text-fg")}
            >
              {r}d
            </Link>
          ))}
        </div>
        <input type="hidden" name="days" value={days} />
        <div className="w-48"><Select name="department" defaultValue={department ?? ""} className="h-8 text-[13px]" aria-label="Department">
          <option value="">All departments</option>
          {DEPARTMENTS.map((d) => (
            <option key={d.value} value={d.value}>
              {d.label}
            </option>
          ))}
        </Select></div>
        <div className="w-48"><Select name="project_id" defaultValue={project ?? ""} className="h-8 text-[13px]" aria-label="Project">
          <option value="">All projects</option>
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </Select></div>
        <div className="w-48"><Select name="agent_id" defaultValue={agent ?? ""} className="h-8 text-[13px]" aria-label="Employee">
          <option value="">All employees</option>
          {agents.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </Select></div>
        <Button size="sm" variant="secondary" type="submit">
          Apply
        </Button>
      </form>

      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Tasks" value={data.tasks.total} hint={`${data.tasks.completed} completed · ${data.tasks.failed} failed · ${data.tasks.active} active`} />
        <Stat
          label="Success rate"
          value={data.tasks.success_rate === null ? "—" : `${Math.round(data.tasks.success_rate * 100)}%`}
          hint="Completed ÷ finished tasks"
        />
        <Stat label="Avg. completion time" value={formatDuration(data.tasks.avg_seconds)} hint={`${data.objectives.completed ?? 0} of ${data.objectives.total ?? 0} objectives completed`} />
        <Stat
          label="Estimated cost"
          value={usage.estimated_cost_usd === null ? "—" : `$${usage.estimated_cost_usd.toFixed(2)}`}
          hint={`${formatTokens(totalTokens)} tokens${usage.unpriced_calls ? ` · ${usage.unpriced_calls} calls without a configured price` : ""}`}
        />
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader title="Tasks per day" description="Hover a bar for completed and failed counts." />
          <div className="px-5 py-4">
            <BarChart
              unit="tasks"
              data={series(data.daily, days, (r) => ({ value: r?.tasks ?? 0, detail: r ? `${r.completed} completed, ${r.failed} failed` : undefined }))}
            />
          </div>
        </Card>
        <Card>
          <CardHeader title="Tokens per day" description={`${formatTokens(usage.input_tokens)} input · ${formatTokens(usage.output_tokens)} output · ${usage.web_searches} web searches`} />
          <div className="px-5 py-4">
            <BarChart unit="tokens" data={series(data.daily_tokens, days, (r) => ({ value: r?.tokens ?? 0 }))} />
          </div>
        </Card>
        <Card>
          <CardHeader title="Department productivity" />
          <ul className="space-y-3 px-5 py-4">
            {data.departments.length === 0 ? <li className="text-[13px] text-muted">No tasks in this range.</li> : null}
            {data.departments.map((d) => (
              <li key={d.department} title={`${d.completed} of ${d.tasks} completed`}>
                <div className="mb-1 flex justify-between text-[12.5px]">
                  <span>{departmentLabel(d.department)}</span>
                  <span className="tabular-nums text-muted">
                    {d.completed}/{d.tasks}
                  </span>
                </div>
                <div className="h-2 rounded-full bg-surface-3">
                  <div className="h-full rounded-full bg-accent" style={{ width: `${(d.tasks / deptMax) * 100}%` }} />
                </div>
              </li>
            ))}
          </ul>
        </Card>
        <Card>
          <CardHeader title="Employee performance" />
          <div className="overflow-x-auto">
            <table className="w-full text-[13px]">
              <thead className="border-b border-line text-left text-[11.5px] uppercase tracking-wide text-subtle">
                <tr>
                  <th className="px-5 py-2.5 font-medium">Employee</th>
                  <th className="px-3 py-2.5 text-right font-medium">Tasks</th>
                  <th className="px-3 py-2.5 text-right font-medium">Success</th>
                  <th className="px-5 py-2.5 text-right font-medium">Avg. time</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.agents.map((a) => (
                  <tr key={a.id}>
                    <td className="px-5 py-2.5">{a.name}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{a.tasks}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{a.tasks ? `${Math.round((a.completed / a.tasks) * 100)}%` : "—"}</td>
                    <td className="px-5 py-2.5 text-right tabular-nums text-muted">{formatDuration(a.avg_seconds)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {data.agents.length === 0 ? <p className="px-5 py-4 text-[13px] text-muted">No tasks in this range.</p> : null}
          </div>
        </Card>
      </div>
    </>
  );
}
