import { Download, ExternalLink, Pencil, Play, RotateCw, Square, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PortCopy, PortLink } from "./address";
import { bytes, canOpen, duration, gitText, gpuOf, isOn, mainPort, percent, shortPath, usePoll, type EnvProject, type Gpu, type LocalApp } from "@/lib/api";
import { cn } from "@/lib/utils";
import { EnvFiles } from "./env-files";
import { Log } from "./log";
import { Plate, STATES } from "./plate";

export type Act = (app: LocalApp, action: "start" | "stop" | "restart" | "delete" | "install") => void;

export function AppDetail({ app, needs, gpus, busy, act, open, edit, close }: {
  app: LocalApp; needs: string; gpus: Gpu[]; busy: boolean; act: Act; open: (a: LocalApp) => void; edit: (a: LocalApp) => void; close?: () => void;
}) {
  const { data, error } = usePoll<{ text: string }>(`/api/logs?id=${app.id}`, 2000);
  const env = usePoll<{ projects: EnvProject[] }>(app.tunnel ? null : `/api/env?path=${encodeURIComponent(app.cwd)}`, 10000).data?.projects[0];
  const on = isOn(app);
  return (
    <div className="flex h-full min-h-0 flex-col gap-4 p-5">
      <div className="flex items-center gap-3 pr-8 xl:pr-0">
        <Plate port={app.port ?? app.ports[0]} state={app.state} />
        <div className="min-w-0 flex-1">
          <h2 className="text-lg leading-tight font-bold break-words">{app.name}</h2>
          <p className={cn("text-sm", STATES[app.state].text)}>{STATES[app.state].label}</p>
        </div>
        {close && <Button size="icon-sm" variant="ghost" className="self-start" aria-label="Fermer la fiche" title="Fermer la fiche" onClick={close}><X /></Button>}
      </div>
      <div className="flex flex-wrap gap-2">
        {app.state === "installing" ? (
          <Button size="sm" variant="outline" disabled={busy} onClick={() => act(app, "stop")}><Square />Annuler l'installation</Button>
        ) : on ? (
          <>
            {canOpen(app) && <Button size="sm" onClick={() => open(app)}><ExternalLink />Ouvrir</Button>}
            <Button size="sm" variant="outline" disabled={busy} onClick={() => act(app, "restart")}><RotateCw />Relancer</Button>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => act(app, "stop")}><Square />Arrêter</Button>
          </>
        ) : (
          <>
            {app.install && <Button size="sm" disabled={busy} onClick={() => act(app, "install")}><Download />Installer les dépendances</Button>}
            <Button size="sm" variant={app.install ? "outline" : "default"} disabled={busy} onClick={() => act(app, "start")}><Play />Démarrer</Button>
          </>
        )}
        <Button size="icon-sm" variant="ghost" aria-label="Modifier" title="Modifier" onClick={() => edit(app)}><Pencil /></Button>
        {!on && app.state !== "installing" && <Button size="sm" variant="ghost" disabled={busy} onClick={() => act(app, "delete")}><Trash2 />Retirer</Button>}
      </div>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
        {([
          ["Commande", <code className="font-mono text-[13px]">{app.cmd}</code>],
          app.tunnel ? ["Mène à", `${app.tunnel.host}:${app.tunnel.remote}, vu depuis ${app.tunnel.alias}`] : ["Dossier", shortPath(app.cwd)],
          app.git && ["Git", gitText(app.git)],
          needs && ["Démarre après", needs],
          on && [app.ports.length > 1 ? "Adresses" : "Adresse", app.ports.length ? <span className="flex flex-wrap gap-x-4 gap-y-1">{app.ports.map((p) => app.tunnel && !app.tunnel.web ? <PortCopy key={p} port={p} /> : <PortLink key={p} port={p} scheme={app.schemes[p]} open={p === mainPort(app) ? () => open(app) : undefined} />)}</span> : "aucun port ouvert"],
          on && app.uptime != null && ["Depuis", duration(app.uptime)],
          on && ["Processeur", percent(app.cpu)],
          ...gpus.map((g) => on && [`GPU ${g.short}`, g.per_app ? percent(gpuOf(app, g)) : g.note ?? "Non détaillé par app"]),
          on && ["Mémoire", `${bytes(app.memory)}, ${app.count} processus`],
        ].filter(Boolean) as [string, React.ReactNode][]).map(([k, v]) => (
          <div key={k} className="contents"><dt className="text-muted-foreground">{k}</dt><dd className="min-w-0 break-words">{v}</dd></div>
        ))}
      </dl>
      <Hints app={app} />
      {env && (
        <div className="grid gap-2">
          <h3 className="text-sm font-medium">Fichiers .env</h3>
          <div className="rounded-lg border"><EnvFiles p={env} /></div>
        </div>
      )}
      <div className="flex min-h-48 flex-1 flex-col gap-2">
        <h3 className="text-sm font-medium">Journal</h3>
        <Log className="min-h-0 flex-1" text={error ?? (data ? data.text || (app.state === "external"
          ? "Cette app a été lancée depuis un terminal : son journal s'y trouve. Relance-la ici pour le lire dans Settinger."
          : "Rien pour le moment. Le journal se remplit au démarrage.") : "Lecture…")} />
      </div>
    </div>
  );
}

export function Hints({ app }: { app: LocalApp }) {
  const hints = [
    app.tunnel?.why,
    app.taken && `Le port ${app.port} est occupé par un autre programme.`,
    app.install_failed && "L'installation des dépendances a échoué. Le journal dit pourquoi.",
    app.install && !app.install_failed && !isOn(app) && app.state !== "installing" && "Dépendances à installer : pas de dossier node_modules.",
  ].filter(Boolean);
  return hints.length ? <div className="text-sm text-gold">{hints.map((h) => <p key={h as string}>{h}</p>)}</div> : null;
}
