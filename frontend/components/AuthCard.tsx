import Link from "next/link";
import type { ReactNode } from "react";

export function Logo() {
  return (
    <Link href="/" className="flex items-center gap-2 font-semibold text-zinc-900 dark:text-zinc-100">
      <span
        aria-hidden="true"
        className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-sm text-white"
      >
        AC
      </span>
      Acme Cloud
    </Link>
  );
}

export function AuthCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-6 px-4 py-12">
      <Logo />
      <div className="w-full max-w-sm rounded-2xl border border-zinc-200 p-6 shadow-sm dark:border-zinc-800">
        <h1 className="mb-4 text-xl font-semibold text-zinc-900 dark:text-zinc-100">{title}</h1>
        {children}
      </div>
    </main>
  );
}
