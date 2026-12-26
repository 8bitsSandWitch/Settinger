import { Copy, Square } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { encode } from "uqr";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api, duration, usePoll, type LocalApp, type ShareInfo } from "@/lib/api";
import { Choice } from "./form-dialog";

const copy = (text: string, done: string) => navigator.clipboard.writeText(text).then(() => toast.success(done), () => toast.error("Copie refusée par le navigateur."));

/** Partage d'une app web avec d'autres appareils, sans changer sa configuration. */
export function ShareDialog({ app, onClose }: { app: LocalApp; onClose: () => void }) {
  const { data: d, error, refresh } = usePoll<ShareInfo>(`/api/share?id=${app.id}`, 3000);
  const [ip, setIp] = useState(""), [hours, setHours] = useState("1");
  const [busy, setBusy] = useState(false), [failed, setFailed] = useState("");
  const chosen = d?.networks.find((n) => n.ip === ip) ?? d?.networks[0];
  const on = d?.share && !d.share.locked ? d.share : null;
  const used = on && d?.networks.find((n) => on.url.startsWith(`http://${n.ip}:`));
  async function send(body: object) {
    setBusy(true); setFailed("");
    try { await api("/api/share", { id: app.id, ...body }); } catch (e) { setFailed((e as Error).message); }
    await refresh();
    setBusy(false);
  }
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[calc(100dvh-32px)] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Partager {app.name}</DialogTitle>
          <DialogDescription>{on ? "Scanne le QR code, ou ouvre l'adresse sur l'autre appareil et entre le code." : "Ouvre cette app sur ton téléphone ou un autre PC. Sa configuration ne change pas."}</DialogDescription>
        </DialogHeader>
        {!d ? <p className="text-muted-foreground">{error ?? "Lecture…"}</p> : on ? (
          <div className="grid gap-4">
            <div className="flex flex-wrap items-center gap-5">
              {d.link && <Qr text={d.link} />}
              <dl className="grid min-w-0 flex-1 gap-3 text-sm">
                <div><dt className="text-muted-foreground">Adresse</dt><dd><button type="button" className="inline-flex items-center gap-1.5 text-left font-medium break-all text-gold underline-offset-4 hover:underline" onClick={() => copy(on.url, "Adresse copiée")}>{on.url}<Copy className="size-3.5 shrink-0" aria-hidden /><span className="sr-only">, copier</span></button></dd></div>
                <div><dt className="text-muted-foreground">Code</dt><dd className="text-2xl font-bold tracking-widest tabular-nums">{d.code}</dd></div>
                <div><dt className="text-muted-foreground">S'arrête dans</dt><dd>{duration(Math.max(0, Math.round(on.until - Date.now() / 1000)))}, ou dès que l'app s'arrête</dd></div>
              </dl>
            </div>
            <p className="text-sm text-muted-foreground">Le QR code contient l'accès : ne le montre qu'aux personnes invitées.{!used?.tailscale && " La connexion n'est pas chiffrée : évite les vrais mots de passe sur un Wi-Fi public."}</p>
            {d.firewall && used && <Firewall rule={used.rule} />}
            <p className="text-sm text-muted-foreground">La page s'ouvre mais ses données manquent ? Elle appelle sans doute une API sur « localhost », qui désigne alors l'autre appareil.</p>
            {failed && <p role="alert" className="text-sm text-bad">{failed}</p>}
            <Button variant="outline" className="justify-self-end" disabled={busy} onClick={() => send({ action: "stop" })}><Square />Arrêter le partage</Button>
          </div>
        ) : d.networks.length ? (
          <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); send({ action: "start", ip: chosen!.ip, hours: Number(hours) }); }}>
            {d.share?.locked && <p className="text-sm text-gold">Le dernier partage a été coupé après trop de mauvais codes.</p>}
            <Choice id="ip" label="Qui peut y accéder" value={chosen!.ip} set={setIp} items={d.networks.map((n) => [n.ip, n.tailscale ? `Mes appareils Tailscale (${n.ip})` : `Appareils du même réseau (${n.ip})`])} />
            <Choice id="hours" label="Durée" value={hours} set={setHours} items={[["1", "1 heure"], ["4", "4 heures"], ["8", "8 heures"]]} />
            <p className="text-sm text-muted-foreground">Un code sera demandé sur l'autre appareil.</p>
            {failed && <p role="alert" className="text-sm text-bad">{failed}</p>}
            <Button type="submit" className="justify-self-end" disabled={busy}>Partager</Button>
          </form>
        ) : <p className="text-muted-foreground">Ce PC n'est connecté à aucun réseau. Connecte-le, puis réessaie.</p>}
      </DialogContent>
    </Dialog>
  );
}

function Firewall({ rule }: { rule: string }) {
  const cmd = `sudo ufw allow ${rule} to any port 7100:7199 proto tcp`;
  return (
    <div className="grid gap-2 text-sm">
      <p className="text-gold">Le pare-feu de ce PC est actif. Si l'autre appareil n'arrive pas à se connecter, lance une fois :</p>
      <div className="flex items-center gap-2 rounded-lg border p-2"><code className="min-w-0 flex-1 font-mono text-[13px] break-all">{cmd}</code><Button type="button" size="icon-sm" variant="ghost" aria-label="Copier la commande" title="Copier" onClick={() => copy(cmd, "Commande copiée")}><Copy /></Button></div>
    </div>
  );
}

function Qr({ text }: { text: string }) {
  const { size, path } = useMemo(() => {
    const q = encode(text, { border: 3 });
    return { size: q.size, path: q.data.flatMap((row, y) => row.map((v, x) => (v ? `M${x} ${y}h1v1h-1z` : ""))).join("") };
  }, [text]);
  return <svg viewBox={`0 0 ${size} ${size}`} role="img" aria-label="QR code d'accès" shapeRendering="crispEdges" className="size-44 shrink-0 rounded-lg bg-white"><path d={path} fill="#000" /></svg>;
}
