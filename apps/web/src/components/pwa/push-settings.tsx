"use client";

import { useEffect, useState, useTransition } from "react";
import { BellRing, Smartphone } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  getPushConfig,
  removePushSubscription,
  savePushSubscription,
  sendTestPush,
  type PushConfig,
} from "@/lib/push-actions";

function urlBase64ToUint8Array(base64: string) {
  const padding = "=".repeat((4 - (base64.length % 4)) % 4);
  const raw = atob((base64 + padding).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

type Support = "checking" | "supported" | "unsupported" | "ios-install";

/** Turn web push on or off for this browser, and send a test notification. */
export function PushSettings() {
  const [support, setSupport] = useState<Support>("checking");
  const [config, setConfig] = useState<PushConfig | null>(null);
  const [sub, setSub] = useState<PushSubscription | null>(null);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [pending, start] = useTransition();

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const ios = /iPad|iPhone|iPod/.test(navigator.userAgent);
      const standalone = window.matchMedia("(display-mode: standalone)").matches;
      let next: Support = "supported";
      let current: PushSubscription | null = null;
      if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
        next = ios && !standalone ? "ios-install" : "unsupported";
      } else {
        const reg = await navigator.serviceWorker.getRegistration("/");
        current = (await reg?.pushManager.getSubscription()) ?? null;
      }
      const cfg = await getPushConfig().catch(() => null);
      if (cancelled) return;
      setSupport(next);
      setSub(current);
      setConfig(cfg);
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const enable = () =>
    start(async () => {
      setMessage(null);
      if (!config?.public_key) return;
      const permission = await Notification.requestPermission();
      if (permission !== "granted") {
        setMessage({ ok: false, text: "Notifications are blocked for this site in your browser settings." });
        return;
      }
      const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/", updateViaCache: "none" });
      await navigator.serviceWorker.ready;
      const created = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(config.public_key),
      });
      const json = created.toJSON() as { endpoint: string; keys: { p256dh: string; auth: string } };
      const saved = await savePushSubscription({ ...json, user_agent: navigator.userAgent.slice(0, 300) });
      if (!saved.ok) {
        await created.unsubscribe();
        setMessage({ ok: false, text: saved.error });
        return;
      }
      setSub(created);
      setMessage({ ok: true, text: "Push notifications are on for this device." });
    });

  const disable = () =>
    start(async () => {
      if (!sub) return;
      await removePushSubscription(sub.endpoint);
      await sub.unsubscribe();
      setSub(null);
      setMessage({ ok: true, text: "Push notifications are off for this device." });
    });

  const test = () =>
    start(async () => {
      const r = await sendTestPush();
      setMessage(r.ok ? { ok: true, text: r.message ?? "Sent." } : { ok: false, text: r.error });
    });

  let body: React.ReactNode;
  if (support === "checking" || config === null) {
    body = <p className="text-[13px] text-muted">Checking this browser…</p>;
  } else if (!config.enabled) {
    body = (
      <p className="text-[13px] text-muted">
        Push is not configured on this server yet. An administrator needs to set the VAPID keys (see the deployment guide). Notifications still appear in this list.
      </p>
    );
  } else if (support === "ios-install") {
    body = (
      <p className="flex gap-2 text-[13px] text-muted">
        <Smartphone className="mt-0.5 size-4 shrink-0" />
        On iPhone and iPad, first add TITAN to your Home Screen (Share, then Add to Home Screen), then open it from there to turn on notifications.
      </p>
    );
  } else if (support === "unsupported") {
    body = <p className="text-[13px] text-muted">This browser does not support push notifications.</p>;
  } else {
    body = (
      <div className="flex flex-wrap items-center gap-2">
        {sub ? (
          <>
            <Button size="sm" variant="secondary" onClick={test} disabled={pending}>
              Send test
            </Button>
            <Button size="sm" variant="ghost" onClick={disable} disabled={pending}>
              Turn off on this device
            </Button>
          </>
        ) : (
          <Button size="sm" onClick={enable} disabled={pending}>
            <BellRing className="size-4" /> Turn on for this device
          </Button>
        )}
        <span className="text-[12px] text-subtle">
          {config.devices} device{config.devices === 1 ? "" : "s"} registered to you
        </span>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <p className="text-[13.5px] font-medium">Push notifications</p>
      <p className="text-[12.5px] text-muted">
        Get approval requests, finished objectives and failures on this device, even when TITAN is closed.
      </p>
      {body}
      {message ? (
        <p className={message.ok ? "text-[12.5px] text-success" : "text-[12.5px] text-danger"} role="status">
          {message.text}
        </p>
      ) : null}
    </div>
  );
}
