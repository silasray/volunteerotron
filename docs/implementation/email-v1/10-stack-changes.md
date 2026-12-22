# 10. Stack changes and mailer trigger

[Plan](README.md) · Design: [AWS resources](../../planning.md#aws-resources), [Permissions](../../planning.md#permissions), [Settings](../../planning.md#settings)

**Goal:** the template describes the deployed mail path, and the web function starts the mailer.

## Changes

- [template.yaml](../../../template.yaml): `MailQueueFunction`, `MailerFunction` with its schedule, `LinkSecretKeySecret` (retained), permissions, settings and the `SiteUrl` parameter, as the design's tables give them.
- Parameters for a test stack: the allowed recipients, which also add the `ses:Recipients` condition. Production leaves them empty.
- The web app invokes the mailer asynchronously after a signup or link request, when `MAILER_FUNCTION_NAME` is set. A failure is logged and doesn't fail the request.
- Nothing new in the private network.

## Tests

- Extend [test_template.py](../../../tests/unit/test_template.py): who may invoke what, nothing may invoke the admin function, the mailer is outside the VPC, only it has `ses:SendEmail`, and only it sets `MAIL_TRANSPORT`.
- `web/`: the trigger with a fake Lambda client, and a failed trigger.

## Done when

`sam validate --lint` passes. Real IAM and networking are checked in [12](12-test-stack-and-release.md).
