"""Which function may invoke which, as template.yaml declares it.

Read as text: CloudFormation's tags need a YAML loader the project doesn't have.
"""
import re
from pathlib import Path

import lambda_handlers

TEMPLATE = (Path(__file__).resolve().parents[2] / "template.yaml").read_text(encoding="utf-8")


def resources():
    """{logical id: its block of the Resources section}."""
    section = TEMPLATE.split("\nResources:\n", 1)[1].split("\nOutputs:\n", 1)[0]
    parts = re.split(r"^  (\w+):\n", section, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))


def test_each_function_names_a_real_handler():
    for name in ("WebFunction", "ApiFunction", "AdminFunction"):
        handler = re.search(r"Handler: lambda_handlers\.(\w+)", resources()[name]).group(1)
        assert callable(getattr(lambda_handlers, handler))


def test_only_the_admin_function_runs_commands():
    found = resources()
    assert "lambda_handlers.admin_handler" in found["AdminFunction"]
    assert "lambda_handlers.api_handler" in found["ApiFunction"]
    assert [name for name, block in found.items() if "DB_MASTER_USER:" in block] == ["AdminFunction"]


def test_the_admin_function_can_reach_the_database():
    # Otherwise only a deployed "migrate" would show it.
    admin, api = resources()["AdminFunction"], resources()["ApiFunction"]

    def setting(block, name):
        return re.search(rf"^ +{name}: (.+?)(?: +#.*)?$", block, flags=re.M).group(1)

    for name in ("DATABASE_URL", "DB_IAM_AUTH", "AUTO_CREATE_TABLES", "SecurityGroupIds", "SubnetIds"):
        assert setting(admin, name) == setting(api, name), name
    assert "Action: rds-db:connect" in admin
    assert "/scheduler_app\"" in admin


def test_nothing_in_the_stack_may_invoke_the_admin_function():
    for name, block in resources().items():
        if name != "AdminFunction":
            assert not re.search(r"(!Ref |!GetAtt |\$\{)AdminFunction\b", block), name
    assert "Events:" not in resources()["AdminFunction"]


def test_the_web_function_may_invoke_exactly_the_api_function():
    web = resources()["WebFunction"]
    assert web.count("Action: lambda:InvokeFunction") == 1
    assert "Resource: !GetAtt ApiFunction.Arn" in web
    assert "LambdaInvokePolicy:" not in TEMPLATE  # it grants a name prefix
