"use client";

import { useEffect, useState } from "react";
import { rememberStaffPrefix, staffPrefixOf } from "./staff-path";

// Préfixe secret de l'espace en cours, lu dans l'adresse du navigateur après l'affichage (« » avant, ou sans masque).
export function useStaffPrefix(): string {
  const [prefix, setPrefix] = useState("");
  useEffect(() => {
    setPrefix(staffPrefixOf(window.location.pathname));
    rememberStaffPrefix(window.location.pathname);
  }, []);
  return prefix;
}
