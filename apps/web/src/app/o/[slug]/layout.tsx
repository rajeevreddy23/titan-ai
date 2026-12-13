import { AppShell } from "@/components/shell/app-shell";
import { getMyOrgs, getOrg, getProfile } from "@/lib/org";

export default async function OrgLayout({ children, params }: LayoutProps<"/o/[slug]">) {
  const { slug } = await params;
  const [profile, orgs, org] = await Promise.all([getProfile(), getMyOrgs(), getOrg(slug)]);
  return (
    <AppShell profile={profile} orgs={orgs} current={org.organization}>
      {children}
    </AppShell>
  );
}
