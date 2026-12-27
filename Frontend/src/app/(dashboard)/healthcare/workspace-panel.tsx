import type { HTMLAttributes } from "react";
import styles from "./workspace-panel.module.css";

export function WorkspacePanel({ className = "", ...props }: HTMLAttributes<HTMLElement>) {
  return <section className={`${styles.panel} ${className}`} {...props} />;
}

export function WorkspacePanelBody({ className = "", ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={`${styles.body} ${className}`} {...props} />;
}

