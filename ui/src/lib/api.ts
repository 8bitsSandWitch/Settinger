import { useCallback, useEffect, useRef, useState } from "react";

export type AppState = "running" | "external" | "starting" | "failed" | "stopped" | "installing";
export type Git = { branch: string; changes: number; ahead: number; behind: number };
/** Vide quand localhost ne répond pas sur ce port. */
export type Scheme = "http" | "https" | "";
export type LocalApp = {
  id: string; name: string; cwd: string; cmd: string; port: number | null; state: AppState; ports: number[]; schemes: Record<number, Scheme>;
  /** `web` : s'ouvre dans un navigateur. `why` : raison du dernier échec. */
  /** `reverse` : l'app du port `local` de ce PC est joignable sur le port `remote` du serveur. */
  tunnel: { alias: string; host: string; remote: number; local: number; reverse: boolean; app?: string; web: boolean; explore: boolean; why: string | null } | null;
  /** `exposed` : ports que l'app ouvre elle-même à tout le réseau, sans code. */
  share: Share | null; exposed: number[];
  count: number; group: string; category: string | null; needs: string[]; git: Git | null; memory: number; cpu: number | null; gpu: Record<string, number>; uptime: number | null; install: boolean; manager: string | null; install_failed: boolean; taken: boolean;
};
export type Share = { locked: true } | { locked: false; url: string; until: number };
export type ShareInfo = {
  networks: { ip: string; tailscale: boolean; rule: string }[]; share: Share | null;
  code: string | null; link: string | null; firewall: boolean | null;
};
export type OtherPort = { port: number; cmd: string; cwd: string; public: boolean; scheme: Scheme };
export type Service = { name: string; active: boolean; desc: string; port: number | null; web: boolean; explore: boolean; scheme: Scheme };
/** `usage` est null quand la carte n'est pas mesurable : `note` dit pourquoi. `per_app` : usage connu par programme. */
export type Gpu = { id: string; name: string; short: string; measured: boolean; per_app: boolean; usage: number | null; note: string | null };
export type Machine = { mem_total: number; mem_free: number; disk_total: number; disk_free: number; cpu: number | null; gpus: Gpu[]; cores: number };
export type Program = { name: string; kind: "app" | "program" | "system"; count: number; cpu: number | null; gpu: Record<string, number>; memory: number };
export type Resources = { machine: Machine; programs: Program[] };
export type Status = { apps: LocalApp[]; categories: string[]; others: OtherPort[]; services: Service[]; machine: Machine; series: Series };
/** Démarrage ou arrêt de plusieurs apps dans l'ordre. */
export type Series = { id: number; running: boolean; title: string; step: string; errors: string[] };
export type Detected = { exists: boolean; name: string; choices: { cmd: string; port: number | null }[] };
export type Pack = { name: string; version: string | null; size: number };
export type Group = { name: string; packages: Pack[]; installed: boolean; includes: string[] };
export type Packages = {
  project: string; base: Pack[]; groups: Group[]; total: number; size: number; free: number;
  job: Job;
};
export type Job = { running: boolean; title: string; log: string; ok: boolean | null };
export type Kind = "node" | "python" | "flutter";
export const KINDS: Record<Kind, string> = { node: "Node", python: "Python", flutter: "Flutter" };
/** `free` : place rendue si on supprime, plus petite que `size` quand des fichiers sont partagés. */
export type Artifact = { path: string; what: string; size: number; free: number };
export type DiskProject = { path: string; name: string; kinds: Kind[]; artifacts: Artifact[]; modified: number; size: number; free: number };
export type Disk = {
  scanning: boolean; at: number; projects: DiskProject[]; roots: string[]; free: number; job: Job;
  caches: { id: string; name: string; path: string; size: number; clean: boolean }[];
};
export type Section = { kind: Kind; tool: string; available: boolean; packages: (Pack & { direct: boolean; dev: boolean })[] };
export type Project = { path: string; name: string; sections: Section[]; artifacts: Artifact[]; groups: boolean; free: number; job: Job };

