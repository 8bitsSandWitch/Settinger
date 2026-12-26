import { ArrowDown, ArrowUp, Download, GitBranch, LoaderCircle, ExternalLink, FolderInput, LayoutGrid, List, MoreHorizontal, PanelRightOpen, Pencil, Play, Plus, RotateCw, Search, Square, Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { AppDetail, Hints, type Act } from "@/components/app-detail";
import { PortCopy, PortLink } from "@/components/address";
import { AppForm } from "@/components/app-form";
import { useConfirm } from "@/components/confirm";
import { CategoryDialog, type Naming } from "@/components/category-dialog";
import { Plate, STATES } from "@/components/plate";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuSeparator, DropdownMenuSub, DropdownMenuSubContent, DropdownMenuSubTrigger, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { TunnelForm } from "@/components/tunnel-form";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import { api, bytes, canOpen, gitText, gpuOf, isOn, mainPort, percent, type Access, type Gpu, type LocalApp, type SshHost, type Status } from "@/lib/api";
import { useMedia } from "@/lib/use-media";
import { useSaved } from "@/lib/use-saved";
import { cn } from "@/lib/utils";

const FILTERS = [["all", "Toutes"], ["on", "En marche"], ["off", "Arrêtées"]] as const;

async function openApp(a: LocalApp) {
  const w = window.open("", "_blank");
  let url = `${a.schemes[mainPort(a)] || "http"}://localhost:${mainPort(a)}`;
  try { url = (await api<{ url: string | null }>(`/api/logs?id=${a.id}`)).url ?? url; } catch { /* adresse simple */ }
  if (w) { w.opener = null; w.location.href = url; }
}

export function AppsView({ status, busy, act, refresh }: { status: Status; busy: Set<string>; act: Act; refresh: () => void }) {
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<(typeof FILTERS)[number][0]>("all");
  const [selected, setSelected] = useState<string | null>(null);
  const [form, setForm] = useState<LocalApp | null | undefined>(undefined);
  const [hosts, setHosts] = useState<SshHost[]>([]);
  const edit = (a: LocalApp) => {
    if (!a.tunnel) return setForm(a);
    api<Access>("/api/access").then((d) => { setHosts(d.hosts.filter((h) => !h.forge)); setForm(a); }).catch((e: Error) => toast.error(e.message));
  };
  const wide = useMedia("(min-width: 1280px)");
  const [view, setView] = useSaved("view", ["list", "cards"]);
  const [panel, setPanel] = useSaved("panel", ["open", "closed"]);
  const [naming, setNaming] = useState<Naming | null>(null);
  const side = wide && panel === "open";
  const search = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "/" && !(e.target as HTMLElement).closest("input,textarea,[role=dialog]")) { e.preventDefault(); search.current?.focus(); }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);

  const running = status.apps.filter(isOn);
  // l'ordre choisi d'abord, puis les nouvelles catégories
  const present = [...new Set(status.apps.map((a) => a.group))];
  const order = [...new Set([...status.categories.filter((c) => present.includes(c)), ...present])];
  const category = async (body: object) => { await api("/api/category", body); refresh(); };
  const quiet = (body: object) => category(body).catch((e: Error) => toast.error(e.message));
  const move = (group: string, by: number) => {
    const names = [...order], i = names.indexOf(group);
    [names[i], names[i + by]] = [names[i + by], names[i]];
    quiet({ action: "order", names });
  };
  const rename = (group: string) => setNaming({
    title: `Renommer « ${group} »`, text: "Toutes les apps de cette catégorie suivent. Les dossiers sur le disque ne changent pas.", value: group,
    save: (name) => category({ action: "rename", from: group, name }),
  });
  const together = (action: "start" | "stop", name: string) => quiet({ action, name });
  const confirm = useConfirm();
  const needsOf = (a: LocalApp) => a.needs.map((n) => n.startsWith("service:") ? n.slice(8) : status.apps.find((x) => `app:${x.id}` === n)?.name).filter(Boolean).join(", ");
  const classify: Classify = {
    names: order,
    to: (app, name) => quiet({ action: "move", id: app.id, name }),
    create: (app) => setNaming({
      title: "Nouvelle catégorie", text: `${app.name} y sera rangée. Les dossiers sur le disque ne changent pas.`, value: "",
      save: (name) => category({ action: "move", id: app.id, name }),
    }),
  };
  const groups = useMemo(() => {
    const q = query.trim().toLowerCase(), m = new Map<string, LocalApp[]>();
    for (const a of status.apps) {
      if (filter !== "all" && isOn(a) !== (filter === "on")) continue;
      if (q && !`${a.name} ${a.group} ${a.cmd} ${a.port ?? ""}`.toLowerCase().includes(q)) continue;
      m.set(a.group, [...(m.get(a.group) ?? []), a]);
    }
    return [...m].sort(([a], [b]) => order.indexOf(a) - order.indexOf(b));
  }, [status.apps, status.categories, query, filter]);
  const current = status.apps.find((a) => a.id === selected) ?? (side ? running[0] ?? status.apps[0] : undefined);
  const detail = current && <AppDetail key={current.id} app={current} needs={needsOf(current)} gpus={status.machine.gpus} busy={busy.has(current.id)} act={act} open={openApp} edit={edit} close={wide ? () => setPanel("closed") : undefined} />;
  const select = (a: LocalApp) => { setSelected(a.id); setPanel("open"); };

  return (
    <div className={cn("grid items-start gap-6", side && "grid-cols-[minmax(0,1fr)_420px]")}>
      <div className="min-w-0">
        <section aria-label="En marche" className="scene mb-6 rounded-2xl p-6 text-white">
          <h1 className="font-display text-3xl font-bold lining-nums">
            {running.length ? `${running.length} ${running.length > 1 ? "apps en marche" : "app en marche"}` : "Rien ne tourne"}
          </h1>
          <p className="mt-1 text-white/80">
            {running.length
              ? `${running.length > 1 ? "Elles utilisent" : "Elle utilise"} ${bytes(running.reduce((s, a) => s + a.memory, 0))} de mémoire et ${percent(running.reduce((s, a) => s + (a.cpu ?? 0), 0))} du processeur. Choisis un port pour ouvrir l'app.`
              : "Démarre une app dans la liste : son port s'allume ici."}
          </p>
          {running.length > 0 && (
            <ul className="mt-5 flex flex-wrap gap-3">
              {running.map((a) => (
                <li key={a.id}>
                  <button type="button" disabled={!canOpen(a)} onClick={() => openApp(a)}
                    className="flex items-center gap-3 rounded-lg bg-black/25 p-1.5 pr-4 text-left transition-colors hover:bg-black/45 disabled:opacity-70">
                    <span className={cn("flex h-12 min-w-20 items-center justify-center rounded-md px-3 text-2xl font-bold tabular-nums", a.state === "starting" ? "border border-dashed border-[#e2bc4a] text-[#e2bc4a]" : "bg-primary text-primary-foreground")}>{a.port ?? a.ports[0] ?? "–"}</span>
                    <span className="font-medium">{a.name}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <div className="mb-4 flex flex-wrap items-center gap-3">
          <div className="relative min-w-48 flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
            <Input ref={search} type="search" aria-label="Chercher une app" placeholder="Nom ou port" className="pl-9" value={query} onChange={(e) => setQuery(e.target.value)} />
          </div>
          <div role="group" aria-label="Filtrer" className="flex rounded-lg bg-muted p-1 text-sm">
            {FILTERS.map(([id, label]) => (
              <button key={id} type="button" aria-pressed={filter === id} onClick={() => setFilter(id)}
                className={cn("rounded-md px-3 py-1", filter === id ? "bg-card font-medium shadow-sm" : "text-muted-foreground hover:text-foreground")}>{label}</button>
            ))}
          </div>
          <div role="group" aria-label="Affichage" className="flex rounded-lg bg-muted p-1">
            {([["list", "Liste", List], ["cards", "Cartes", LayoutGrid]] as const).map(([id, label, Icon]) => (
              <button key={id} type="button" aria-pressed={view === id} aria-label={label} title={label} onClick={() => setView(id)}
                className={cn("rounded-md px-2 py-1.5", view === id ? "bg-card shadow-sm" : "text-muted-foreground hover:text-foreground")}><Icon className="size-4" aria-hidden /></button>
            ))}
          </div>
          {wide && !side && <Button variant="outline" onClick={() => setPanel("open")}><PanelRightOpen />Afficher la fiche</Button>}
          <Button onClick={() => setForm(null)}><Plus />Ajouter une app</Button>
        </div>

        {status.series.running && (
          <p role="status" className="mb-4 flex items-center gap-3 rounded-lg border border-gold p-2 pl-3 text-sm">
            <LoaderCircle className="size-4 shrink-0 animate-spin text-gold" aria-hidden />
            <span className="flex-1">{status.series.title} : {status.series.step || "préparation"}</span>
            <Button size="sm" variant="ghost" onClick={() => api("/api/series/cancel", {}).then(refresh).catch((e: Error) => toast.error(e.message))}>Interrompre</Button>
          </p>
        )}
        {groups.length === 0 && (
          <p className="rounded-xl border border-dashed p-8 text-center text-muted-foreground">
            {status.apps.length ? "Aucune app ne correspond à cette recherche." : "Ajoute un dossier et la commande qui le démarre."}
          </p>
        )}
        {groups.map(([group, apps]) => (
          <section key={group} className="mb-6">
            <div className="mb-2 flex items-center gap-1 pl-1">
              <h2 className="font-medium">{group}</h2>
              <DropdownMenu>
                <DropdownMenuTrigger asChild><Button size="icon-sm" variant="ghost" className="text-muted-foreground" aria-label={`Organiser la catégorie ${group}`}><MoreHorizontal /></Button></DropdownMenuTrigger>
                <DropdownMenuContent align="start">
                  <DropdownMenuItem onSelect={() => rename(group)}><Pencil />Renommer</DropdownMenuItem>
                  <DropdownMenuItem disabled={order[0] === group} onSelect={() => move(group, -1)}><ArrowUp />Monter</DropdownMenuItem>
                  <DropdownMenuItem disabled={order.at(-1) === group} onSelect={() => move(group, 1)}><ArrowDown />Descendre</DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
              <GroupActions group={group} all={status.apps.filter((a) => a.group === group)} busy={status.series.running} run={together} confirm={confirm} />
            </div>
            <ul className={view === "list" ? "divide-y overflow-hidden rounded-xl border bg-card" : "grid grid-cols-[repeat(auto-fill,minmax(min(100%,250px),1fr))] gap-3"}>
              {apps.map((a) => (
                <Item key={a.id} card={view === "cards"} app={a} gpus={status.machine.gpus} busy={busy.has(a.id)} selected={side && current?.id === a.id} act={act}
                  select={() => select(a)} edit={() => edit(a)} classify={classify} />
              ))}
            </ul>
          </section>
        ))}
      </div>

      {wide ? side && (
        <aside aria-label="Détail de l'app" className="sticky top-6 h-[calc(100dvh-48px)] overflow-auto rounded-2xl border bg-card">{detail}</aside>
      ) : (
        <Sheet open={!!selected && !!current} onOpenChange={(o) => !o && setSelected(null)}>
          <SheetContent className="w-full gap-0 overflow-auto bg-card sm:max-w-lg">
            <SheetTitle className="sr-only">{current?.name}</SheetTitle>
            <SheetDescription className="sr-only">État, réglages et journal</SheetDescription>
            {detail}
          </SheetContent>
        </Sheet>
      )}
      <CategoryDialog naming={naming} onClose={() => setNaming(null)} />
      <AppForm app={form?.tunnel ? undefined : form} apps={status.apps} services={status.services} categories={order} onClose={() => setForm(undefined)} onSaved={refresh} />
      <TunnelForm app={form?.tunnel ? form : undefined} apps={status.apps} hosts={form?.tunnel ? hosts : []} onClose={() => setForm(undefined)} onSaved={async () => refresh()} />
    </div>
  );
}

/** Tout démarrer dans l'ordre des besoins, ou tout arrêter. */
function GroupActions({ group, all, busy, run, confirm }: {
  group: string; all: LocalApp[]; busy: boolean; run: (a: "start" | "stop", group: string) => void; confirm: ReturnType<typeof useConfirm>;
}) {
  const on = all.filter(isOn);
  if (all.length < 2) return null;
  return (
    <span className="ml-auto flex gap-1">
      {on.length > 0 && <Button size="sm" variant="ghost" disabled={busy} aria-label={`Tout arrêter dans ${group}`} onClick={() => confirm({
        title: `Arrêter ${on.length > 1 ? `les ${on.length} apps` : "l'app"} de ${group} ?`, action: "Tout arrêter", text: `${on.map((a) => a.name).join(", ")}.`, run: () => run("stop", group),
      })}><Square />Tout arrêter</Button>}
      {on.length < all.length && <Button size="sm" variant="ghost" disabled={busy} aria-label={`Tout démarrer dans ${group}`} onClick={() => run("start", group)}><Play className="text-gold" />Tout démarrer</Button>}
    </span>
  );
}

type Classify = { names: string[]; to: (app: LocalApp, name: string) => void; create: (app: LocalApp) => void };
const AUTO = "\u0000auto";

/** Une app, en ligne ou en carte. Le nom couvre toute la surface : cliquer n'importe où ouvre la fiche. */
function Item({ card, app, gpus, busy, selected, act, select, edit, classify }: {
  card: boolean; app: LocalApp; gpus: Gpu[]; busy: boolean; selected: boolean; act: Act; select: () => void; edit: () => void; classify: Classify;
}) {
  const on = isOn(app), installing = app.state === "installing";
  const plate = <Plate port={app.port ?? app.ports[0]} state={app.state} />;
  const text = (
    <div className="min-w-0 flex-1">
      <button type="button" onClick={select} aria-current={selected || undefined} className="max-w-full text-left font-medium break-words after:absolute after:inset-0">{app.name}</button>
      <p className={cn("text-sm", STATES[app.state].text)}>{STATES[app.state].label}</p>
      {on && app.tunnel?.reverse && <PortCopy port={app.tunnel.remote} where={`sur ${app.tunnel.alias}`} />}
      {on && mainPort(app) && app.tunnel && !app.tunnel.web && <PortCopy port={mainPort(app)} />}
      {on && mainPort(app) && <PortLink port={mainPort(app)} scheme={app.schemes[mainPort(app)]} open={() => openApp(app)} />}
      {on && <p className="text-sm text-muted-foreground tabular-nums">CPU {percent(app.cpu)}, {gpus.filter((g) => g.per_app).map((g) => `GPU ${g.short} ${percent(gpuOf(app, g))}, `)}{bytes(app.memory)}</p>}
      {app.git && <p className="flex items-center gap-1.5 text-sm text-muted-foreground"><GitBranch className="size-3.5 shrink-0" aria-hidden /><span className="min-w-0 truncate" title={gitText(app.git)}>{gitText(app.git)}</span></p>}
      <Hints app={app} />
    </div>
  );
  const label = card ? "" : "max-sm:hidden", size = { size: "sm", variant: "outline", disabled: busy, className: card ? "w-full" : "" } as const;
  const main = installing
    ? <Button {...size} onClick={() => act(app, "stop")} aria-label={`Annuler l'installation de ${app.name}`}><Square /><span className={label}>Annuler</span></Button>
    : app.install && !on
    ? <Button {...size} onClick={() => { select(); act(app, "install"); }} aria-label={`Installer les dépendances de ${app.name}`}><Download className="text-gold" /><span className={label}>Installer les dépendances</span></Button>
    : on
    ? <Button {...size} onClick={() => act(app, "stop")} aria-label={`Arrêter ${app.name}`}><Square /><span className={label}>Arrêter</span></Button>
    : <Button {...size} onClick={() => act(app, "start")} aria-label={`Démarrer ${app.name}`}><Play className="text-gold" /><span className={label}>Démarrer</span></Button>;
  const menu = (
    <DropdownMenu>
      <DropdownMenuTrigger asChild><Button size="icon-sm" variant="ghost" aria-label={`Autres actions pour ${app.name}`}><MoreHorizontal /></Button></DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {on && canOpen(app) && <DropdownMenuItem onSelect={() => openApp(app)}><ExternalLink />Ouvrir</DropdownMenuItem>}
        {on && <DropdownMenuItem disabled={busy} onSelect={() => act(app, "restart")}><RotateCw />Relancer</DropdownMenuItem>}
        <DropdownMenuItem onSelect={edit}><Pencil />Modifier</DropdownMenuItem>
        <DropdownMenuSub>
          <DropdownMenuSubTrigger className="gap-2 [&_svg:not([class*='text-'])]:text-muted-foreground"><FolderInput className="size-4" />Ranger dans</DropdownMenuSubTrigger>
          <DropdownMenuSubContent>
            <DropdownMenuRadioGroup value={app.category ?? AUTO} onValueChange={(v) => classify.to(app, v === AUTO ? "" : v)}>
              <DropdownMenuRadioItem value={AUTO}>Automatique, d'après le dossier</DropdownMenuRadioItem>
              <DropdownMenuSeparator />
              {classify.names.map((n) => <DropdownMenuRadioItem key={n} value={n}>{n}</DropdownMenuRadioItem>)}
            </DropdownMenuRadioGroup>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={() => classify.create(app)}><Plus />Nouvelle catégorie</DropdownMenuItem>
          </DropdownMenuSubContent>
        </DropdownMenuSub>
        {!on && !installing && app.install && <DropdownMenuItem disabled={busy} onSelect={() => act(app, "start")}><Play />Démarrer quand même</DropdownMenuItem>}
        {!on && !installing && app.manager && !app.install && <DropdownMenuItem disabled={busy} onSelect={() => { select(); act(app, "install"); }}><Download />Réinstaller les dépendances</DropdownMenuItem>}
        {!on && !installing && <><DropdownMenuSeparator /><DropdownMenuItem variant="destructive" onSelect={() => act(app, "delete")}><Trash2 />Retirer de la liste</DropdownMenuItem></>}
      </DropdownMenuContent>
    </DropdownMenu>
  );
  const tint = selected && "bg-plum/40 hover:bg-plum/40 dark:bg-plum/50 dark:hover:bg-plum/50";
  return card ? (
    <li className={cn("relative flex flex-col gap-3 rounded-xl border bg-card p-4 transition-colors hover:bg-muted/60", tint)}>
      <div className="flex items-start justify-between">{plate}<div className="relative z-10">{menu}</div></div>
      {text}
      <div className="relative z-10">{main}</div>
    </li>
  ) : (
    <li className={cn("relative flex items-center gap-4 p-3 transition-colors hover:bg-muted/60", tint)}>
      {plate}{text}
      <div className="relative z-10 flex items-center gap-1">{main}{menu}</div>
    </li>
  );
}
