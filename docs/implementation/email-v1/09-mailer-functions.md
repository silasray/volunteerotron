# 09. Mail queue and mailer functions

[Plan](README.md) · Design: [Sending](../../planning.md#sending), [Automated tests](../../planning.md#automated-tests)

**Goal:** the two Lambda handlers and SES delivery, tested without AWS. The stack doesn't use them until [10](10-stack-changes.md).

## Changes

- [lambda_handlers.py](../../../lambda_handlers.py):
  - a mail queue handler that accepts only claim and report;
  - a mailer handler that builds no Flask app, claims and reports by invoking the mail queue, and sends.
- `ses` transport. A mailer without it fails **before claiming**.
- `MAIL_ALLOWED_RECIPIENTS`: refuse others and record why.
- Settings: `MAIL_QUEUE_FUNCTION_NAME`, `MAIL_ALLOWED_RECIPIENTS`. Add them to `_APP_ENV`.
- Add `boto3` to `requirements-dev.txt`. Lambda provides it when deployed.

## Tests

- A botocore `Stubber` for SES: the exact request, errors, throttling, retries.
- `integration/`: signup, claim, send, report, with a fake Lambda client, as in [test_lambda_transport.py](../../../tests/integration/test_lambda_transport.py).
- The mail queue refuses API requests and admin commands, and the other handlers refuse claim and report.