export type Identity = { id: string; label: string; name: string; email: string; host: string; owners: string[] };
export type SshHost = { alias: string; hostname: string; user: string; port: string; identityfile: string; editable: boolean; forge: string | null };
export type SshKey = { name: string; path: string; kind: string; comment: string; public: string; fingerprint: string; private: boolean; exposed: boolean; hosts: string[] };
/** `expected` : identité qui corrigerait l'écart décrit par `warning`. */
export type Repo = {
  path: string; name: string; email: string; local: boolean; identity: string | null; expected: string | null; warning: string | null;
  remote: { host: string; path: string; owner: string; ssh: boolean } | null;
};
export type Access = { identities: Identity[]; repos: Repo[]; default: { name: string; email: string }; keys: SshKey[]; hosts: SshHost[]; terminal: boolean };

export type EnvFile = { name: string; template: boolean; model: string | null; count: number; tracked: boolean; missing: number; empty: number };
export type EnvProject = { path: string; files: EnvFile[] };
export type EnvRow = { key: string; state: "missing" | "empty" | "extra" | "different" | "same" };
export type Box = {
  id: string; name: string; image: string; state: "running" | "paused" | "failed" | "stopped"; text: string; ports: number[]; schemes: Record<number, Scheme>;
  since: string | null; project: string; service: string;
};
/** `off` : pourquoi Docker n'est pas utilisable. */
export type DockerStatus = { off: string | null; containers: Box[] };
export type DockerUsage = {
  images: { id: string; tag: string | null; size: number; unique: number; created: string; used: boolean }[];
  volumes: { name: string; size: number; used: boolean }[]; total: number; cache: number; free: number;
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
/** Port principal d'une app, s'il est ouvert. */
export const canOpen = (a: LocalApp) => a.ports.length > 0 && (!a.tunnel || a.tunnel.web);
export const mainPort = (a: LocalApp) => (a.port && a.ports.includes(a.port) ? a.port : a.ports[0]);
export const shortPath = (p: string) => p.replace(/^\/home\/[^/]+/, "~");
export const bytes = (n: number) =>
  n >= 1e9 ? `${(n / 1e9).toFixed(1).replace(".", ",")} Go` : n > 0 && n < 1e6 ? "< 1 Mo" : `${Math.round(n / 1e6)} Mo`;
/** « Modifié il y a 3 mois », à partir d'une date en secondes. */
export const ago = (at: number) => {
  const d = Math.floor((Date.now() / 1000 - at) / 86400);
  return !at ? "" : d < 1 ? "Modifié aujourd'hui" : d < 2 ? "Modifié hier" : d < 60 ? `Modifié il y a ${d} jours` : d < 730 ? `Modifié il y a ${Math.floor(d / 30)} mois` : `Modifié il y a ${Math.floor(d / 365)} ans`;
};
export const gitText = (g: Git) => [g.branch, g.changes && `${g.changes} ${g.changes > 1 ? "modifications" : "modification"}`, g.ahead && `${g.ahead} à envoyer`, g.behind && `${g.behind} à récupérer`].filter(Boolean).join(", ");
export const percent = (n: number | null) =>
  n == null ? "–" : n > 0 && n < 1 ? "< 1 %" : `${Math.round(n)} %`;
/** Usage d'une carte par une app ou un programme (null tant que rien n'est mesuré). */
export const gpuOf = (x: { cpu: number | null; gpu: Record<string, number> }, g: Gpu) =>
  g.per_app && x.cpu != null ? x.gpu[g.id] ?? 0 : null;
export const duration = (s: number) => {
  const m = Math.floor(s / 60), h = Math.floor(m / 60), d = Math.floor(h / 24);
  return d ? `${d} j ${h % 24} h` : h ? `${h} h ${String(m % 60).padStart(2, "0")}` : m ? `${m} min` : `${s} s`;
};
