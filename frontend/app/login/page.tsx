"use client";

import { useRouter } from "next/navigation";

import { AuthCard } from "@/components/AuthCard";
import { LoginForm } from "@/components/LoginForm";

export default function CustomerLogin() {
  const router = useRouter();
  return (
    <AuthCard title="Sign in to Acme Cloud">
      <LoginForm onSuccess={() => router.push("/dashboard")} />
    </AuthCard>
  );
}
