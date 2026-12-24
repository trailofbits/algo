"""Exercise the menu expressions that feed deployments, without creating cloud resources."""

from pathlib import Path

import pytest
from ansible.errors import AnsibleError
from ansible.parsing.dataloader import DataLoader
from ansible.plugins.loader import filter_loader
from ansible.template import Templar

ROOT = Path(__file__).resolve().parents[1]
REGIONS = [
    ("digitalocean", "do_regions", "slug", "algo_region"),
    ("ec2", "aws_regions", "region_name", "algo_region"),
    ("gce", "gce_regions", "name", "algo_region"),
    ("lightsail", "lightsail_regions", "name", "algo_region"),
    ("linode", "linode_regions", "id", "algo_linode_region"),
    ("scaleway", "scaleway_regions", "alias", "algo_region"),
    ("vultr", "vultr_regions", "id", "algo_region"),
]


def facts_expression(path, fact):
    loader = DataLoader()
    tasks = loader.load_from_file(str(ROOT / path), trusted_as_template=True)

    def descend(items):
        for task in items:
            if fact in task.get("set_fact", {}):
                yield task["set_fact"][fact]
            yield from descend(task.get("block", []))
            yield from descend(task.get("tasks", []))

    return next(descend(tasks))


def render(expression, variables):
    filter_loader.add_directory(str(ROOT / "filter_plugins"))
    return Templar(loader=DataLoader(), variables=variables).template(expression)


@pytest.mark.parametrize(("provider", "regions", "key", "fact"), REGIONS)
def test_region_menu(provider, regions, key, fact):
    expression = facts_expression(f"roles/cloud-{provider}/tasks/prompts.yml", fact)
    menu = "_gce_region" if provider == "gce" else "_algo_region"
    choices = {regions: [{key: "first"}, {key: "second"}], "default_region": 1}
    assert render(expression, {"region": "explicit"}) == "explicit"
    assert render(expression, {**choices, menu: {"user_input": "2"}}) == "second"
    assert render(expression, {**choices, menu: {"user_input": ""}}) == "first"
    for value in ["0", "-1", "1.5", "x", "3"]:
        with pytest.raises(AnsibleError, match="Enter a number from 1 to 2"):
            render(expression, {**choices, menu: {"user_input": value}})
    with pytest.raises(AnsibleError, match="No choices"):
        render(expression, {regions: [], "default_region": 1, menu: {"user_input": ""}})


@pytest.mark.parametrize(
    ("path", "fact", "choices", "prompt", "key"),
    [
        ("users.yml", "algo_server", "server_list", "_server", "server"),
        ("input.yml", "algo_provider", "providers_map", "_algo_provider", "alias"),
        (
            "roles/cloud-ec2/tasks/prompts.yml",
            "existing_eip",
            "available_eip_addresses",
            "_use_existing_eip",
            "allocation_id",
        ),
    ],
)
def test_required_menu(path, fact, choices, prompt, key):
    expression = facts_expression(path, fact)
    variables = {choices: [{key: "first"}, {key: "second"}]}
    assert render(expression, {**variables, prompt: {"user_input": "2"}}) == "second"
    for value in ["", "0", "-1", "abc", "3"]:
        with pytest.raises(AnsibleError, match="Enter a number from 1 to 2"):
            render(expression, {**variables, prompt: {"user_input": value}})
