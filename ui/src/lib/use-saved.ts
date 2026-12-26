import { useEffect, useState } from "react";

/** Préférence d'affichage, retenue par le navigateur. */
export function useSaved<T extends string>(key: string, values: readonly [T, ...T[]]) {
  const [value, set] = useState<T>(() => values.find((v) => v === localStorage.getItem(`settinger-${key}`)) ?? values[0]);
  useEffect(() => localStorage.setItem(`settinger-${key}`, value), [key, value]);
  return [value, set] as const;
}
