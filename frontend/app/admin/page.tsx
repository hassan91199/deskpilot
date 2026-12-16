"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { AdminConsole } from "@/components/AdminConsole";
import { Logo } from "@/components/AuthCard";
import { type AdminMe, ApiError, getAdminMe, logout } from "@/lib/api";

export default function Admin() {
  const router = useRouter();
  const [me, setMe] = useState<AdminMe | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    getAdminMe()
      .then(setMe)
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) router.replace("/admin/login");
        else setFailed(true);
      });
  }, [router]);

  async function signOut() {
    try {
      await logout(true);
    } catch {
      // If the request failed the server session simply expires on its own; leave either way.
    } finally {
      router.replace("/admin/login");
    }
  }

  if (failed) {
    return <main className="p-8 text-sm text-red-700 dark:text-red-300">Couldn&apos;t load the admin panel.</main>;
  }
  if (!me) return <main className="p-8 text-sm text-zinc-500">Loading…</main>;

  return (
    <div className="flex flex-1 flex-col">
      <header className="flex items-center justify-between border-b border-zinc-200 px-6 py-3 dark:border-zinc-800">
        <div className="flex items-center gap-3">
          <Logo />
          <span className="rounded-full bg-zinc-100 px-2 py-0.5 text-xs font-medium text-zinc-600 dark:bg-zinc-800 dark:text-zinc-300">
            Admin
          </span>
        </div>
        <div className="flex items-center gap-4 text-sm text-zinc-600 dark:text-zinc-400">
          <span>{me.email}</span>
          <button type="button" onClick={signOut} className="font-medium text-indigo-600 hover:underline">
            Sign out
          </button>
        </div>
      </header>
      <main className="mx-auto w-full max-w-5xl flex-1 px-6 py-8">
        <h1 className="mb-6 text-2xl font-semibold text-zinc-900 dark:text-zinc-100">
          Support activity
        </h1>
        <AdminConsole />
      </main>
    </div>
  );
}
