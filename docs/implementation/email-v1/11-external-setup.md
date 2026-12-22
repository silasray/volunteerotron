# 11. Google, DNS and SES setup

[Plan](README.md) · Design: [Setup](../../planning.md#setup)

**Goal:** `volunteers@silas.nyc` receives mail, and SES may send as it. By hand, no code. Start early.

Follow [Before deploying](../../planning.md#before-deploying) in the deployment checklist, and tick the boxes there:

1. Google Workspace: the group or alias, DKIM, SPF and DMARC.
2. SES in `us-east-1`: identity, DKIM, MAIL FROM, suppression list.
3. Request production access.
4. Send the two test messages.

## Done when

Every box in the Google and SES groups is ticked, with its **Verify** step passed.
