"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Logo } from "@/components/AuthCard";
import { ChatWidget } from "@/components/ChatWidget";
import { ApiError, type Me, getMe, logout } from "@/lib/api";

function capitalise(word: string) {
  return word.charAt(0).toUpperCase() + word.slice(1);
}

export default function Dashboard() {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    getMe()
      .then(setMe)
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) router.replace("/login");
        else setFailed(true);
      });
  }, [router]);

  async function signOut() {
    try {
      await logout();
    } catch {
      // If the request failed the server session simply expires on its own; leave either way.
    } finally {
      router.replace("/");
    }
  }

  if (failed) {
    return (
      <main className="p-8 text-sm text-red-700 dark:text-red-300">
        We couldn&apos;t load your account. Please refresh the page.
      </main>
    );
  }
  if (!me) return <main className="p-8 text-sm text-zinc-500">Loading…</main>;

  const account = me.account;
  return (
    <div className="flex flex-1 flex-col">
      <header className="flex items-center justify-between border-b border-zinc-200 px-6 py-3 dark:border-zinc-800">
        <Logo />
        <div className="flex items-center gap-4 text-sm text-zinc-600 dark:text-zinc-400">
          <span>{me.email}</span>
          <button type="button" onClick={signOut} className="font-medium text-indigo-600 hover:underline">
            Sign out
          </button>
        </div>
      </header>
      <main className="mx-auto w-full max-w-3xl flex-1 space-y-6 px-6 py-8">
        <h1 className="text-2xl font-semibold text-zinc-900 dark:text-zinc-100">
          {account ? account.name : "Your account"}
        </h1>
        {account && (
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            {[
              ["Plan", capitalise(account.plan)],
              ["Seats", `${account.seats_used} of ${account.seat_limit}`],
              ["Renews", account.renewal_date],
              ["Status", capitalise(account.status)],
            ].map(([label, value]) => (
              <div key={label} className="rounded-xl border border-zinc-200 p-4 dark:border-zinc-800">
                <dt className="text-xs tracking-wide text-zinc-500 uppercase">{label}</dt>
                <dd className="mt-1 text-lg font-medium text-zinc-900 dark:text-zinc-100">{value}</dd>
              </div>
            ))}
          </dl>
        )}
        <p className="text-sm text-zinc-600 dark:text-zinc-400">
          Questions about billing, API keys or SSO? Use the chat in the bottom-right corner and we&apos;ll
          help right away.
        </p>
      </main>
      <ChatWidget />
    </div>
  );
}
