import { Boxes, Container, FileKey, Gauge, KeyRound, LayoutGrid, Moon, Network, PanelLeftClose, PanelLeftOpen, Server, Sun, type LucideIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Toaster, toast } from "sonner";
import type { Act } from "@/components/app-detail";
import { ConfirmProvider, useConfirm } from "@/components/confirm";
import { Button } from "@/components/ui/button";
import { Meter } from "@/components/meter";
import { Progress } from "@/components/ui/progress";
import { api, bytes, isOn, percent, usePoll, type Machine, type Status } from "@/lib/api";
import { useSaved } from "@/lib/use-saved";
import { cn } from "@/lib/utils";
import { AccessView } from "@/views/access";
import { AppsView } from "@/views/apps";
import { DockerView } from "@/views/docker";
import { EnvView } from "@/views/env";
import { ResourcesView } from "@/views/resources";
import { PackagesView } from "@/views/packages";
import { PortsView, ServicesView, type Run } from "@/views/system";

const PAGES = [["apps", "Apps", LayoutGrid], ["services", "Services", Server], ["ports", "Ports", Network], ["resources", "Ressources", Gauge], ["packages", "Packages", Boxes], ["docker", "Docker", Container], ["env", "Fichiers .env", FileKey], ["access", "Git et SSH", KeyRound]] as const satisfies readonly (readonly [string, string, LucideIcon])[];
type Page = (typeof PAGES)[number][0];
const readPage = () => PAGES.find(([id]) => location.hash === `#${id}` || location.hash.startsWith(`#${id}/`))?.[0] ?? "apps";
/** Projet ouvert dans la page Packages : #packages/<dossier> */
const readPath = () => { try { return decodeURIComponent(location.hash.split("/")[1] ?? "") || null; } catch { return null; } };

export default function App() {
  const [dark, setDark] = useState(document.documentElement.classList.contains("dark"));
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("settinger-theme", dark ? "dark" : "light");
  }, [dark]);
  return (
    <ConfirmProvider>
      <Shell dark={dark} toggle={() => setDark(!dark)} />
      <Toaster theme={dark ? "dark" : "light"} position="bottom-right" toastOptions={{ style: { background: "var(--s1)", color: "var(--ink)", borderColor: "var(--line)", fontFamily: "var(--font-sans)" } }} />
    </ConfirmProvider>
  );
}

