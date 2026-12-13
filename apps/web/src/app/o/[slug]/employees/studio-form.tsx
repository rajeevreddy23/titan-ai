"use client";

import { useActionState } from "react";
import { Button } from "@/components/ui/button";
import { FormMessage, Input, Label, Select } from "@/components/ui/field";
import type { ActionResult } from "@/lib/api";
import { ACCESS_LABELS, DEPARTMENTS, type Agent, type AiModel, type Scope, type ToolInfo } from "@/lib/titan";
import { saveAgent } from "../workforce-actions";

const SCOPES: { value: Scope; label: string }[] = [
  { value: "organization", label: "Organization" },
  { value: "project", label: "Project" },
  { value: "agent", label: "Own memory" },
  { value: "user", label: "Requesting user" },
  { value: "task", label: "Current task" },
];

const textarea =
  "w-full rounded-lg border border-line bg-canvas/60 px-3 py-2 text-sm text-fg placeholder:text-subtle hover:border-line-strong focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20";

function Section({ title, description, children }: { title: string; description: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-6 border-b border-line py-6 last:border-0 md:grid-cols-[220px_1fr]">
      <div>
        <h3 className="text-sm font-semibold">{title}</h3>
        <p className="mt-1 text-[12.5px] text-muted">{description}</p>
      </div>
      <div className="space-y-4">{children}</div>
    </section>
  );
}

