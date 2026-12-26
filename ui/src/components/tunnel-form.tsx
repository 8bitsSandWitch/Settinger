import { useState } from "react";
import { api, type LocalApp, type SshHost } from "@/lib/api";
import { Choice, Field, FormDialog } from "./form-dialog";

/** Port du serveur, puis port proposé ici : décalé, pour ne pas gêner la même base installée sur ce PC. */
const KINDS: Record<string, [string, number, number]> = {
  postgres: ["PostgreSQL", 5432, 5433], mysql: ["MySQL ou MariaDB", 3306, 3307], redis: ["Redis", 6379, 6380], mongo: ["MongoDB", 27017, 27018], web: ["Site ou tableau de bord web", 80, 8088],
};

type Props = { app: LocalApp | null | undefined; apps: LocalApp[]; hosts: SshHost[]; onClose: () => void; onSaved: () => Promise<void> };

/** `app` : undefined ferme la fenêtre, null crée un tunnel. */
export function TunnelForm(props: Props) {
  return <Form key={props.app === undefined ? "closed" : props.app?.id ?? "new"} {...props} />;
}

function Form({ app, apps, hosts, onClose, onSaved }: Props) {
  const t = app?.tunnel, own = apps.filter((a) => a.port && !a.tunnel);
  const [reverse, setReverse] = useState(t?.reverse ?? false);
  const [alias, setAlias] = useState(t?.alias ?? hosts[0]?.alias ?? "");
  const [kind, setKind] = useState(t ? Object.keys(KINDS).find((k) => KINDS[k][1] === t.remote) ?? "" : "postgres");
  const [picked, setPicked] = useState(own.find((a) => a.id === t?.app)?.id ?? own[0]?.id ?? "");
  const [remote, setRemote] = useState(String(t?.remote ?? 5432)), [local, setLocal] = useState(String(t?.local ?? 5433));
  const choose = (k: string) => { setKind(k); if (KINDS[k]) { setRemote(String(KINDS[k][1])); setLocal(String(KINDS[k][2])); } };
  // même port des deux côtés : c'est le plus simple à retenir
  const pick = (id: string) => { setPicked(id); const p = own.find((a) => a.id === id)?.port; if (p) { setLocal(String(p)); setRemote(String(p < 1024 ? 8080 : p)); } };
  const turn = (v: string) => { const r = v === "out"; setReverse(r); if (r) pick(picked); else choose(kind || "postgres"); };
  const near = <Field id="local" label={reverse ? "Port de l'app sur ce PC" : "Port sur ce PC"} type="number" required min={reverse ? 1 : 1024} max={65535} value={local} onChange={(e) => setLocal(e.target.value)} />;
  const far = <Field id="remote" label="Port sur le serveur" type="number" required min={reverse ? 1024 : 1} max={65535} value={remote} onChange={(e) => setRemote(e.target.value)} />;
  return (
    <FormDialog open={app !== undefined} onClose={onClose} action="Enregistrer" title={app ? `Modifier ${app.name}` : "Ajouter un tunnel"}
      text={reverse ? "Ton app reste sur ce PC, et le serveur peut l'ouvrir sur son propre localhost." : "Seuls les programmes de ce PC pourront l'utiliser."}
      submit={async (f) => { await api("/api/access", { action: "tunnel", id: app?.id, name: f.name, host: f.host, alias, remote, local, reverse, app: picked }); await onSaved(); }}>
      <Choice id="way" label="Sens" value={reverse ? "out" : "in"} set={turn} items={[["in", "Ouvrir un service du serveur ici"], ["out", "Rendre une app visible du serveur"]]} />
      <Field id="name" label="Nom" required maxLength={80} placeholder={reverse ? "Démo de la boutique" : "Base de production"} defaultValue={app?.name} />
      <Choice id="server" label="Serveur" value={alias} set={setAlias} items={hosts.map((h) => [h.alias, h.alias])} note="Cette liste vient de l'onglet Serveurs." />
      {reverse ? own.length === 0 ? <p className="text-sm text-gold">Ajoute d'abord ton app dans la page Apps, avec son port.</p> : <Choice id="app" label="App à rendre visible" value={picked} set={pick} items={own.map((a) => [a.id, `${a.name} (${a.port})`])} />
        : <Choice id="kind" label="Service à ouvrir" value={kind} set={choose} none="Autre" items={Object.entries(KINDS).map(([k, [l]]) => [k, l])} />}
      <div className="grid gap-4 sm:grid-cols-2">{reverse ? <>{near}{far}</> : <>{far}{near}</>}</div>
      {reverse ? <p className="text-sm text-muted-foreground">Toute personne connectée au serveur pourra ouvrir l'app, sans code. Si l'option GatewayPorts du serveur est sur « yes », tout son réseau le pourra aussi : vérifie-le auprès de son administrateur. Le tunnel se coupe quand l'app s'arrête. Pour la montrer sur Internet, il faut en plus un serveur web comme nginx ou Caddy.</p>
        : <Field id="host" label="Adresse du service, vue du serveur" placeholder="localhost" defaultValue={t && t.host !== "localhost" ? t.host : ""} note="Laisse vide si le service tourne sur le serveur lui-même." />}
    </FormDialog>
  );
}
