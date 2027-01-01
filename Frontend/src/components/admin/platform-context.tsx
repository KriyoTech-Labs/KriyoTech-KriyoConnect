"use client";

import { createContext, useContext } from "react";

export type PlatformIdentityValue = {
  email: string;
  role: string;
  capabilities: string[];
};
export const PlatformIdentity = createContext<PlatformIdentityValue | null>(
  null,
);
export const usePlatformIdentity = () => useContext(PlatformIdentity);
