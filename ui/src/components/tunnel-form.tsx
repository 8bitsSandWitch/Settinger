import { useState } from "react";
import { api, type LocalApp, type SshHost } from "@/lib/api";
import { Choice, Field, FormDialog } from "./form-dialog";

/** Port du serveur, puis port proposé ici : décalé, pour ne pas gêner la même base installée sur ce PC. */
const KINDS: Record<string, [string, number, number]> = {
  postgres: ["PostgreSQL", 5432, 5433], mysql: ["MySQL ou MariaDB", 3306, 3307], redis: ["Redis", 6379, 6380], mongo: ["MongoDB", 27017, 27018], web: ["Site ou tableau de bord web", 80, 8088],
};

type Props = { app: LocalApp | null | undefined; hosts: SshHost[]; onClose: () => void; onSaved: () => Promise<void> };

/** `app` : undefined ferme la fenêtre, null crée un tunnel. */
export function TunnelForm(props: Props) {
  return <Form key={props.app === undefined ? "closed" : props.app?.id ?? "new"} {...props} />;
}

function Form({ app, hosts, onClose, onSaved }: Props) {
  const t = app?.tunnel;
  const [alias, setAlias] = useState(t?.alias ?? hosts[0]?.alias ?? "");
  const [kind, setKind] = useState(t ? Object.keys(KINDS).find((k) => KINDS[k][1] === t.remote) ?? "" : "postgres");
  const [remote, setRemote] = useState(String(t?.remote ?? 5432)), [local, setLocal] = useState(String(app?.port ?? 5433));
  const choose = (k: string) => { setKind(k); if (KINDS[k]) { setRemote(String(KINDS[k][1])); setLocal(String(KINDS[k][2])); } };
  return (
    <FormDialog open={app !== undefined} onClose={onClose} action="Enregistrer" title={app ? `Modifier ${app.name}` : "Ajouter un tunnel"} text="Seuls les programmes de ce PC pourront l'utiliser."
      submit={async (f) => { await api("/api/access", { action: "tunnel", id: app?.id, name: f.name, host: f.host, alias, remote, local }); await onSaved(); }}>
      <Field id="name" label="Nom" required maxLength={80} placeholder="Base de production" defaultValue={app?.name} />
      <Choice id="server" label="Serveur" value={alias} set={setAlias} items={hosts.map((h) => [h.alias, h.alias])} />
      <Choice id="kind" label="Service à ouvrir" value={kind} set={choose} none="Autre" items={Object.entries(KINDS).map(([k, [l]]) => [k, l])} />
      <div className="grid gap-4 sm:grid-cols-2">
        <Field id="remote" label="Port sur le serveur" type="number" required min={1} max={65535} value={remote} onChange={(e) => setRemote(e.target.value)} />
        <Field id="local" label="Port sur ce PC" type="number" required min={1024} max={65535} value={local} onChange={(e) => setLocal(e.target.value)} />
      </div>
      <Field id="host" label="Adresse du service, vue du serveur" placeholder="localhost" defaultValue={t && t.host !== "localhost" ? t.host : ""} note="Laisse vide si le service tourne sur le serveur lui-même." />
    </FormDialog>
  );
}
