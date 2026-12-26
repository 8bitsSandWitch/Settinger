import { Globe, Play, RotateCw, Square } from "lucide-react";
import { PortCopy, PortLink } from "@/components/address";
import { Explore } from "@/components/explore";
import { useConfirm } from "@/components/confirm";
import { Plate } from "@/components/plate";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { shortPath, type OtherPort, type Service } from "@/lib/api";
import { cn } from "@/lib/utils";

export type Run = (key: string, pending: string, url: string, body: object, done: string) => void;

export function PageTitle({ title, action, children }: { title: string; action?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0">
        <h1 className="font-display text-3xl font-bold wrap-anywhere lining-nums">{title}</h1>
        <p className="mt-1 max-w-[70ch] wrap-anywhere text-muted-foreground">{children}</p>
      </div>
      {action}
    </div>
  );
}

export function ServicesView({ services, busy, run }: { services: Service[]; busy: Set<string>; run: Run }) {
  const VERBS = { start: ["Démarrage", "démarré"], stop: ["Arrêt", "arrêté"], restart: ["Relance", "relancé"] } as const;
  return (
    <>
      <PageTitle title="Services">Bases de données et serveurs installés sur Ubuntu. Le système demande ton mot de passe avant chaque action.</PageTitle>
      <ul className="divide-y rounded-xl border bg-card">
        {services.map((s) => {
          const name = s.name.replace(".service", ""), off = busy.has(s.name);
          const go = (a: keyof typeof VERBS) => () => run(s.name, `${VERBS[a][0]} de ${name}. Ubuntu peut demander ton mot de passe.`, "/api/service", { name: s.name, action: a }, `${name} ${VERBS[a][1]}`);
          return (
            <li key={s.name} className="flex flex-wrap items-center gap-4 p-4">
              <span aria-hidden className={cn("h-9 w-1.5 rounded-full", s.active ? "bg-primary" : "bg-muted-foreground/30")} />
              <div className="min-w-40 flex-1">
                <p className="font-medium">{name}</p>
                <p className="text-sm text-muted-foreground"><span className={s.active ? "text-ok" : ""}>{s.active ? "En marche" : "Arrêté"}</span>, {s.desc}</p>
                {s.active && s.port && (s.web ? <PortLink port={s.port} scheme={s.scheme} /> : <PortCopy port={s.port} />)}
              </div>
              <div className="flex gap-2">
                {s.active ? (
                  <>
                    {s.explore && <Explore name={name} target={{ service: s.name }} />}
                    <Button size="sm" variant="ghost" disabled={off} onClick={go("restart")}><RotateCw />Relancer</Button>
                    <Button size="sm" variant="outline" disabled={off} onClick={go("stop")}><Square />Arrêter</Button>
                  </>
                ) : <Button size="sm" variant="outline" disabled={off} onClick={go("start")}><Play className="text-gold" />Démarrer</Button>}
              </div>
            </li>
          );
        })}
      </ul>
    </>
  );
}

export function PortsView({ others, busy, run }: { others: OtherPort[]; busy: Set<string>; run: Run }) {
  const confirm = useConfirm();
  return (
    <>
      <PageTitle title="Autres ports">Tes programmes qui écoutent sur un port sans être dans la liste d'apps. Utile pour libérer un port bloqué.</PageTitle>
      {others.length === 0 && <p className="rounded-xl border border-dashed p-8 text-center text-muted-foreground">Aucun autre port ouvert.</p>}
      <ul className="divide-y rounded-xl border bg-card empty:hidden">
        {others.map((o) => (
          <li key={o.port} className="flex flex-wrap items-center gap-4 p-4">
            <Plate port={o.port} state="running" />
            <div className="min-w-48 flex-1">
              <p className="font-mono text-sm break-all">{o.cmd}</p>
              <p className="text-sm text-muted-foreground">{shortPath(o.cwd)}</p>
              <PortLink port={o.port} scheme={o.scheme} />
              {o.public && <Badge variant="outline" className="mt-1 border-gold text-gold"><Globe />Visible sur tout le réseau</Badge>}
            </div>
            <Button size="sm" variant="outline" disabled={busy.has(`p${o.port}`)} onClick={() => confirm({
              title: `Arrêter le programme du port ${o.port} ?`, text: o.cmd, action: "Arrêter",
              run: () => run(`p${o.port}`, `Arrêt du port ${o.port}`, "/api/port/stop", { port: o.port }, `Port ${o.port} libéré`),
            })}><Square />Arrêter</Button>
          </li>
        ))}
      </ul>
    </>
  );
}
