import Link from "next/link";

import { Logo } from "@/components/AuthCard";

// Plan limits are the ones in the help docs (deskpilot/seed/docs.py, "Plan Overview"), so the page
// and the support agent never disagree.
const PLANS = [
  { name: "Free", seats: "1 seat", calls: "1,000 API calls a month", storage: "1 GB storage" },
  { name: "Starter", seats: "5 seats", calls: "20,000 API calls a month", storage: "10 GB storage" },
  {
    name: "Pro",
    seats: "10 seats",
    calls: "100,000 API calls a month",
    storage: "100 GB storage",
    extra: "SAML SSO",
  },
  {
    name: "Enterprise",
    seats: "100 seats",
    calls: "1,000,000 API calls a month",
    storage: "1 TB storage",
    extra: "SAML SSO and SCIM provisioning",
  },
];

const FEATURES = [
  ["API keys", "Create, rotate and revoke keys, with scopes you control."],
  ["Team access", "Add teammates, and sign in with SAML SSO on Pro and Enterprise."],
  ["Clear billing", "Monthly or annual billing, with two months free when you pay yearly."],
];

export default function Landing() {
  return (
    <div className="flex flex-1 flex-col">
      <header className="flex items-center justify-between px-6 py-4">
        <Logo />
        <nav className="flex items-center gap-4 text-sm">
          <a href="#plans" className="text-zinc-600 hover:text-zinc-900 dark:text-zinc-400">
            Plans
          </a>
          <Link
            href="/login"
            className="rounded-lg bg-indigo-600 px-4 py-2 font-medium text-white hover:bg-indigo-500"
          >
            Log in
          </Link>
        </nav>
      </header>

      <main className="flex-1">
        <section className="mx-auto max-w-3xl px-6 py-20 text-center">
          <h1 className="text-4xl font-semibold tracking-tight text-zinc-900 sm:text-5xl dark:text-zinc-100">
            The cloud platform your team can count on
          </h1>
          <p className="mt-4 text-lg text-zinc-600 dark:text-zinc-400">
            Acme Cloud gives your team an API, storage and single sign-on in one place, with an AI
            assistant ready to help when you get stuck.
          </p>
          <Link
            href="/login"
            className="mt-8 inline-block rounded-lg bg-indigo-600 px-6 py-3 font-medium text-white hover:bg-indigo-500"
          >
            Log in to your account
          </Link>
        </section>

        <section className="mx-auto grid max-w-5xl gap-6 px-6 pb-16 sm:grid-cols-3">
          {FEATURES.map(([title, text]) => (
            <div key={title} className="rounded-xl border border-zinc-200 p-5 dark:border-zinc-800">
              <h2 className="font-semibold text-zinc-900 dark:text-zinc-100">{title}</h2>
              <p className="mt-2 text-sm text-zinc-600 dark:text-zinc-400">{text}</p>
            </div>
          ))}
        </section>

        <section id="plans" className="mx-auto max-w-5xl px-6 pb-20">
          <h2 className="mb-6 text-center text-2xl font-semibold text-zinc-900 dark:text-zinc-100">
            Plans
          </h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {PLANS.map((plan) => (
              <div key={plan.name} className="rounded-xl border border-zinc-200 p-5 dark:border-zinc-800">
                <h3 className="text-lg font-semibold text-zinc-900 dark:text-zinc-100">{plan.name}</h3>
                <ul className="mt-3 space-y-1 text-sm text-zinc-600 dark:text-zinc-400">
                  <li>{plan.seats}</li>
                  <li>{plan.calls}</li>
                  <li>{plan.storage}</li>
                  {plan.extra && <li>{plan.extra}</li>}
                </ul>
              </div>
            ))}
          </div>
        </section>
      </main>

      <footer className="border-t border-zinc-200 px-6 py-4 text-center text-xs text-zinc-500 dark:border-zinc-800">
        Acme Cloud
      </footer>
    </div>
  );
}
