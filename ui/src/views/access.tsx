import { Copy, KeyRound, LoaderCircle, MoreHorizontal, Pencil, Play, Plus, PlugZap, Square, SquareTerminal, Trash2, TriangleAlert, UserRound } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { PortCopy, PortLink } from "@/components/address";
import type { Act } from "@/components/app-detail";
import { useConfirm } from "@/components/confirm";
import { Choice, Field, FormDialog } from "@/components/form-dialog";
import { Explore } from "@/components/explore";
import { STATES } from "@/components/plate";
import { TunnelForm } from "@/components/tunnel-form";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { api, isOn, shortPath, usePoll, type Access, type Identity, type LocalApp, type Repo, type SshHost, type Status } from "@/lib/api";
import { useSaved } from "@/lib/use-saved";
import { cn } from "@/lib/utils";
import { PageTitle } from "./system";

const TABS = [["git", "Identités git"], ["keys", "Clés SSH"], ["hosts", "Serveurs"], ["tunnels", "Tunnels"]] as const;
const fail = (e: Error) => toast.error(e.message);
const copy = (text: string, done: string) => navigator.clipboard.writeText(text).then(() => toast.success(done), () => toast.error("Copie refusée par le navigateur."));
type Send = (body: object) => Promise<unknown>;

export function AccessView({ status, busy, act, reload }: { status: Status | null; busy: Set<string>; act: Act; reload: () => Promise<void> }) {
  const { data: d, error, refresh } = usePoll<Access>("/api/access", 8000);
  const [tab, setTab] = useSaved("access-tab", ["git", "keys", "hosts", "tunnels"]);
  if (!d) return <p className={error ? "text-bad" : "text-muted-foreground"}>{error ?? "Lecture des dépôts et des clés…"}</p>;
  const send: Send = async (body) => { const r = await api("/api/access", body); await refresh(); return r; };
  const props = { d, send };
  return (
    <>
      <PageTitle title="Git et SSH">Avec quel compte chaque projet est signé et envoyé, et comment ce PC se connecte à tes serveurs.</PageTitle>
      <div role="group" aria-label="Rubriques" className="mb-6 flex w-fit max-w-full overflow-x-auto whitespace-nowrap rounded-lg bg-muted p-1 text-sm">
        {TABS.map(([id, label]) => (
          <button key={id} type="button" aria-pressed={tab === id} onClick={() => setTab(id)}
            className={cn("rounded-md px-3 py-1", tab === id ? "bg-card font-medium shadow-sm" : "text-muted-foreground hover:text-foreground")}>{label}</button>
        ))}
      </div>
      {tab === "git" ? <GitTab {...props} /> : tab === "keys" ? <KeysTab {...props} /> : tab === "hosts" ? <HostsTab {...props} /> : <TunnelsTab d={d} apps={status?.apps ?? []} busy={busy} act={act} reload={reload} />}
    </>
  );
}

function Head({ title, text, children }: { title: string; text: string; children?: React.ReactNode }) {
  return (
    <div className="mb-3 flex flex-wrap items-center gap-3">
      <div className="min-w-56 flex-1"><h2 className="font-medium">{title}</h2><p className="text-sm text-muted-foreground">{text}</p></div>
      {children}
    </div>
  );
}

const Empty = ({ children }: { children: React.ReactNode }) => <p className="rounded-xl border border-dashed p-8 text-center text-muted-foreground">{children}</p>;

/* ---------- identités ---------- */

type Draft = Partial<Omit<Identity, "owners">> & { owners?: string };

/** Identités déjà utilisées dans les dépôts mais pas encore enregistrées. */
function suggestions(d: Access): Draft[] {
  const taken = new Set(d.identities.flatMap((i) => i.owners.map((o) => o.toLowerCase())));
  const out = new Map<string, Draft & { list: Set<string> }>();
  for (const r of [...d.repos, { ...d.default, remote: null }]) {
    const key = r.email.toLowerCase();
    if (!key || d.identities.some((i) => i.email.toLowerCase() === key)) continue;
    const s = out.get(key) ?? { label: r.name, name: r.name, email: r.email, list: new Set<string>() };
    if (r.remote?.owner && !taken.has(r.remote.owner.toLowerCase())) s.list.add(r.remote.owner);
    out.set(key, s);
  }
  return [...out.values()].map(({ list, ...s }) => ({ ...s, owners: [...list].join(", ") }));
}

