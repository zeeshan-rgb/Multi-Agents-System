import type { ReactNode } from "react";

export default function AccountLayout({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[minmax(22rem,2fr)_3fr]">
      <aside className="flex flex-col justify-between gap-10 bg-petrol px-6 py-8 text-white lg:p-12">
        <p className="font-bold">AI Workforce</p>
        <p className="hidden max-w-[14ch] text-5xl leading-[1.05] font-bold tracking-tight lg:block">
          Agents do the work. You make the calls.
        </p>
        <p className="hidden max-w-[36ch] text-white/75 lg:block">
          Anything risky waits for a person. You will always see what is being asked, and why.
        </p>
      </aside>
      <main className="flex items-start justify-center px-6 py-12 lg:items-center">
        <div className="w-full max-w-sm">{children}</div>
      </main>
    </div>
  );
}
