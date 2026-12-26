import { ArrowDown } from "lucide-react";
import { useState } from "react";
import { Meter } from "@/components/meter";
import { Button } from "@/components/ui/button";
import { bytes, gpuOf, percent, usePoll, type Program, type Resources } from "@/lib/api";
import { cn } from "@/lib/utils";
import { PageTitle } from "./system";

const KINDS = { app: "App de Settinger", program: "Programme", system: "Système" };
const SHORT = 12;

export function ResourcesView() {
  const { data, error } = usePoll<Resources>("/api/resources", 2500);
  const [sort, setSort] = useState("cpu");
  const [all, setAll] = useState(false);
  if (!data) return <p className="text-muted-foreground">{error ?? "Mesure en cours…"}</p>;

  const { machine: m, programs } = data;
  // une colonne par carte mesurée ; les autres sont expliquées au-dessus du tableau
  const columns: { key: string; label: string; value: (p: Program) => number | null }[] = [
    { key: "cpu", label: "Processeur", value: (p) => p.cpu },
    ...m.gpus.filter((g) => g.per_app).map((g) => ({ key: g.id, label: `GPU ${g.short}`, value: (p: Program) => gpuOf(p, g) })),
    { key: "memory", label: "Mémoire", value: (p) => p.memory },
  ];
  const by = (columns.find((c) => c.key === sort) ?? columns[0]).value;
  const sorted = [...programs].sort((a, b) => (by(b) ?? 0) - (by(a) ?? 0) || b.memory - a.memory);
  // les apps de Settinger restent visibles même quand elles consomment peu
  const rows = all ? sorted : sorted.filter((p, i) => i < SHORT || p.kind === "app");

  return (
    <>
      <PageTitle title="Ressources">Ce que consomme chaque programme, mis à jour toutes les 2,5 secondes. 100 % correspond à toute la machine, soit {m.cores} cœurs pour le processeur.</PageTitle>
      <section aria-label="Machine" className="mb-6 grid gap-x-8 gap-y-5 rounded-xl border bg-card p-5 sm:grid-cols-2 xl:grid-cols-3">
        <Meter label="Processeur" value={m.cpu} text={percent(m.cpu)} />
        {m.gpus.map((g) => (
          <div key={g.id}>
            <Meter label={`GPU ${g.short}`} value={g.usage} text={g.measured ? percent(g.usage) : g.note?.startsWith("Inactive") ? "inactive" : "non mesurée"} />
            <p className="mt-1.5 text-sm text-muted-foreground">{g.name}{g.note ? `. ${g.note}.` : !g.per_app && ". Usage par programme non fourni par cette carte."}</p>
          </div>
        ))}
        <Meter label="Mémoire" value={(1 - m.mem_free / m.mem_total) * 100} text={`${bytes(m.mem_total - m.mem_free)} sur ${bytes(m.mem_total)}`} />
        <Meter label="Disque" value={(1 - m.disk_free / m.disk_total) * 100} text={`${bytes(m.disk_total - m.disk_free)} sur ${bytes(m.disk_total)}`} />
      </section>

      <div className="overflow-x-auto rounded-xl border bg-card">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b">
              <th scope="col" className="p-3 text-left font-medium">Programme</th>
              {columns.map(({ key: k, label }) => (
                <th key={k} scope="col" aria-sort={sort === k ? "descending" : undefined} className="p-1.5 text-right font-medium sm:p-3">
                  <button type="button" onClick={() => setSort(k)} title={`Trier par ${label}`}
                    className={cn("inline-flex items-center gap-1 rounded", sort === k ? "text-gold" : "text-muted-foreground hover:text-foreground")}>
                    {sort === k && <ArrowDown className="size-3.5" aria-hidden />}{label}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y">
            {rows.map((p) => (
              <tr key={p.kind + p.name}>
                <td className="p-3">
                  <span className="font-medium break-words">{p.name}</span>
                  <span className={cn("block", p.kind === "app" ? "text-gold" : "text-muted-foreground")}>{KINDS[p.kind]}, {p.count} processus</span>
                </td>
                {columns.map((c) => (
                  <td key={c.key} className="p-1.5 text-right align-middle whitespace-nowrap tabular-nums sm:w-40 sm:p-3">
                    {c.key === "memory" ? bytes(p.memory) : percent(c.value(p))}
                    <span aria-hidden className="mt-1.5 ml-auto block h-1 w-full max-w-32 overflow-hidden rounded-full bg-muted">
                      <span className="ml-auto block h-full rounded-full bg-primary" style={{ width: `${Math.min(100, c.key === "memory" ? (p.memory / m.mem_total) * 100 : c.value(p) ?? 0)}%` }} />
                    </span>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length < sorted.length || all ? (
        <Button variant="ghost" className="mt-3" onClick={() => setAll(!all)}>{all ? "Afficher moins" : `Afficher les ${sorted.length} programmes`}</Button>
      ) : null}
      <p className="mt-4 max-w-[75ch] text-sm text-muted-foreground">
        Une app web affichée dans Chrome utilise le GPU à travers Chrome : cette part est comptée dans la ligne du navigateur, pas dans celle de l'app. Le GPU des programmes du système n'est pas lisible.
      </p>
    </>
  );
}
