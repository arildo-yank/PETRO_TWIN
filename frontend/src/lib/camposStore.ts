import { useEffect, useState } from "react";
import type { CamposData } from "./types";

const KEY = "petroTwinCamposData";
export const CAMPOS_EVENT = "petroTwinCamposDataChanged";

export function saveCamposData(data: CamposData) {
  localStorage.setItem(KEY, JSON.stringify(data));
  window.dispatchEvent(new CustomEvent<CamposData>(CAMPOS_EVENT, { detail: data }));
}

export function loadCamposData(): CamposData | null {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? JSON.parse(raw) as CamposData : null;
  } catch {
    return null;
  }
}

export function useCamposData() {
  const [data, setData] = useState<CamposData | null>(() => loadCamposData());

  useEffect(() => {
    const onCampos = (e: Event) => setData((e as CustomEvent<CamposData>).detail ?? loadCamposData());
    const onStorage = (e: StorageEvent) => {
      if (e.key === KEY) setData(loadCamposData());
    };
    window.addEventListener(CAMPOS_EVENT, onCampos);
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener(CAMPOS_EVENT, onCampos);
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  return data;
}