export function StudioForm({
  slug,
  agent,
  models,
  tools,
  disabled,
}: {
  slug: string;
  agent: Agent | null;
  models: AiModel[];
  tools: ToolInfo[];
  disabled: boolean;
}) {
  const [state, action, pending] = useActionState<ActionResult | null, FormData>(
    saveAgent.bind(null, slug, agent?.id ?? null),
    null,
  );
  const perm = (access: string) => agent?.permissions.find((p) => p.access === access);
  const defaultModel = agent?.model ?? models.find((m) => m.is_default)?.id ?? models[0]?.id;

  return (
    <form action={action}>
      <fieldset disabled={disabled || pending} className="disabled:opacity-80">
        <Section title="Identity" description="How the employee appears to your team and to Commander when it assigns work.">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <Label htmlFor="name">Name</Label>
              <Input id="name" name="name" required minLength={2} maxLength={80} defaultValue={agent?.name} />
            </div>
            <div>
              <Label htmlFor="designation">Role / designation</Label>
              <Input id="designation" name="designation" maxLength={120} defaultValue={agent?.designation} placeholder="Senior Research Analyst" />
            </div>
          </div>
          <div>
            <Label htmlFor="department">Department</Label>
            <Select id="department" name="department" defaultValue={agent?.department ?? "custom"}>
              {DEPARTMENTS.filter((d) => d.value !== "command").map((d) => (
                <option key={d.value} value={d.value}>
                  {d.label}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label htmlFor="description">Description</Label>
            <textarea id="description" name="description" rows={2} maxLength={2000} defaultValue={agent?.description} className={textarea} />
          </div>
        </Section>

        <Section title="Instructions" description="The system instructions this employee follows on every task. Be specific about standards and output format.">
          <textarea
            id="system_instructions"
            name="system_instructions"
            aria-label="System instructions"
            rows={10}
            required
            minLength={10}
            maxLength={20000}
            defaultValue={agent?.system_instructions}
            className={`${textarea} font-mono text-[13px]`}
          />
        </Section>

        <Section title="Model" description="Models without a configured provider key run in clearly labelled demo mode.">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <Label htmlFor="model">AI model</Label>
              <Select id="model" name="model" defaultValue={defaultModel}>
                {models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                    {m.available ? "" : " (no key configured)"}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <Label htmlFor="effort">Reasoning effort</Label>
              <Select id="effort" name="effort" defaultValue={agent?.effort ?? "medium"}>
                {["low", "medium", "high", "xhigh", "max"].map((e) => (
                  <option key={e} value={e}>
                    {e}
                  </option>
                ))}
              </Select>
            </div>
          </div>
        </Section>

        <Section title="Tools" description="Only checked tools are available to this employee. Read-only tools need no further permission.">
          <div className="grid gap-2 sm:grid-cols-2">
            {tools.map((t) => (
              <label key={t.name} className="flex cursor-pointer gap-3 rounded-lg border border-line p-3 hover:border-line-strong has-[:checked]:border-accent/50 has-[:checked]:bg-accent/5">
                <input type="checkbox" name="tools" value={t.name} defaultChecked={agent ? agent.tools.includes(t.name) : t.access === "read"} className="mt-0.5 accent-[var(--color-accent)]" />
                <span>
                  <span className="flex items-center gap-2 text-[13px] font-medium">
                    {t.label}
                    <span className="text-[10.5px] font-normal uppercase tracking-wide text-subtle">{ACCESS_LABELS[t.access]}</span>
                  </span>
                  <span className="mt-0.5 block text-[12px] text-muted">{t.description}</span>
                </span>
              </label>
            ))}
          </div>
        </Section>

        <Section title="Permissions" description="Employees are read-only by default. High-impact actions always require human approval.">
          {(["write", "external", "high_impact"] as const).map((access) => (
            <div key={access} className="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-lg border border-line px-4 py-3">
              <label className="flex items-center gap-2 text-[13px] font-medium">
                <input type="checkbox" name={`perm_${access}`} defaultChecked={!!perm(access)} className="accent-[var(--color-accent)]" />
                Allow {ACCESS_LABELS[access].toLowerCase()} actions
              </label>
              <label className="flex items-center gap-2 text-[12.5px] text-muted">
                <input
                  type="checkbox"
                  name={`approve_${access}`}
                  defaultChecked={access === "high_impact" || (perm(access)?.requires_approval ?? true)}
                  disabled={access === "high_impact"}
                  className="accent-[var(--color-accent)]"
                />
                Require approval{access === "high_impact" ? " (always)" : ""}
              </label>
            </div>
          ))}
        </Section>

        <Section title="Knowledge & limits" description="Which memory this employee may search, and hard limits on each task.">
          <div className="flex flex-wrap gap-2">
            {SCOPES.map((s) => (
              <label key={s.value} className="flex items-center gap-2 rounded-full border border-line px-3 py-1.5 text-[12.5px] has-[:checked]:border-accent/50 has-[:checked]:text-fg">
                <input
                  type="checkbox"
                  name="knowledge_scopes"
                  value={s.value}
                  defaultChecked={(agent?.knowledge_scopes ?? ["organization"]).includes(s.value)}
                  className="accent-[var(--color-accent)]"
                />
                {s.label}
              </label>
            ))}
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <Label htmlFor="max_steps">Max steps</Label>
              <Input id="max_steps" name="max_steps" type="number" min={1} max={50} defaultValue={agent?.max_steps ?? 12} />
            </div>
            <div>
              <Label htmlFor="max_execution_seconds">Time limit (seconds)</Label>
              <Input id="max_execution_seconds" name="max_execution_seconds" type="number" min={10} max={3600} defaultValue={agent?.max_execution_seconds ?? 300} />
            </div>
            <div>
              <Label htmlFor="max_tokens_per_task">Token limit per task</Label>
              <Input id="max_tokens_per_task" name="max_tokens_per_task" type="number" min={1000} max={5000000} step={1000} defaultValue={agent?.max_tokens_per_task ?? 200000} />
            </div>
          </div>
          <label className="flex items-center gap-2 text-[13px]">
            <input type="checkbox" name="is_active" defaultChecked={agent?.is_active ?? true} className="accent-[var(--color-accent)]" />
            Active (Commander may assign work to this employee)
          </label>
        </Section>
      </fieldset>
      {!disabled ? (
        <div className="sticky bottom-0 -mx-1 flex items-center justify-end gap-3 border-t border-line bg-canvas/90 px-1 py-4 backdrop-blur">
          <FormMessage result={state} />
          <Button type="submit" disabled={pending}>
            {pending ? "Saving…" : agent ? "Save changes" : "Create employee"}
          </Button>
        </div>
      ) : null}
    </form>
  );
}
