import { Database } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

/** Ouvre les tables d'une base dans un nouvel onglet. */
export function Explore({ name, target }: { name: string; target: { service: string } | { id: string } }) {
  const [busy, setBusy] = useState(false);
  async function go() {
    const tab = window.open("", "_blank"); // avant l'attente : sinon le navigateur bloque l'onglet
    if (tab) tab.opener = null;
    setBusy(true);
    const id = toast.loading("Ouverture de la base. La première fois, Settinger télécharge Adminer (0,6 Mo).");
    try {
      const { url } = await api<{ url: string }>("/api/explore", target);
      if (tab) { tab.location.href = url; toast.dismiss(id); } else toast.error("Le navigateur a bloqué le nouvel onglet. Autorise-le pour Settinger.", { id });
    } catch (e) { tab?.close(); toast.error((e as Error).message, { id, duration: 15000 }); }
    setBusy(false);
  }
  return <Button size="sm" variant="ghost" disabled={busy} aria-label={`Explorer ${name}`} title="Voir les tables et les données" onClick={go}><Database />Explorer</Button>;
}
