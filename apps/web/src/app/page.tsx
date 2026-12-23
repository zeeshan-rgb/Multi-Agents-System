"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Loaded } from "@/components/ui";
import { type Organization, useApi } from "@/lib/api";
import { pendingInvitation } from "@/lib/invitation";

/** Sends a signed-in person to the right place. */
export default function Home() {
  const router = useRouter();
  const organizations = useApi<Organization[]>("/organizations");
  const { data } = organizations;

  useEffect(() => {
    if (!data) return;
    const last = window.localStorage.getItem("last-organization");
    const target = data.find((o) => o.id === last) ?? data[0];
    if (pendingInvitation.get()) router.replace("/accept-invitation");
    else router.replace(target ? `/o/${target.id}` : "/new-organization");
  }, [data, router]);

  return (
    <main className="p-8">
      <Loaded request={organizations} what="your organizations">
        {() => <p role="status">Opening your organization…</p>}
      </Loaded>
    </main>
  );
}
