import { X } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import type { Actor } from "../lib/api";

export function NpcPresenceStrip({
  actors,
  disabled,
  onInsertToken,
}: {
  actors: Actor[];
  disabled: boolean;
  onInsertToken: (token: string) => void;
}) {
  if (!actors.length) return null;
  return (
    <div className="npc-presence-strip" role="region" aria-label="Nhân vật đang có mặt">
      <div className="chat-column npc-presence-inner">
        <span className="presence-label">Có mặt:</span>
        <div className="presence-scroll">
          {actors.map((actor) => (
            <button
              key={actor.id}
              type="button"
              className="suggested-chip presence-chip"
              disabled={disabled}
              onClick={() => onInsertToken(`@${actor.name} `)}
            >
              @{actor.name}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

export function MobileDrawer({
  open,
  title,
  onClose,
  children,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="sheet-backdrop" onClick={onClose}>
      <div
        className="mobile-drawer-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="mobile-drawer-title"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="sheet-header">
          <h2 id="mobile-drawer-title">{title}</h2>
          <button
            type="button"
            className="icon-button"
            aria-label={`Đóng ${title}`}
            onClick={onClose}
          >
            <X size={18} aria-hidden="true" />
          </button>
        </header>
        <div className="sheet-body">{children}</div>
      </div>
    </div>
  );
}

export function MobileBottomSheet({
  open,
  title,
  onClose,
  children,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="sheet-backdrop is-bottom" onClick={onClose}>
      <div
        className="mobile-bottom-sheet"
        role="dialog"
        aria-modal="true"
        aria-labelledby="mobile-sheet-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="sheet-grabber" aria-hidden="true" />
        <header className="sheet-header">
          <h2 id="mobile-sheet-title">{title}</h2>
          <button
            type="button"
            className="icon-button"
            aria-label={`Đóng ${title}`}
            onClick={onClose}
          >
            <X size={18} aria-hidden="true" />
          </button>
        </header>
        <div className="sheet-body">{children}</div>
      </div>
    </div>
  );
}
