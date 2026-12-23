"use client";

import { type ComponentProps, type ReactNode, useEffect, useId, useRef } from "react";
import type { ApiError } from "@/lib/api";

const BUTTON = {
  primary: "bg-action text-white hover:bg-action-deep",
  quiet: "bg-white text-ink ring-1 ring-inset ring-line hover:bg-ground",
  danger: "bg-danger text-white hover:brightness-90",
};

export function Button({
  look = "primary",
  busy = false,
  className = "",
  ...props
}: ComponentProps<"button"> & { look?: keyof typeof BUTTON; busy?: boolean }) {
  return (
    <button
      type="button"
      {...props}
      disabled={props.disabled || busy}
      aria-busy={busy}
      className={`min-h-11 rounded-md px-4 font-semibold disabled:cursor-not-allowed disabled:opacity-60 ${BUTTON[look]} ${className}`}
    />
  );
}

export function Field({ label, hint, ...props }: ComponentProps<"input"> & { label: string; hint?: string }) {
  const id = useId();
  return (
    <div className="grid content-start gap-1.5">
      <label htmlFor={id} className="font-semibold">
        {label}
      </label>
      <input
        id={id}
        aria-describedby={hint ? `${id}-hint` : undefined}
        required
        {...props}
        className="min-h-11 w-full rounded-md border border-muted/60 bg-white px-3"
      />
      {hint && (
        <p id={`${id}-hint`} className="text-sm text-muted">
          {hint}
        </p>
      )}
    </div>
  );
}

export function Select({ label, ...props }: ComponentProps<"select"> & { label: string }) {
  const id = useId();
  return (
    <div className="grid min-w-0 gap-1.5">
      <label htmlFor={id} className="font-semibold">
        {label}
      </label>
      <select
        id={id}
        {...props}
        className="min-h-11 w-full min-w-0 rounded-md border border-muted/60 bg-white px-2"
      />
    </div>
  );
}

export function Problem({ children }: { children?: ReactNode }) {
  // Always present, so screen readers announce a message when it appears.
  return (
    <div role="alert">
      {children && <p className="rounded-md bg-danger/10 px-3 py-2.5 font-medium text-danger">{children}</p>}
    </div>
  );
}

export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="mb-8 max-w-prose">
      <h1 className="text-3xl font-bold tracking-tight text-balance">{title}</h1>
      {children && <p className="mt-2 text-muted">{children}</p>}
    </header>
  );
}

/** Shows loading, then an error with a way forward, then the content. */
export function Loaded<T>({
  request,
  what,
  children,
}: {
  request: { data?: T; error?: ApiError; reload: () => void };
  what: string;
  children: (data: T) => ReactNode;
}) {
  if (request.data !== undefined) return children(request.data);
  if (request.error) {
    return (
      <div className="grid justify-items-start gap-3">
        <Problem>{request.error.message}</Problem>
        <Button look="quiet" onClick={request.reload}>
          Try again
        </Button>
      </div>
    );
  }
  return (
    <p role="status" className="text-muted">
      Loading {what}…
    </p>
  );
}

export function Confirm({
  title,
  action,
  busy,
  error,
  onConfirm,
  onClose,
  children,
}: {
  title: string;
  action: string;
  busy: boolean;
  error?: string;
  onConfirm: () => void;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => ref.current?.showModal(), []);
  return (
    <dialog
      ref={ref}
      onClose={onClose}
      aria-labelledby={id}
      className="m-auto w-[min(28rem,calc(100vw-2rem))] rounded-lg bg-white p-6 text-ink"
    >
      <h2 id={id} className="text-xl font-bold">
        {title}
      </h2>
      <div className="mt-2 mb-5 text-muted">{children}</div>
      <Problem>{error}</Problem>
      <div className="mt-4 flex flex-wrap justify-end gap-3">
        <Button look="quiet" onClick={() => ref.current?.close()}>
          Cancel
        </Button>
        <Button look="danger" busy={busy} onClick={onConfirm}>
          {action}
        </Button>
      </div>
    </dialog>
  );
}
