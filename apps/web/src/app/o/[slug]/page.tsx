import { redirect } from "next/navigation";

export default async function OrgRoot({ params }: PageProps<"/o/[slug]">) {
  const { slug } = await params;
  redirect(`/o/${slug}/overview`);
}
