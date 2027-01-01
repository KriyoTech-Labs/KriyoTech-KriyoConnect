import { PlatformTickets } from "@/components/admin/platform-tickets";
import { PlatformKnowledge } from "@/components/admin/platform-knowledge";
import { Stack } from "@mui/material";
import { CustomerOffboardingApprovals } from "@/components/admin/platform-organization-lifecycle";
export default function Page() {
  return (
    <Stack spacing={5}>
      <CustomerOffboardingApprovals />
      <PlatformTickets customer />
      <PlatformKnowledge customer />
    </Stack>
  );
}
