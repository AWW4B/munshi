import { Button } from "./ui/Button";

/** Shown once: the only way back in if the Business Owner forgets the password. */
export function RecoveryCode({ code, onDone }) {
  return (
    <div role="status">
      <p><b>Your recovery code</b></p>
      <p className="recovery-code" style={{ fontSize: "1.4rem", letterSpacing: "0.08em", userSelect: "all" }}>
        <code>{code}</code>
      </p>
      <p className="muted">
        Write it on paper and keep it safe. If you forget your password, this code sets a new one.
        It is shown only now, and anyone who has it can take over the shop.
      </p>
      <Button size="lg" onClick={onDone}>I have saved it</Button>
    </div>
  );
}
