"use client";

import { useRouter } from "next/navigation";

import { AuthCard } from "@/components/AuthCard";
import { LoginForm } from "@/components/LoginForm";

export default function AdminLogin() {
  const router = useRouter();
  return (
    <AuthCard title="Acme Cloud admin">
      <LoginForm admin onSuccess={() => router.push("/admin")} />
    </AuthCard>
  );
}
