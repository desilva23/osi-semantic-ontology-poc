"use client";

import { createContext, useContext, useEffect, useState } from "react";

type Modes = {
  construction: boolean;
  setConstruction: (v: boolean) => void;
  demo: boolean;
  setDemo: (v: boolean) => void;
};

const ModesContext = createContext<Modes | null>(null);

export function ModesProvider({ children }: { children: React.ReactNode }) {
  const [construction, setConstruction] = useState(false);
  const [demo, setDemo] = useState(false);

  useEffect(() => {
    document.documentElement.dataset.construction = construction ? "on" : "off";
  }, [construction]);

  return (
    <ModesContext.Provider value={{ construction, setConstruction, demo, setDemo }}>{children}</ModesContext.Provider>
  );
}

export function useModes(): Modes {
  const ctx = useContext(ModesContext);
  if (!ctx) throw new Error("useModes must be used inside ModesProvider");
  return ctx;
}
