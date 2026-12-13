"use client";

import { useActionState, useState, useTransition } from "react";
import { ExternalLink, LogIn, Plug, RefreshCw, Unplug } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FormMessage, Input, Label } from "@/components/ui/field";
import type { ActionResult } from "@/lib/api";
import { connectIntegration, disconnectIntegration, startOAuth, testIntegration } from "./actions";
import type { IntegrationProvider } from "./types";

export function ConnectForm({ slug, provider, reconnect }: { slug: string; provider: IntegrationProvider; reconnect?: boolean }) {
  const [open, setOpen] = useState(false);
  const [state, action, pending] = useActionState<ActionResult | null, FormData>(
    connectIntegration.bind(null, slug, provider),
    null,
  );
  const [oauthPending, startOauth] = useTransition();
  const [oauthError, setOauthError] = useState<string | null>(null);

  if (provider.auth === "oauth") {
    return (
      <div className="space-y-2">
        <Button
          size="sm"
          variant={reconnect ? "secondary" : "primary"}
          disabled={oauthPending}
          onClick={() =>
            startOauth(async () => {
              const r = await startOAuth(slug, provider.slug);
              if (r && !r.ok) setOauthError(r.error);
            })
          }
        >
          <LogIn className="size-4" /> {reconnect ? "Reconnect" : "Sign in with Google"}
        </Button>
        {oauthError ? <p className="text-[12.5px] text-danger">{oauthError}</p> : null}
      </div>
    );
  }

  if (!open) {
    return (
      <Button size="sm" variant={reconnect ? "secondary" : "primary"} onClick={() => setOpen(true)}>
        <Plug className="size-4" /> {reconnect ? "Replace credentials" : "Connect"}
      </Button>
    );
  }

  return (
    <form action={action} className="w-full space-y-3 rounded-lg border border-line bg-surface-2 p-3">
      {provider.multiple ? (
        <div>
          <Label htmlFor={`${provider.slug}-label`}>Connection name</Label>
          <Input id={`${provider.slug}-label`} name="label" required maxLength={60} placeholder="e.g. Billing API" />
        </div>
      ) : null}
      {provider.fields.map((f) => (
        <div key={f.name}>
          <Label htmlFor={`${provider.slug}-${f.name}`}>
            {f.label}
            {f.required ? "" : " (optional)"}
          </Label>
          <Input
            id={`${provider.slug}-${f.name}`}
            name={f.name}
            type={f.secret ? "password" : "text"}
            autoComplete="off"
            required={f.required}
            placeholder={f.placeholder}
          />
          {f.help ? <p className="mt-1 text-[11.5px] text-subtle">{f.help}</p> : null}
        </div>
      ))}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" size="sm" disabled={pending}>
          {pending ? "Checking with " + provider.name + "…" : "Verify and connect"}
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
        <a href={provider.docs_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[12px] text-muted hover:text-fg">
          Where do I get this? <ExternalLink className="size-3" />
        </a>
      </div>
      <FormMessage result={state} />
    </form>
  );
}

export function ConnectionActions({ slug, id, name }: { slug: string; id: string; name: string }) {
  const [pending, start] = useTransition();
  const [result, setResult] = useState<ActionResult | null>(null);
  return (
    <div className="flex flex-col items-end gap-1">
      <div className="flex gap-1">
        <Button size="sm" variant="ghost" disabled={pending} onClick={() => start(async () => setResult(await testIntegration(slug, id)))}>
          <RefreshCw className="size-3.5" /> Test
        </Button>
        <Button
          size="sm"
          variant="ghost"
          disabled={pending}
          onClick={() => {
            if (confirm(`Disconnect ${name}? AI employees will lose access and the stored credentials are deleted.`))
              start(async () => setResult(await disconnectIntegration(slug, id)));
          }}
        >
          <Unplug className="size-3.5" /> Disconnect
        </Button>
      </div>
      <FormMessage result={result} />
    </div>
  );
}
