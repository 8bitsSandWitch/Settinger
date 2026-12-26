import { Container, Eraser, Play, RotateCw, ScrollText, Square, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { PortLink } from "@/components/address";
import { useConfirm } from "@/components/confirm";
import { Log } from "@/components/log";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api, bytes, usePoll, type Box, type DockerStatus, type DockerUsage } from "@/lib/api";
import { useSaved } from "@/lib/use-saved";
import { cn } from "@/lib/utils";
import { PageTitle } from "./system";

const TABS = [["boxes", "Conteneurs"], ["images", "Images"]] as const;
const isLive = (c: Box) => c.state === "running" || c.state === "paused";

export function DockerView() {
  const { data: d, error, refresh } = usePoll<DockerStatus>("/api/docker", 3000);
  const { data: u, refresh: weigh } = usePoll<DockerUsage | null>("/api/docker/usage", 30000);
  const [tab, setTab] = useSaved("docker-tab", ["boxes", "images"]);
  const [busy, setBusy] = useState<Set<string>>(new Set());
  const [log, setLog] = useState<Box | null>(null);
  const confirm = useConfirm();
  if (!d) return <p className={error ? "text-bad" : "text-muted-foreground"}>{error ?? "Lecture de Docker…"}</p>;

  const send = async (keys: string[], pending: string, body: object, done: string) => {
    setBusy((b) => new Set([...b, ...keys]));
    const id = toast.loading(pending);
    try { await api("/api/docker", body); toast.success(done, { id }); } catch (e) { toast.error((e as Error).message, { id, duration: 10000 }); }
    await Promise.all([refresh(), weigh()]);
    setBusy((b) => new Set([...b].filter((k) => !keys.includes(k))));
  };
  const VERBS = { start: ["Démarrage", "démarré"], stop: ["Arrêt", "arrêté"], restart: ["Relance", "relancé"] } as const;
  const act = (action: keyof typeof VERBS, list: Box[], name: string) => send(list.map((c) => c.id), `${VERBS[action][0]} de ${name}`, { action, ids: list.map((c) => c.id) }, `${name} ${VERBS[action][1]}`);
  const groups = [...new Set(d.containers.map((c) => c.project))].map((name) => ({ name, list: d.containers.filter((c) => c.project === name) }));

  return (
    <>
      <PageTitle title="Docker">{d.off ?? `${d.containers.filter(isLive).length} sur ${d.containers.length} conteneurs en marche.${u ? ` Les images prennent ${bytes(u.total)}, il reste ${bytes(u.free)} sur le disque.` : ""}`}</PageTitle>
      {!d.off && (
        <div role="group" aria-label="Rubriques" className="mb-6 flex w-fit rounded-lg bg-muted p-1 text-sm">
          {TABS.map(([id, label]) => <button key={id} type="button" aria-pressed={tab === id} onClick={() => setTab(id)} className={cn("rounded-md px-3 py-1", tab === id ? "bg-card font-medium shadow-sm" : "text-muted-foreground hover:text-foreground")}>{label}</button>)}
        </div>
      )}
      {!d.off && tab === "boxes" && (d.containers.length === 0
        ? <p className="rounded-xl border border-dashed p-8 text-center text-muted-foreground">Aucun conteneur. Lance <code className="font-mono">docker compose up -d</code> dans un projet, il apparaîtra ici.</p>
        : groups.map((g) => {
          const live = g.list.filter(isLive), idle = g.list.filter((c) => !isLive(c));
          return (
            <section key={g.name} className="mb-6">
              <div className="mb-2 flex flex-wrap items-center gap-2 px-1">
                <h2 className="flex-1 font-medium">{g.name || "Sans projet"}</h2>
                {g.name && live.length > 0 && <Button size="sm" variant="ghost" disabled={live.some((c) => busy.has(c.id))} onClick={() => act("stop", live, g.name)}><Square />Tout arrêter</Button>}
                {g.name && idle.length > 0 && <Button size="sm" variant="ghost" disabled={idle.some((c) => busy.has(c.id))} onClick={() => act("start", idle, g.name)}><Play className="text-gold" />Tout démarrer</Button>}
              </div>
              <ul className="divide-y rounded-xl border bg-card">
                {g.list.map((c) => {
                  const off = busy.has(c.id), on = isLive(c) || c.text === "Redémarre en boucle";
                  return (
                    <li key={c.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 p-4">
                      <span aria-hidden className={cn("h-9 w-1.5 rounded-full", c.state === "running" ? "bg-primary" : c.state === "failed" ? "bg-destructive" : "bg-muted-foreground/30")} />
                      <div className="min-w-48 flex-1">
                        <p className="font-medium wrap-anywhere">{c.service || c.name}</p>
                        <p className="text-sm wrap-anywhere text-muted-foreground"><span className={c.state === "running" ? "text-ok" : c.state === "failed" ? "text-bad" : ""}>{c.text}</span>, {c.image}</p>
                        {c.state === "running" && <span className="flex flex-wrap gap-x-4">{c.ports.map((p) => <PortLink key={p} port={p} scheme={c.schemes[p] ?? ""} />)}</span>}
                      </div>
                      <div className="flex flex-wrap gap-1">
                        <Button size="sm" variant="ghost" aria-label={`Journal de ${c.name}`} onClick={() => setLog(c)}><ScrollText />Journal</Button>
                        {on ? <>
                          <Button size="sm" variant="ghost" disabled={off} aria-label={`Relancer ${c.name}`} onClick={() => act("restart", [c], c.name)}><RotateCw />Relancer</Button>
                          <Button size="sm" variant="outline" disabled={off} aria-label={`Arrêter ${c.name}`} onClick={() => act("stop", [c], c.name)}><Square />Arrêter</Button>
                        </> : <>
                          <Button size="icon-sm" variant="ghost" disabled={off} aria-label={`Supprimer ${c.name}`} title="Supprimer" onClick={() => confirm({
                            title: `Supprimer ${c.name} ?`, action: "Supprimer", text: "Ce qui a été écrit dans le conteneur, hors volumes, est perdu. L'image et les volumes restent.",
                            run: () => send([c.id], `Suppression de ${c.name}`, { action: "remove", id: c.id }, `${c.name} supprimé`),
                          })}><Trash2 /></Button>
                          <Button size="sm" variant="outline" disabled={off} aria-label={`Démarrer ${c.name}`} onClick={() => act("start", [c], c.name)}><Play className="text-gold" />Démarrer</Button>
                        </>}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </section>
          );
        }))}
      {!d.off && tab === "images" && (!u ? <p className="text-muted-foreground">Calcul de la place utilisée…</p> : (
        <>
          <ul className="divide-y rounded-xl border bg-card empty:hidden">
            {u.images.map((i) => {
              const key = i.id + i.tag, name = i.tag ?? `Image sans nom ${i.id.replace("sha256:", "").slice(0, 12)}`;
              return (
                <li key={key} className="flex flex-wrap items-center gap-x-4 gap-y-2 p-4">
                  <Container className={cn("size-5 shrink-0", i.used ? "text-gold" : "text-muted-foreground")} aria-hidden />
                  <div className="min-w-48 flex-1">
                    <p className="font-medium wrap-anywhere">{name}</p>
                    <p className="text-sm text-muted-foreground">{i.used ? "Utilisée par un conteneur" : "Aucun conteneur ne l'utilise"}, créée le {i.created.split("-").reverse().join("/")}</p>
                  </div>
                  <span className="tabular-nums">{bytes(i.size)}</span>
                  <Button size="sm" variant="outline" disabled={i.used || busy.has(key)} aria-label={`Supprimer ${name}`} title={i.used ? "Supprime d'abord le conteneur qui l'utilise" : undefined} onClick={() => confirm({
                    title: `Supprimer ${name} ?`, action: "Supprimer",
                    text: `Libère jusqu'à ${bytes(i.unique)}. ${i.tag ? "Il faudra la télécharger ou la reconstruire pour t'en resservir." : "Elle n'a pas de nom : c'est souvent une ancienne construction. Il faudra la reconstruire pour t'en resservir."}`,
                    run: () => send([key], `Suppression de ${name}`, { action: "image", id: i.id, tag: i.tag }, `${name} supprimée`),
                  })}><Trash2 />Supprimer</Button>
                </li>
              );
            })}
          </ul>
          {u.images.length === 0 && <p className="rounded-xl border border-dashed p-8 text-center text-muted-foreground">Aucune image sur ce PC.</p>}
          <dl className="mt-4 grid gap-3 text-sm">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border bg-card p-4">
              <div className="min-w-48 flex-1"><dt className="font-medium">Cache de construction</dt><dd className="text-muted-foreground">Accélère les prochains « docker build ». Se recrée tout seul.</dd></div>
              <span className="text-base tabular-nums">{bytes(u.cache)}</span>
              <Button size="sm" variant="outline" disabled={!u.cache || busy.has("cache")} onClick={() => confirm({ title: "Vider le cache de construction ?", action: "Vider", text: `Libère ${bytes(u.cache)}. Les prochaines constructions seront plus lentes.`, run: () => send(["cache"], "Vidage du cache", { action: "cache" }, "Cache vidé") })}><Eraser />Vider</Button>
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border bg-card p-4">
              <div className="min-w-48 flex-1"><dt className="font-medium">Volumes</dt><dd className="text-muted-foreground">{u.volumes.length} au total, dont {u.volumes.filter((v) => !v.used).length} sans conteneur. Ils contiennent des données, souvent des bases : Settinger ne les supprime pas.</dd></div>
              <span className="text-base tabular-nums">{bytes(u.volumes.reduce((s, v) => s + v.size, 0))}</span>
            </div>
          </dl>
        </>
      ))}
      {log && <LogDialog c={log} onClose={() => setLog(null)} />}
    </>
  );
}

function LogDialog({ c, onClose }: { c: Box; onClose: () => void }) {
  const { data, error } = usePoll<{ text: string }>(`/api/docker/logs?id=${c.id}`, 2500);
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader><DialogTitle>Journal de {c.name}</DialogTitle><DialogDescription>Les 400 dernières lignes, en direct.</DialogDescription></DialogHeader>
        {error ? <p role="alert" className="text-sm text-bad">{error}</p> : <Log text={data ? data.text || "Ce conteneur n'a rien écrit." : "Lecture…"} className="h-[60dvh] min-w-0" />}
      </DialogContent>
    </Dialog>
  );
}
