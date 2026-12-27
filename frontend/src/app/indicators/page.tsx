import { redirect } from "next/navigation";

export default function IndicatorsRedirect() {
  redirect("/investigate?tab=indicators");
}
