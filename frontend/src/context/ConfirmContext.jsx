import { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";
import { Modal } from "../components/ui/Modal";
import { Button } from "../components/ui/Button";

const ConfirmContext = createContext(null);

/**
 * Promise-based confirmation dialogs:
 *   const confirm = useConfirm();
 *   if (await confirm({ title: "Archive?", message: "This cannot be undone." })) { … }
 */
export function ConfirmProvider({ children }) {
  const resolverRef = useRef(null);
  const [options, setOptions] = useState(null);

  const confirm = useCallback(
    (opts = {}) =>
      new Promise((resolve) => {
        resolverRef.current = resolve;
        setOptions({
          title: opts.title ?? "Are you sure?",
          message: opts.message ?? "",
          confirmLabel: opts.confirmLabel ?? "Confirm",
          danger: opts.danger ?? false,
        });
      }),
    [],
  );

  const settle = useCallback((result) => {
    resolverRef.current?.(result);
    resolverRef.current = null;
    setOptions(null);
  }, []);

  const value = useMemo(() => ({ confirm }), [confirm]);

  return (
    <ConfirmContext.Provider value={value}>
      {children}
      {options && (
        <Modal title={options.title} onClose={() => settle(false)}>
          <p className="confirm-message">{options.message}</p>
          <div className="modal-actions">
            <Button variant="ghost" onClick={() => settle(false)}>Cancel</Button>
            <Button variant={options.danger ? "danger" : "primary"} onClick={() => settle(true)}>
              {options.confirmLabel}
            </Button>
          </div>
        </Modal>
      )}
    </ConfirmContext.Provider>
  );
}

export function useConfirm() {
  const ctx = useContext(ConfirmContext);
  if (!ctx) throw new Error("useConfirm must be used inside <ConfirmProvider>");
  return ctx.confirm;
}
