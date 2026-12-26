import { useCallback, useEffect, useRef, useState } from "react";

export type AppState = "running" | "external" | "starting" | "failed" | "stopped" | "installing";
export type LocalApp = {
  id: string; name: string; cwd: string; cmd: string; port: number | null; state: AppState; ports: number[];
  count: number; group: string; category: string | null; memory: number; cpu: number | null; gpu: Record<string, number>; uptime: number | null; install: boolean; manager: string | null; install_failed: boolean; taken: boolean;
};
export type OtherPort = { port: number; cmd: string; cwd: string; public: boolean };
export type Service = { name: string; active: boolean; desc: string };
/** `usage` est null quand la carte n'est pas mesurable : `note` dit pourquoi. `per_app` : usage connu par programme. */
export type Gpu = { id: string; name: string; short: string; measured: boolean; per_app: boolean; usage: number | null; note: string | null };
export type Machine = { mem_total: number; mem_free: number; disk_total: number; disk_free: number; cpu: number | null; gpus: Gpu[]; cores: number };
export type Program = { name: string; kind: "app" | "program" | "system"; count: number; cpu: number | null; gpu: Record<string, number>; memory: number };
export type Resources = { machine: Machine; programs: Program[] };
export type Status = { apps: LocalApp[]; categories: string[]; others: OtherPort[]; services: Service[]; machine: Machine };
export type Pack = { name: string; version: string | null; size: number };
export type Group = { name: string; packages: Pack[]; installed: boolean; includes: string[] };
export type Packages = {
  project: string; base: Pack[]; groups: Group[]; total: number; size: number; free: number;
  job: { running: boolean; title: string; log: string; ok: boolean | null };
};

export async function api<T = { ok: true }>(url: string, body?: object): Promise<T> {
  let r: Response;
  try {
    r = await fetch(url, body && {
      method: "POST", headers: { "Content-Type": "application/json", "X-Settinger": "1" }, body: JSON.stringify(body),
    });
  } catch {
    throw new Error("Settinger ne répond plus. Relance-la depuis le menu des applications.");
  }
  const d = await r.json();
  if (!r.ok) throw new Error(d.error);
  return d;
}

/** Relit une adresse régulièrement, sauf quand l'onglet est caché. */
export function usePoll<T>(url: string | null, ms: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const current = useRef(url);
  current.current = url;

  const refresh = useCallback(async () => {
    if (!url) return;
    try {
      const d = await api<T>(url);
      if (current.current === url) { setData(d); setError(null); }
    } catch (e) {
      if (current.current === url) setError((e as Error).message);
    }
  }, [url]);

  useEffect(() => {
    let timer: number, off = false;
    setData(null);
    const loop = async () => {
      if (!document.hidden) await refresh();
      if (!off) timer = window.setTimeout(loop, ms);
    };
    loop();
    return () => { off = true; clearTimeout(timer); };
  }, [refresh, ms]);

  return { data, error, refresh };
}

export const isOn = (a: LocalApp) => a.state === "running" || a.state === "external" || a.state === "starting";
export const shortPath = (p: string) => p.replace(/^\/home\/[^/]+/, "~");
export const bytes = (n: number) =>
  n >= 1e9 ? `${(n / 1e9).toFixed(1).replace(".", ",")} Go` : n > 0 && n < 1e6 ? "< 1 Mo" : `${Math.round(n / 1e6)} Mo`;
export const percent = (n: number | null) =>
  n == null ? "–" : n > 0 && n < 1 ? "< 1 %" : `${Math.round(n)} %`;
/** Usage d'une carte par une app ou un programme (null tant que rien n'est mesuré). */
export const gpuOf = (x: { cpu: number | null; gpu: Record<string, number> }, g: Gpu) =>
  g.per_app && x.cpu != null ? x.gpu[g.id] ?? 0 : null;
export const duration = (s: number) => {
  const m = Math.floor(s / 60), h = Math.floor(m / 60), d = Math.floor(h / 24);
  return d ? `${d} j ${h % 24} h` : h ? `${h} h ${String(m % 60).padStart(2, "0")}` : m ? `${m} min` : `${s} s`;
};
