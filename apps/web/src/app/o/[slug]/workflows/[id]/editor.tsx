"use client";

import "@xyflow/react/style.css";
import { useCallback, useMemo, useState, useTransition } from "react";
import {
  Background,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  addEdge,
  useEdgesState,
  useNodesState,
  type Connection,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import {
  Bell,
  Bot,
  Copy,
  Database,
  FileOutput,
  FileText,
  GitBranch,
  Globe,
  Play,
  Save,
  Search,
  ShieldCheck,
  Trash2,
  Zap,
  type LucideIcon,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input, Label, Select } from "@/components/ui/field";
import { cn } from "@/lib/cn";
import type { Agent } from "@/lib/titan";
import { deleteWorkflow, duplicateWorkflow, runWorkflow, saveWorkflow } from "../actions";
import type { NodeType, WorkflowDetail, WorkflowEdge, WorkflowNode } from "../types";

type NodeData = { type: NodeType; label: string; config: Record<string, unknown>; agentName?: string };
type StudioNode = Node<NodeData, "studio">;

const TYPES: { type: NodeType; label: string; icon: LucideIcon; hint: string; tone: string }[] = [
  { type: "trigger", label: "Trigger", icon: Zap, hint: "Where the run starts", tone: "text-violet" },
  { type: "agent", label: "AI employee", icon: Bot, hint: "Any employee does a task", tone: "text-accent" },
  { type: "research", label: "Research", icon: Search, hint: "Web research with sources", tone: "text-accent" },
  { type: "data", label: "Data analysis", icon: Database, hint: "Analyze datasets", tone: "text-accent" },
  { type: "document", label: "Document", icon: FileText, hint: "Write a deliverable", tone: "text-accent" },
  { type: "api", label: "API call", icon: Globe, hint: "HTTP request (non-GET needs approval)", tone: "text-[#5ad1c9]" },
  { type: "condition", label: "Condition", icon: GitBranch, hint: "Branch on previous output", tone: "text-warning" },
  { type: "approval", label: "Approval", icon: ShieldCheck, hint: "Wait for a manager", tone: "text-warning" },
  { type: "notification", label: "Notification", icon: Bell, hint: "Notify the team", tone: "text-success" },
  { type: "output", label: "Output", icon: FileOutput, hint: "Save the result as a file", tone: "text-success" },
];
const meta = (t: NodeType) => TYPES.find((x) => x.type === t) ?? TYPES[1];
const AGENT_TYPES: NodeType[] = ["agent", "research", "data", "document"];

const OPERATORS = [
  { value: "contains", label: "contains" },
  { value: "not_contains", label: "does not contain" },
  { value: "equals", label: "equals" },
  { value: "regex", label: "matches regex" },
  { value: "is_empty", label: "is empty" },
  { value: "not_empty", label: "is not empty" },
];

function subtitle(d: NodeData) {
  const c = d.config;
  switch (d.type) {
    case "condition":
      return `Output ${OPERATORS.find((o) => o.value === c.operator)?.label ?? "…"} ${c.operator === "is_empty" || c.operator === "not_empty" ? "" : `“${String(c.value ?? "")}”`}`;
    case "api":
      return `${String(c.method ?? "GET")} ${String(c.url ?? "no URL")}`;
    case "approval":
      return "Waits for a manager";
    case "notification":
      return String(c.title ?? "Notify team");
    case "output":
      return String(c.file_name ?? "result.md");
    case "trigger":
      return "Manual or scheduled";
    default:
      return d.agentName ?? (c.agent_template ? `Template: ${String(c.agent_template)}` : "Default employee");
  }
}

function StudioNodeView({ data, selected }: NodeProps<StudioNode>) {
  const m = meta(data.type);
  const Icon = m.icon;
  return (
    <div
      className={cn(
        "w-56 rounded-xl border bg-surface-2 px-3 py-2.5 shadow-lg shadow-black/30 transition-colors",
        selected ? "border-accent" : "border-line-strong",
      )}
    >
      {data.type !== "trigger" ? <Handle type="target" position={Position.Left} className="!size-2.5 !border-2 !border-surface !bg-subtle" /> : null}
      <div className="flex items-center gap-2">
        <Icon className={cn("size-4 shrink-0", m.tone)} />
        <p className="truncate text-[12.5px] font-medium text-fg">{data.label}</p>
      </div>
      <p className="mt-1 truncate text-[11px] text-subtle">{subtitle(data)}</p>
      {data.type === "condition" ? (
        <>
          <Handle id="true" type="source" position={Position.Right} style={{ top: "32%" }} className="!size-2.5 !border-2 !border-surface !bg-success" />
          <Handle id="false" type="source" position={Position.Right} style={{ top: "72%" }} className="!size-2.5 !border-2 !border-surface !bg-danger" />
          <span className="absolute -right-8 top-[22%] text-[9.5px] text-success">true</span>
          <span className="absolute -right-8 top-[62%] text-[9.5px] text-danger">false</span>
        </>
      ) : (
        <Handle type="source" position={Position.Right} className="!size-2.5 !border-2 !border-surface !bg-accent" />
      )}
    </div>
  );
}

const nodeTypes = { studio: StudioNodeView };

function toFlowEdge(e: WorkflowEdge): Edge {
  return {
    id: `${e.source_key}->${e.target_key}`,
    source: e.source_key,
    target: e.target_key,
    sourceHandle: e.branch ?? undefined,
    label: e.branch ?? undefined,
    markerEnd: { type: MarkerType.ArrowClosed },
    style: { stroke: e.branch === "true" ? "var(--color-success)" : e.branch === "false" ? "var(--color-danger)" : "var(--color-line-strong)", strokeWidth: 1.5 },
  };
}

const TIMEZONES = ["UTC", "Asia/Kolkata", "America/New_York", "America/Los_Angeles", "Europe/London", "Europe/Berlin", "Asia/Singapore", "Asia/Tokyo", "Australia/Sydney"];

export function WorkflowEditor({
  slug,
  workflow,
  agents,
  canEdit,
  canRun,
}: {
  slug: string;
  workflow: WorkflowDetail;
  agents: Agent[];
  canEdit: boolean;
  canRun: boolean;
}) {
  const agentName = useCallback((cfg: Record<string, unknown>) => agents.find((a) => a.id === cfg.agent_id)?.name, [agents]);
  const [nodes, setNodes, onNodesChange] = useNodesState<StudioNode>(
    workflow.nodes.map((n) => ({
      id: n.key,
      type: "studio",
      position: { x: n.position_x, y: n.position_y },
      data: { type: n.type, label: n.label, config: n.config ?? {}, agentName: agentName(n.config ?? {}) },
    })),
  );
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(workflow.edges.map(toFlowEdge));
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [name, setName] = useState(workflow.name);
  const [description, setDescription] = useState(workflow.description);
  const [status, setStatus] = useState(workflow.status);
  const [cron, setCron] = useState(workflow.schedule_cron ?? "");
  const [tz, setTz] = useState(workflow.schedule_timezone);
  const [dirty, setDirty] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [runInput, setRunInput] = useState("");
  const [pending, start] = useTransition();

  const selected = nodes.find((n) => n.id === selectedId) ?? null;
  const touch = () => {
    setDirty(true);
    setMessage(null);
  };

  const onConnect = useCallback(
    (c: Connection) => {
      if (!canEdit || c.source === c.target) return;
      const branch = c.sourceHandle === "true" || c.sourceHandle === "false" ? c.sourceHandle : null;
      setEdges((eds) => addEdge(toFlowEdge({ source_key: c.source, target_key: c.target, branch }), eds.filter((e) => !(e.source === c.source && e.target === c.target))));
      touch();
    },
    [canEdit, setEdges],
  );

  function addNode(type: NodeType) {
    const used = new Set(nodes.map((n) => n.id));
    let i = 1;
    while (used.has(`${type}_${i}`)) i++;
    const key = `${type}_${i}`;
    const maxX = Math.max(0, ...nodes.map((n) => n.position.x));
    const defaults: Record<string, unknown> =
      type === "condition" ? { operator: "contains", value: "" } : type === "api" ? { method: "GET", url: "https://" } : {};
    setNodes((ns) => [
      ...ns.map((n) => ({ ...n, selected: false })),
      { id: key, type: "studio", position: { x: maxX + 280, y: 80 + (ns.length % 3) * 40 }, selected: true, data: { type, label: meta(type).label, config: defaults } },
    ]);
    setSelectedId(key);
    touch();
  }

  function updateSelected(patch: Partial<NodeData> & { config?: Record<string, unknown> }) {
    if (!selected) return;
    setNodes((ns) =>
      ns.map((n) => {
        if (n.id !== selected.id) return n;
        const config = patch.config ? { ...n.data.config, ...patch.config } : n.data.config;
        return { ...n, data: { ...n.data, ...patch, config, agentName: agentName(config) } };
      }),
    );
    touch();
  }

  function removeSelected() {
    if (!selected) return;
    setNodes((ns) => ns.filter((n) => n.id !== selected.id));
    setEdges((es) => es.filter((e) => e.source !== selected.id && e.target !== selected.id));
    setSelectedId(null);
    touch();
  }

  const payload = useMemo(
    () => ({
      name: name.trim() || "Untitled workflow",
      description,
      status,
      schedule_cron: cron.trim() || null,
      schedule_timezone: tz,
      nodes: nodes.map<WorkflowNode>((n) => ({
        key: n.id,
        type: n.data.type,
        label: n.data.label || meta(n.data.type).label,
        config: n.data.config,
        position_x: Math.round(n.position.x),
        position_y: Math.round(n.position.y),
      })),
      edges: edges.map<WorkflowEdge>((e) => ({
        source_key: e.source,
        target_key: e.target,
        branch: e.sourceHandle === "true" || e.sourceHandle === "false" ? e.sourceHandle : null,
      })),
    }),
    [name, description, status, cron, tz, nodes, edges],
  );

  const save = () =>
    start(async () => {
      const r = await saveWorkflow(slug, workflow.id, payload);
      setMessage(r.ok ? { ok: true, text: "Saved" } : { ok: false, text: r.error });
      if (r.ok) setDirty(false);
    });

  const run = () =>
    start(async () => {
      const r = await runWorkflow(slug, workflow.id, runInput);
      if (r && !r.ok) setMessage({ ok: false, text: r.error });
    });

  const cfg = selected?.data.config ?? {};
  const field = (key: string) => String(cfg[key] ?? "");
  const textarea =
    "w-full rounded-lg border border-line bg-canvas/60 px-3 py-2 text-[13px] text-fg placeholder:text-subtle focus:border-accent focus:outline-none";

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-56 flex-1">
          <Label htmlFor="wf-name">Name</Label>
          <Input id="wf-name" value={name} disabled={!canEdit} maxLength={120} onChange={(e) => { setName(e.target.value); touch(); }} />
        </div>
        <div className="w-32">
          <Label htmlFor="wf-status">Status</Label>
          <Select id="wf-status" value={status} disabled={!canEdit} onChange={(e) => { setStatus(e.target.value as "draft" | "active"); touch(); }}>
            <option value="draft">Draft</option>
            <option value="active">Active</option>
          </Select>
        </div>
        <div className="w-44">
          <Label htmlFor="wf-cron">Schedule (cron)</Label>
          <Input id="wf-cron" value={cron} disabled={!canEdit} placeholder="0 9 * * 1-5" onChange={(e) => { setCron(e.target.value); touch(); }} />
        </div>
        <div className="w-44">
          <Label htmlFor="wf-tz">Time zone</Label>
          <Select id="wf-tz" value={tz} disabled={!canEdit} onChange={(e) => { setTz(e.target.value); touch(); }}>
            {(TIMEZONES.includes(tz) ? TIMEZONES : [tz, ...TIMEZONES]).map((z) => (
              <option key={z}>{z}</option>
            ))}
          </Select>
        </div>
        {canEdit ? (
          <div className="flex gap-2">
            <Button onClick={save} disabled={pending || !dirty}>
              <Save className="size-4" /> {pending ? "Saving…" : dirty ? "Save" : "Saved"}
            </Button>
            <Button variant="secondary" disabled={pending} onClick={() => start(async () => { await duplicateWorkflow(slug, workflow.id); })} aria-label="Duplicate workflow">
              <Copy className="size-4" />
            </Button>
            <Button
              variant="danger"
              disabled={pending}
              aria-label="Delete workflow"
              onClick={() => {
                if (confirm("Delete this workflow? Past runs stay in the Task Manager.")) start(async () => { await deleteWorkflow(slug, workflow.id); });
              }}
            >
              <Trash2 className="size-4" />
            </Button>
          </div>
        ) : null}
      </div>
      <Input value={description} disabled={!canEdit} placeholder="What this workflow is for" aria-label="Description" onChange={(e) => { setDescription(e.target.value); touch(); }} />
      {message ? <p className={cn("text-[13px]", message.ok ? "text-success" : "text-danger")}>{message.text}</p> : null}
      {status === "active" && cron && workflow.next_run_at && !dirty ? (
        <p className="text-[12.5px] text-muted">Next scheduled run: {new Date(workflow.next_run_at).toLocaleString()}</p>
      ) : null}

      {canEdit ? (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="mr-1 text-[11px] font-semibold uppercase tracking-wider text-subtle">Add node</span>
          {TYPES.map((t) => (
            <button
              key={t.type}
              onClick={() => addNode(t.type)}
              title={t.hint}
              className="flex items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 py-1.5 text-[12.5px] transition-colors hover:border-line-strong hover:bg-surface-2"
            >
              <t.icon className={cn("size-3.5", t.tone)} />
              {t.label}
            </button>
          ))}
        </div>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-[1fr_300px]">
        <div className="h-[620px] overflow-hidden rounded-xl border border-line bg-canvas">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            onNodesChange={(changes) => {
              onNodesChange(changes);
              if (changes.getByType("position").some((c) => c.dragging === false) || changes.getByType("remove").length > 0) touch();
            }}
            onEdgesChange={(changes) => {
              onEdgesChange(changes);
              if (changes.getByType("remove").length > 0) touch();
            }}
            onConnect={onConnect}
            onSelectionChange={({ nodes: sel }) => setSelectedId(sel[0]?.id ?? null)}
            nodesDraggable={canEdit}
            nodesConnectable={canEdit}
            deleteKeyCode={canEdit ? ["Backspace", "Delete"] : null}
            forceColorMode="dark"
            style={{ background: "var(--color-canvas)" }}
            fitView
            minZoom={0.2}
            fitViewOptions={{ padding: 0.2 }}
            proOptions={{ hideAttribution: true }}
          >
            <Background gap={20} color="rgb(148 163 184 / 0.12)" />
            <Controls showInteractive={false} />
          </ReactFlow>
        </div>

        <div className="space-y-4">
          <div className="rounded-xl border border-line bg-surface p-4">
            {selected ? (
              <fieldset disabled={!canEdit} className="space-y-3">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-subtle">{meta(selected.data.type).label} node</p>
                <div>
                  <Label htmlFor="node-label">Label</Label>
                  <Input id="node-label" value={selected.data.label} maxLength={120} onChange={(e) => updateSelected({ label: e.target.value })} />
                </div>
                {AGENT_TYPES.includes(selected.data.type) ? (
                  <>
                    <div>
                      <Label htmlFor="node-agent">Employee</Label>
                      <Select id="node-agent" value={field("agent_id")} onChange={(e) => updateSelected({ config: { agent_id: e.target.value || undefined } })}>
                        <option value="">{cfg.agent_template ? `Template: ${String(cfg.agent_template)}` : "Default for this node type"}</option>
                        {agents.filter((a) => a.is_active).map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.name}
                          </option>
                        ))}
                      </Select>
                    </div>
                    <div>
                      <Label htmlFor="node-instr">Instructions</Label>
                      <textarea id="node-instr" rows={5} className={textarea} value={field("instructions")} placeholder="Use {{input}} for the run input" onChange={(e) => updateSelected({ config: { instructions: e.target.value } })} />
                    </div>
                    <div>
                      <Label htmlFor="node-expected">Expected output</Label>
                      <Input id="node-expected" value={field("expected_output")} onChange={(e) => updateSelected({ config: { expected_output: e.target.value } })} />
                    </div>
                  </>
                ) : null}
                {selected.data.type === "condition" ? (
                  <>
                    <p className="text-[12px] text-muted">Checks the combined output of the previous nodes. Connect the green handle for true and the red one for false.</p>
                    <Select aria-label="Operator" value={field("operator")} onChange={(e) => updateSelected({ config: { operator: e.target.value } })}>
                      {OPERATORS.map((o) => (
                        <option key={o.value} value={o.value}>
                          {o.label}
                        </option>
                      ))}
                    </Select>
                    {cfg.operator !== "is_empty" && cfg.operator !== "not_empty" ? (
                      <Input aria-label="Value" value={field("value")} placeholder="Text to look for" onChange={(e) => updateSelected({ config: { value: e.target.value } })} />
                    ) : null}
                  </>
                ) : null}
                {selected.data.type === "api" ? (
                  <>
                    <div className="flex gap-2">
                      <div className="w-28">
                        <Select aria-label="Method" value={field("method") || "GET"} onChange={(e) => updateSelected({ config: { method: e.target.value } })}>
                          {["GET", "POST", "PUT", "PATCH", "DELETE"].map((m) => (
                            <option key={m}>{m}</option>
                          ))}
                        </Select>
                      </div>
                      <Input aria-label="URL" value={field("url")} placeholder="https://api.example.com/…" onChange={(e) => updateSelected({ config: { url: e.target.value } })} />
                    </div>
                    {field("method") && field("method") !== "GET" ? (
                      <>
                        <textarea rows={4} aria-label="Body" className={textarea} value={field("body")} placeholder="Request body. {{previous}} inserts upstream output." onChange={(e) => updateSelected({ config: { body: e.target.value } })} />
                        <p className="text-[12px] text-warning">Requests other than GET always wait for a manager&apos;s approval.</p>
                      </>
                    ) : null}
                  </>
                ) : null}
                {selected.data.type === "approval" ? (
                  <div>
                    <Label htmlFor="node-msg">Message to approver</Label>
                    <textarea id="node-msg" rows={3} className={textarea} value={field("message")} onChange={(e) => updateSelected({ config: { message: e.target.value } })} />
                  </div>
                ) : null}
                {selected.data.type === "notification" ? (
                  <>
                    <Input aria-label="Title" value={field("title")} placeholder="Notification title" onChange={(e) => updateSelected({ config: { title: e.target.value } })} />
                    <textarea rows={3} aria-label="Body" className={textarea} value={field("body")} placeholder="{{previous}} inserts upstream output" onChange={(e) => updateSelected({ config: { body: e.target.value } })} />
                  </>
                ) : null}
                {selected.data.type === "output" ? (
                  <Input aria-label="File name" value={field("file_name")} placeholder="result.md" onChange={(e) => updateSelected({ config: { file_name: e.target.value } })} />
                ) : null}
                {canEdit ? (
                  <Button variant="danger" size="sm" onClick={removeSelected}>
                    <Trash2 className="size-3.5" /> Remove node
                  </Button>
                ) : null}
              </fieldset>
            ) : (
              <p className="text-[13px] text-muted">Select a node to configure it. Drag from a node&apos;s right handle to another node to connect them; nodes without a path between them run in parallel.</p>
            )}
          </div>
          {canRun ? (
            <div className="space-y-2 rounded-xl border border-line bg-surface p-4">
              <Label htmlFor="run-input">Run input</Label>
              <textarea id="run-input" rows={3} className={textarea} value={runInput} onChange={(e) => setRunInput(e.target.value)} placeholder="Available to nodes as {{input}}" />
              <Button className="w-full" onClick={run} disabled={pending || dirty}>
                <Play className="size-4" /> Run now
              </Button>
              {dirty ? <p className="text-[12px] text-muted">Save your changes before running.</p> : null}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
