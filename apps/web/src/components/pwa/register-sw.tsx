"use client";

import { useEffect } from "react";

/** Registers the service worker (push, notification clicks, offline page). */
export function RegisterServiceWorker() {
  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;
    navigator.serviceWorker.register("/sw.js", { scope: "/", updateViaCache: "none" }).catch(() => {
      // Unsupported or blocked (e.g. private mode): the app works without it.
    });
  }, []);
  return null;
}