function GitTab({ d, send }: { d: Access; send: Send }) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const confirm = useConfirm();
  const found = suggestions(d);
  const repos = [...d.repos].sort((a, b) => Number(!!b.warning) - Number(!!a.warning) || a.path.localeCompare(b.path));
  const alerts = repos.filter((r) => r.warning).length;
  return (
    <>
      <section className="mb-8">
        <Head title="Tes identités" text="Le nom et l'e-mail qui signent tes commits. Rattache-leur tes comptes pour être prévenu d'une erreur.">
          <Button onClick={() => setDraft({})}><Plus />Ajouter une identité</Button>
        </Head>
        <ul className="grid gap-3 md:grid-cols-2">
          {d.identities.map((i) => (
            <li key={i.id} className="flex items-start gap-3 rounded-xl border bg-card p-4">
              <UserRound className="mt-0.5 size-5 shrink-0 text-gold" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="font-medium">{i.label}</p>
                <p className="text-sm wrap-anywhere text-muted-foreground">{i.name}, {i.email}</p>
                <p className="text-sm wrap-anywhere text-muted-foreground">{i.owners.length ? `Comptes : ${i.owners.join(", ")}` : "Aucun compte rattaché"}{i.host && `. Envoie par « ${i.host} »`}</p>
              </div>
              <Button size="icon-sm" variant="ghost" aria-label={`Modifier ${i.label}`} title="Modifier" onClick={() => setDraft({ ...i, owners: i.owners.join(", ") })}><Pencil /></Button>
              <Button size="icon-sm" variant="ghost" aria-label={`Oublier ${i.label}`} title="Oublier" onClick={() => confirm({
                title: `Oublier ${i.label} ?`, action: "Oublier", text: "Tes projets gardent leurs réglages actuels.", run: () => { send({ action: "identity-delete", id: i.id }).catch(fail); },
              })}><Trash2 /></Button>
            </li>
          ))}
          {found.map((s) => (
            <li key={s.email} className="flex items-start gap-3 rounded-xl border border-dashed p-4">
              <UserRound className="mt-0.5 size-5 shrink-0 text-muted-foreground" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="font-medium">{s.name || "Sans nom"}</p>
                <p className="text-sm wrap-anywhere text-muted-foreground">{s.email}</p>
                <p className="text-sm text-muted-foreground">Trouvée dans tes projets</p>
              </div>
              <Button size="sm" variant="outline" onClick={() => setDraft(s)}>Enregistrer</Button>
            </li>
          ))}
        </ul>
      </section>

      <section>
        <Head title="Tes projets" text={alerts ? `${alerts} ${alerts > 1 ? "projets à vérifier" : "projet à vérifier"} avant ton prochain envoi.` : d.identities.some((i) => i.owners.length) ? "Rien à signaler." : "Enregistre tes identités et leurs comptes pour repérer les erreurs."} />
        {repos.length ? (
          <ul className="divide-y rounded-xl border bg-card">{repos.map((r) => <RepoRow key={r.path} r={r} d={d} send={send} />)}</ul>
        ) : <Empty>Aucun dépôt git trouvé dans les dossiers analysés. Tu peux les changer dans la page Packages.</Empty>}
      </section>
      <IdentityForm key={draft ? draft.id ?? draft.email ?? "new" : "closed"} draft={draft} hosts={d.hosts} onClose={() => setDraft(null)} send={send} />
    </>
  );
}

