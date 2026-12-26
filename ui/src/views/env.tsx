import { EnvFiles } from "@/components/env-files";
import { shortPath, usePoll, type EnvProject } from "@/lib/api";
import { PageTitle } from "./system";

const toCheck = (p: EnvProject) => p.files.some((f) => f.missing || f.empty || f.tracked);

export function EnvView() {
  const { data: d, error } = usePoll<{ projects: EnvProject[] }>("/api/env", 10000);
  if (!d) return <p className={error ? "text-bad" : "text-muted-foreground"}>{error ?? "Recherche des fichiers .env…"}</p>;
  const projects = [...d.projects].sort((a, b) => Number(toCheck(b)) - Number(toCheck(a)) || a.path.localeCompare(b.path));
  const n = projects.filter(toCheck).length;
  return (
    <>
      <PageTitle title="Fichiers .env">
        {n ? `${n} ${n > 1 ? "dossiers" : "dossier"} à vérifier sur ${projects.length}. ` : ""}Les valeurs ne sont jamais affichées : seulement le nom des variables et ce qui diffère.
      </PageTitle>
      {projects.length === 0 && <p className="rounded-xl border border-dashed p-8 text-center text-muted-foreground">Aucun fichier .env dans les dossiers analysés. Tu peux les changer dans la page Packages.</p>}
      <ul className="grid gap-3">
        {projects.map((p) => {
          const models = p.files.filter((f) => f.template);
          return (
            <li key={p.path} className="rounded-xl border bg-card">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 pt-3 pb-2">
                <div className="min-w-0 flex-1">
                  <h2 className="font-medium">{p.path.split("/").at(-1)}</h2>
                  <p className="text-sm wrap-anywhere text-muted-foreground">{shortPath(p.path)}</p>
                </div>
                {models.length > 0 && <p className="text-sm wrap-anywhere text-muted-foreground">{models.length > 1 ? "Modèles" : "Modèle"} : {models.map((m) => m.name).join(", ")}</p>}
              </div>
              <EnvFiles p={p} className="border-t" />
            </li>
          );
        })}
      </ul>
    </>
  );
}