function Shell({ dark, toggle }: { dark: boolean; toggle: () => void }) {
  const [page, setPage] = useState<Page>(readPage);
  const [path, setPath] = useState(readPath);
  const { data: status, error, refresh } = usePoll<Status>("/api/status", 2500);
  const [busy, setBusy] = useState<Set<string>>(new Set());
  const confirm = useConfirm();
  const [sidebar, setSidebar] = useSaved("sidebar", ["wide", "icons"]);
  const slim = sidebar === "icons";

  useEffect(() => {
    const f = () => { setPage(readPage()); setPath(readPath()); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);

  // fin d'un démarrage groupé : dire ce qui n'a pas marché
  const series = status?.series, waiting = useRef(false);
  useEffect(() => {
    if (!series) return;
    if (waiting.current && !series.running) {
      if (series.errors.length) toast.error(`${series.title} : ${series.errors.join(". ")}.`, { duration: 15000 }); else toast.success(`${series.title} : terminé`);
    }
    waiting.current = series.running;
  }, [series?.id, series?.running]); // eslint-disable-line

  const run: Run = async (key, pending, url, body, done) => {
    setBusy((b) => new Set(b).add(key));
    const id = toast.loading(pending);
    try { await api(url, body); toast.success(done, { id }); } catch (e) { toast.error((e as Error).message, { id, duration: 10000 }); }
    await refresh();
    setBusy((b) => { const n = new Set(b); n.delete(key); return n; });
  };

  const act: Act = (app, action) => {
    const [pending, done, verb] = { start: ["Démarrage de", "démarrage lancé", ""], stop: ["Arrêt de", "arrêtée", "Arrêter"], restart: ["Relance de", "relancée", "Relancer"], delete: ["Retrait de", "retirée", "Retirer"], install: ["Préparation de", "installation lancée", "Installer"] }[action];
    const go = () => run(app.id, `${pending} ${app.name}`, "/api/app", { id: app.id, action }, `${app.name} : ${done}`);
    if (app.state === "installing" && action === "stop") run(app.id, "Annulation", "/api/app", { id: app.id, action }, `${app.name} : installation annulée`);
    else if (action === "install") confirm({
      title: `Installer les dépendances de ${app.name} ?`, action: verb, run: go,
      text: `Settinger lance « ${app.manager} install » dans le projet. Il reste ${bytes(status?.machine.disk_free ?? 0)} sur le disque, et un projet web en prend souvent plusieurs centaines de Mo.`,
    });
    else if (action === "delete") confirm({ title: `Retirer ${app.name} de la liste ?`, text: app.tunnel ? "Le serveur n'est pas touché." : "Les fichiers du projet ne sont pas touchés.", action: verb, run: go });
    else if (app.state === "external" && action !== "start") confirm({ title: `${verb} ${app.name} ?`, text: `Elle a été lancée hors de Settinger. Ses ${app.count} processus seront arrêtés (ports ${app.ports.join(", ")}).`, action: verb, run: go });
    else if (action === "start" && app.needs.length) api("/api/app", { id: app.id, action }).then(refresh).catch((e: Error) => toast.error(e.message));
    else go();
  };

  const counts: Partial<Record<Page, number>> = status ? { apps: status.apps.filter(isOn).length, services: status.services.filter((s) => s.active).length, ports: status.others.length } : {};
  const nav = (mobile: boolean) => PAGES.map(([id, label, Icon]) => (
    <a key={id} href={`#${id}`} aria-current={page === id ? "page" : undefined} title={!mobile && slim ? label : undefined}
      className={cn("relative flex items-center rounded-lg transition-colors", mobile ? "min-w-[72px] flex-1 flex-col gap-0.5 py-2 text-[11px] whitespace-nowrap" : slim ? "h-10 justify-center" : "gap-3 px-3 py-2",
        page === id ? (mobile ? "text-gold" : "bg-plum font-medium") : "text-muted-foreground hover:text-foreground", !mobile && page !== id && "hover:bg-muted")}>
      <Icon className={cn("size-[18px]", page === id && "text-gold")} aria-hidden />
      <span className={mobile ? "" : slim ? "sr-only" : "flex-1"}>{label}</span>
      {!mobile && counts[id] ? <span className={cn("tabular-nums", slim ? "absolute top-0.5 right-1 text-[11px]" : "text-sm")} title="Actifs">{counts[id]}</span> : null}
    </a>
  ));
  const theme = <Button variant="ghost" size="icon" onClick={toggle} aria-label={dark ? "Passer au thème clair" : "Passer au thème sombre"}>{dark ? <Sun /> : <Moon />}</Button>;
  const logo = (mini: boolean) => <a href="#apps" className="flex items-center gap-2.5 font-display text-xl font-bold"><img src="/favicon.svg" alt="" className="size-8" /><span className={mini ? "sr-only" : ""}>Settinger</span></a>;
  const fold = slim ? "Agrandir le menu" : "Réduire le menu";

  return (
    <div className={cn("min-h-dvh transition-[padding] motion-reduce:transition-none", slim ? "md:pl-16" : "md:pl-60")}>
      <aside className={cn("fixed inset-y-0 left-0 hidden flex-col gap-6 overflow-x-hidden overflow-y-auto border-r bg-card transition-[width] motion-reduce:transition-none md:flex", slim ? "w-16 px-2 py-4" : "w-60 p-4")}>
        <div className={cn("flex items-center", slim ? "flex-col gap-3" : "pl-1")}>
          <div className={slim ? "" : "flex-1"}>{logo(slim)}</div>
          {theme}
          <Button variant="ghost" size="icon" aria-label={fold} title={fold} aria-expanded={!slim} onClick={() => setSidebar(slim ? "wide" : "icons")}>{slim ? <PanelLeftOpen /> : <PanelLeftClose />}</Button>
        </div>
        <nav aria-label="Sections" className="grid gap-1">{nav(false)}</nav>
        {status && <MachinePanel m={status.machine} slim={slim} />}
      </aside>
      <header className="flex items-center justify-between border-b bg-card px-4 py-2 md:hidden">{logo(false)}{theme}</header>
      <main className="mx-auto max-w-[1360px] p-4 pb-28 md:p-6">
        {error && <p role="alert" className="mb-4 rounded-lg border border-bad p-3 text-bad">{error}</p>}
        {page === "packages" ? <PackagesView path={path} /> : page === "docker" ? <DockerView /> : page === "env" ? <EnvView /> : page === "access" ? <AccessView status={status} busy={busy} act={act} reload={refresh} /> : page === "resources" ? <ResourcesView /> : !status ? (!error && <p className="text-muted-foreground">Lecture de l'état des apps…</p>)
          : page === "services" ? <ServicesView services={status.services} busy={busy} run={run} />
          : page === "ports" ? <PortsView others={status.others} busy={busy} run={run} />
          : <AppsView status={status} busy={busy} act={act} refresh={refresh} />}
      </main>
      <nav aria-label="Sections" className="fixed inset-x-0 bottom-0 z-30 flex overflow-x-auto border-t bg-card md:hidden">{nav(true)}</nav>
    </div>
  );
}

function MachinePanel({ m, slim }: { m: Machine; slim: boolean }) {
  const rows: [string, number | null, string][] = [
    ["Processeur", m.cpu, percent(m.cpu)],
    ...m.gpus.map((g): [string, number | null, string] => [`GPU ${g.short}`, g.usage, g.measured ? percent(g.usage) : g.note?.startsWith("Inactive") ? "inactive" : "non mesurée"]),
    ["Mémoire", (1 - m.mem_free / m.mem_total) * 100, `${bytes(m.mem_free)} libres`],
    ["Disque", (1 - m.disk_free / m.disk_total) * 100, `${bytes(m.disk_free)} libres`],
  ];
  if (slim) {
    const short: Record<string, string> = { Processeur: "CPU", "Mémoire": "RAM" };
    return (
      <a href="#resources" aria-label="Voir les ressources" className="mt-auto grid gap-3 rounded-lg px-0.5 py-1.5 text-center text-[11px] text-muted-foreground hover:bg-muted">
        {rows.filter(([, value]) => value != null).map(([label, value, text]) => (
          <span key={label} title={`${label} : ${text}`} className="grid gap-1">
            <span className="truncate">{short[label] ?? label.replace(/^GPU .*/, "GPU")}</span>
            <Progress value={Math.round(value!)} aria-label={`${label} : ${text}`} className={cn("h-1", value! >= 89.5 && "[&>[data-slot=progress-indicator]]:bg-destructive")} />
          </span>
        ))}
      </a>
    );
  }
  return (
    <a href="#resources" aria-label="Voir les ressources" className="mt-auto grid gap-4 rounded-lg p-2 text-sm hover:bg-muted">
      {rows.map(([label, value, text]) => <Meter key={label} label={label} value={value} text={text} />)}
    </a>
  );
}