function RepoRow({ r, d, send }: { r: Repo; d: Access; send: Send }) {
  const confirm = useConfirm();
  const name = r.path.split("/").at(-1);
  const apply = (i: Identity) => confirm({
    title: `Utiliser ${i.label} pour ${name} ?`, action: "Changer",
    text: `Les prochains commits seront signés ${i.name}, ${i.email}.${i.host && r.remote?.ssh && i.host !== r.remote.host ? ` Si « ${i.host} » mène au même site, l'envoi passera par lui.` : ""} Les anciens commits ne changent pas.`,
    run: () => { send({ action: "apply", path: r.path, id: i.id }).then(() => toast.success(`${name} utilise ${i.label}`)).catch(fail); },
  });
  const expected = d.identities.find((i) => i.id === r.expected), current = d.identities.find((i) => i.id === r.identity);
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 p-3">
      <div className="min-w-56 flex-1">
        <p className="font-medium">{name}</p>
        <p className="text-sm wrap-anywhere text-muted-foreground">{shortPath(r.path)}</p>
        {r.warning && <p className="mt-1 flex items-start gap-1.5 text-sm text-gold"><TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />{r.warning}</p>}
      </div>
      <div className="min-w-0 text-sm sm:w-72">
        <p className="wrap-anywhere">{current ? current.label : r.email || "Aucune identité"}{!r.local && r.email && <span className="text-muted-foreground">, réglage général</span>}</p>
        <p className="wrap-anywhere text-muted-foreground">{r.remote ? `${r.remote.host}, ${r.remote.path}` : "Pas de dépôt en ligne"}</p>
      </div>
      <div className="flex justify-end gap-1 sm:w-32">
        {expected && <Button size="sm" onClick={() => apply(expected)}>Corriger</Button>}
        {d.identities.length > 0 && (
          <DropdownMenu>
            <DropdownMenuTrigger asChild><Button size="icon-sm" variant="ghost" aria-label={`Changer l'identité de ${name}`}><MoreHorizontal /></Button></DropdownMenuTrigger>
            <DropdownMenuContent align="end">{d.identities.map((i) => <DropdownMenuItem key={i.id} onSelect={() => apply(i)}><UserRound />Utiliser {i.label}</DropdownMenuItem>)}</DropdownMenuContent>
          </DropdownMenu>
        )}
      </div>
    </li>
  );
}

function IdentityForm({ draft, hosts, onClose, send }: { draft: Draft | null; hosts: SshHost[]; onClose: () => void; send: Send }) {
  const [host, setHost] = useState(draft?.host ?? "");
  return (
    <FormDialog open={!!draft} onClose={onClose} action="Enregistrer" title={draft?.id ? `Modifier ${draft.label}` : "Ajouter une identité"}
      text="Rien ne change dans tes projets tant que tu ne l'y appliques pas." submit={(f) => send({ action: "identity", id: draft?.id, host, ...f })}>
      <Field id="label" label="Titre" required placeholder="Perso, Travail" defaultValue={draft?.label} />
      <Field id="name" label="Nom dans les commits" required placeholder="Prénom Nom" defaultValue={draft?.name} />
      <Field id="email" label="E-mail dans les commits" type="email" required placeholder="moi@exemple.com" defaultValue={draft?.email} note="Il est visible par tous sur un dépôt public. GitHub fournit une adresse anonyme dans tes réglages, rubrique Emails." />
      <Field id="owners" label="Comptes et organisations" placeholder="mon-compte, mon-equipe" defaultValue={draft?.owners} note="Settinger te prévient si un de leurs dépôts est signé avec une autre identité." />
      {hosts.some((h) => h.forge) && <Choice id="host" label="Serveur SSH pour l'envoi" value={host} set={setHost} none="Ne pas changer" items={hosts.filter((h) => h.forge).map((h) => [h.alias, `${h.alias} (${h.forge})`])} />}
    </FormDialog>
  );
}

/* ---------- clés ---------- */

