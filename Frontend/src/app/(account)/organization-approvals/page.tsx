import { Container, Stack, Typography, Button } from "@mui/material";
import Link from "next/link";
import { CustomerOffboardingApprovals } from "@/components/admin/platform-organization-lifecycle";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ organization?: string }>;
}) {
  const organization = (await searchParams).organization || "";
  const destination = `/organization-approvals?organization=${encodeURIComponent(organization)}`;
  return (
    <Container maxWidth="md" sx={{ py: 8 }}>
      <Stack spacing={3}>
        <Typography variant="h4">Customer organization approvals</Typography>
        <Typography>
          Review offboarding with your customer owner account. This page remains
          accessible after workspace archival. It does not grant access to
          business records or authorize data deletion.
        </Typography>
        <Button
          component={Link}
          href={`/login?next=${encodeURIComponent(destination)}`}
        >
          Sign in with the customer owner account
        </Button>
        {organization ? (
          <CustomerOffboardingApprovals
            organization={organization}
            standalone
          />
        ) : (
          <Typography>
            Open the organization-specific approval link provided by your
            platform operator.
          </Typography>
        )}
      </Stack>
    </Container>
  );
}
