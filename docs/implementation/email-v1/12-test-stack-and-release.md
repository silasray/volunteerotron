# 12. Test stack and release

[Plan](README.md) · Design: [Deployed test stack](../../planning.md#deployed-test-stack), [Deployment checklist](../../planning.md#deployment-checklist)

**Goal:** check what mocks can't, then ship.

## Changes

- README: the setup steps, new settings, costs, the new functions and how local mail works.
- Deploy a second stack with restricted recipients and no production data, and run the design's checks on it. Delete it afterward.
- Run the rest of the [deployment checklist](../../planning.md#deployment-checklist): snapshot, deploy, migrate, the checks after deploying, and telling volunteers.

## Watch for

Signups fail between the deploy and `migrate`, so pick a quiet time.

## Done when

The checklist is complete. Then archive it in [planning.md](../../planning.md), and mark the design and this plan implemented and deployed.