function KeysTab({ d, send }: { d: Access; send: Send }) {
  const [adding, setAdding] = useState(false);
  return (
    <section>
      <Head title="Tes clés" text="Settinger ne lit et n'affiche jamais une clé privée. Seule la clé publique se copie : c'est elle que tu donnes à GitHub ou à un serveur.">
        <Button onClick={() => setAdding(true)}><Plus />Créer une clé</Button>
      </Head>
      {d.keys.length ? (
        <ul className="divide-y rounded-xl border bg-card">
          {d.keys.map((k) => (
            <li key={k.name} className="flex flex-wrap items-center gap-x-4 gap-y-2 p-4">
              <KeyRound className="size-5 shrink-0 text-gold" aria-hidden />
              <div className="min-w-56 flex-1">
                <p className="font-medium wrap-anywhere">{k.name} <span className="text-sm font-normal text-muted-foreground">{k.kind}</span></p>
                <p className="text-sm wrap-anywhere text-muted-foreground">{k.hosts.length ? `Utilisée pour ${k.hosts.join(", ")}` : "Aucun serveur de ta liste ne l'utilise"}{k.comment && `. Commentaire : ${k.comment}`}</p>
                <p className="font-mono text-xs break-all text-muted-foreground">{k.fingerprint}</p>
                {!k.private && <p className="text-sm text-gold">La clé privée n'est pas sur ce PC.</p>}
                {k.exposed && <p className="text-sm text-gold">D'autres comptes de ce PC peuvent la lire. Pour corriger : <code className="font-mono">chmod 600 {k.path}</code></p>}
              </div>
              <Button size="sm" variant="outline" onClick={() => copy(k.public, "Clé publique copiée")}><Copy />Copier la clé publique</Button>
            </li>
          ))}
        </ul>
      ) : <Empty>Aucune clé dans ~/.ssh. Crée la première pour te connecter à GitHub sans mot de passe.</Empty>}
      <p className="mt-4 text-sm text-muted-foreground">
        Où coller la clé publique : <a className="text-gold underline-offset-4 hover:underline" href="https://github.com/settings/ssh/new" target="_blank" rel="noopener noreferrer">GitHub</a> ou <a className="text-gold underline-offset-4 hover:underline" href="https://gitlab.com/-/user_settings/ssh_keys" target="_blank" rel="noopener noreferrer">GitLab</a>. Ensuite, teste la connexion dans Serveurs.
      </p>
      <FormDialog open={adding} onClose={() => setAdding(false)} action="Créer" title="Créer une clé" text="Une clé Ed25519, rangée dans ~/.ssh."
        submit={async (f) => {
          if (f.passphrase !== f.again) throw new Error("Les deux phrases secrètes sont différentes.");
          await send({ action: "key", name: f.name, comment: f.comment, passphrase: f.passphrase });
          toast.success(`${f.name} créée`);
        }}>
        <Field id="name" label="Nom du fichier" required placeholder="id_ed25519_perso" />
        <Field id="comment" label="Commentaire" placeholder="PC portable" note="Il est écrit dans la clé publique, pour la reconnaître plus tard." />
        <Field id="passphrase" label="Phrase secrète" type="password" autoComplete="new-password" minLength={8} note="Conseillée : sans elle, quiconque copie le fichier peut se connecter à ta place. Settinger ne la garde pas." />
        <Field id="again" label="Phrase secrète, encore une fois" type="password" autoComplete="new-password" />
      </FormDialog>
    </section>
  );
}

/* ---------- serveurs ---------- */

function HostsTab({ d, send }: { d: Access; send: Send }) {
  const [form, setForm] = useState<SshHost | "new" | null>(null);
  const [results, setResults] = useState<Record<string, { ok: boolean; text: string } | "busy">>({});
  const confirm = useConfirm();
  const test = async (alias: string) => {
    setResults((r) => ({ ...r, [alias]: "busy" }));
    const r = await api<{ ok: boolean; text: string }>("/api/access", { action: "test", alias }).catch((e: Error) => ({ ok: false, text: e.message }));
    setResults((x) => ({ ...x, [alias]: r }));
  };
  return (
    <section>
      <Head title="Tes serveurs" text="Lus dans ~/.ssh/config. Chaque changement garde une copie de l'ancien fichier dans ~/.ssh/settinger-sauvegardes.">
        <Button onClick={() => setForm("new")}><Plus />Ajouter un serveur</Button>
      </Head>
      {d.hosts.length ? (
        <ul className="divide-y rounded-xl border bg-card">
          {d.hosts.map((h) => {
            const r = results[h.alias];
            return (
              <li key={h.alias} className="flex flex-wrap items-center gap-x-4 gap-y-2 p-4">
                <div className="min-w-56 flex-1">
                  <p className="font-medium wrap-anywhere">{h.alias}{h.forge && <span className="text-sm font-normal text-muted-foreground"> {h.forge}</span>}</p>
                  <p className="text-sm wrap-anywhere text-muted-foreground">{h.user && `${h.user}@`}{h.hostname || h.alias}{h.port && `, port ${h.port}`}{h.identityfile && `, clé ${h.identityfile.split("/").at(-1)}`}</p>
                  <p role="status" className={cn("text-sm", r && r !== "busy" && (r.ok ? "text-ok" : "text-gold"))}>
                    {r === "busy" ? <span className="flex items-center gap-1.5 text-muted-foreground"><LoaderCircle className="size-3.5 animate-spin" aria-hidden />Connexion…</span> : r?.text}
                  </p>
                </div>
                <div className="flex flex-wrap gap-1">
                  <Button size="sm" variant="outline" disabled={r === "busy"} aria-label={`Tester ${h.alias}`} onClick={() => test(h.alias)}><PlugZap className="text-gold" />Tester</Button>
                  {!h.forge && (d.terminal
                    ? <Button size="sm" variant="outline" aria-label={`Ouvrir un terminal sur ${h.alias}`} onClick={() => send({ action: "terminal", alias: h.alias }).catch(fail)}><SquareTerminal />Terminal</Button>
                    : <Button size="sm" variant="outline" aria-label={`Copier la commande pour ${h.alias}`} onClick={() => copy(`ssh ${h.alias}`, "Commande copiée")}><Copy />ssh {h.alias}</Button>)}
                  {h.editable ? (
                    <DropdownMenu>
                      <DropdownMenuTrigger asChild><Button size="icon-sm" variant="ghost" aria-label={`Autres actions pour ${h.alias}`}><MoreHorizontal /></Button></DropdownMenuTrigger>
                      <DropdownMenuContent align="end">
                        <DropdownMenuItem onSelect={() => setForm(h)}><Pencil />Modifier</DropdownMenuItem>
                        <DropdownMenuItem variant="destructive" onSelect={() => confirm({
                          title: `Retirer ${h.alias} ?`, action: "Retirer", text: "Il disparaît de ~/.ssh/config. La clé et le serveur ne sont pas touchés. Les projets qui envoient par ce nom ne marcheront plus.",
                          run: () => { send({ action: "host-delete", alias: h.alias }).then(() => toast.success(`${h.alias} retiré`)).catch(fail); },
                        })}><Trash2 />Retirer</DropdownMenuItem>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  ) : <span className="self-center text-sm text-muted-foreground">Réglage particulier, à modifier dans le fichier</span>}
                </div>
              </li>
            );
          })}
        </ul>
      ) : <Empty>Aucun serveur enregistré. Ajoute-en un pour t'y connecter par son nom.</Empty>}
      <HostForm key={form === "new" ? "new" : form?.alias ?? "closed"} form={form} keys={d.keys.filter((k) => k.private)} onClose={() => setForm(null)} send={send} />
    </section>
  );
}

function HostForm({ form, keys, onClose, send }: { form: SshHost | "new" | null; keys: Access["keys"]; onClose: () => void; send: Send }) {
  const h = form === "new" || !form ? null : form;
  const [key, setKey] = useState(h?.identityfile ?? "");
  const items = keys.map((k): [string, string] => [k.path, k.name]);
  if (h?.identityfile && items.every(([v]) => v !== h.identityfile)) items.push([h.identityfile, h.identityfile]);
  return (
    <FormDialog open={!!form} onClose={onClose} action="Enregistrer" title={h ? `Modifier ${h.alias}` : "Ajouter un serveur"} text="Tu pourras ensuite t'y connecter avec « ssh » suivi de son nom."
      submit={(f) => send({ action: "host", old: h?.alias, identityfile: key, ...f })}>
      <Field id="alias" label="Nom" required placeholder="mon-serveur" defaultValue={h?.alias} note={h?.forge ? "Le changer casse l'envoi des projets qui passent par ce nom." : undefined} />
      <Field id="hostname" label="Adresse" required placeholder="192.168.1.20, serveur.exemple.com" defaultValue={h ? h.hostname || h.alias : ""} />
      <div className="grid gap-4 sm:grid-cols-[1fr_120px]">
        <Field id="user" label="Utilisateur" placeholder="Ton nom sur ce PC" defaultValue={h?.user} />
        <Field id="port" label="Port" type="number" min={1} max={65535} placeholder="22" defaultValue={h?.port} />
      </div>
      <Choice id="key" label="Clé" value={key} set={setKey} none="Celle par défaut" items={items} />
    </FormDialog>
  );
}

/* ---------- tunnels ---------- */

function TunnelsTab({ d, apps, busy, act, reload }: { d: Access; apps: LocalApp[]; busy: Set<string>; act: Act; reload: () => Promise<void> }) {
  const [form, setForm] = useState<LocalApp | null | undefined>(undefined);
  const tunnels = apps.filter((a) => a.tunnel), servers = d.hosts.filter((h) => !h.forge);
  return (
    <section>
      <Head title="Tes tunnels" text="Ouvre ici la base ou le site interne d'un serveur, ou rends une app de ce PC visible du serveur. Ils sont aussi dans la page Apps.">
        <Button disabled={!servers.length} onClick={() => setForm(null)}><Plus />Ajouter un tunnel</Button>
      </Head>
      {tunnels.length ? (
        <ul className="divide-y rounded-xl border bg-card">
          {tunnels.map((a) => {
            const t = a.tunnel!, on = isOn(a), off = busy.has(a.id);
            return (
              <li key={a.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 p-4">
                <span aria-hidden className={cn("h-9 w-1.5 rounded-full", a.state === "running" ? "bg-primary" : a.state === "failed" ? "bg-destructive" : "bg-muted-foreground/30")} />
                <div className="min-w-56 flex-1">
                  <p className="font-medium wrap-anywhere">{a.name}</p>
                  <p className="text-sm wrap-anywhere text-muted-foreground"><span className={STATES[a.state].text}>{STATES[a.state].label}</span>. {t.reverse ? `Le port ${t.remote} de ${t.alias} mène à localhost:${t.local} sur ce PC` : `Le port ${a.port} de ce PC mène à ${t.host}:${t.remote}, vu depuis ${t.alias}`}</p>
                  {a.state === "running" && (t.reverse ? <PortCopy port={t.remote} where={`sur ${t.alias}`} /> : t.web ? <PortLink port={a.port!} scheme={a.schemes[a.port!]} /> : <PortCopy port={a.port!} />)}
                  {t.why && <p className="text-sm text-gold">{t.why}</p>}
                </div>
                <div className="flex flex-wrap gap-1">
                  {a.state === "running" && t.explore && <Explore name={a.name} target={{ id: a.id }} />}
                  {on ? <Button size="sm" variant="outline" disabled={off} aria-label={`Arrêter ${a.name}`} onClick={() => act(a, "stop")}><Square />Arrêter</Button> : <>
                    <Button size="icon-sm" variant="ghost" aria-label={`Modifier ${a.name}`} title="Modifier" onClick={() => setForm(a)}><Pencil /></Button>
                    <Button size="icon-sm" variant="ghost" disabled={off} aria-label={`Retirer ${a.name}`} title="Retirer" onClick={() => act(a, "delete")}><Trash2 /></Button>
                    <Button size="sm" variant="outline" disabled={off} aria-label={`Démarrer ${a.name}`} onClick={() => act(a, "start")}><Play className="text-gold" />Démarrer</Button>
                  </>}
                </div>
              </li>
            );
          })}
        </ul>
      ) : <Empty>{servers.length ? "Aucun tunnel. Ajoute-en un pour ouvrir une base distante dans ton outil habituel." : "Ajoute d'abord ton serveur dans l'onglet Serveurs."}</Empty>}
      <TunnelForm app={form} apps={apps} hosts={servers} onClose={() => setForm(undefined)} onSaved={reload} />
    </section>
  );
}
