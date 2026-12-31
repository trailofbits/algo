"""Check the arguments passed to the EC2 image lookup."""

from pathlib import Path

import pytest
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar


@pytest.mark.parametrize("token", ["example-session", ""])
def test_image_lookup_credentials(token):
    loader = DataLoader()
    path = Path(__file__).resolve().parents[1] / "roles/cloud-ec2/tasks/main.yml"
    tasks = loader.load_from_file(str(path), trusted_as_template=True)
    module = "amazon.aws.ec2_ami_info"
    lookup = next(task[module] for task in tasks if module in task)
    templar = Templar(loader=loader, variables={"session_token": token})
    args = templar.template({"aws_session_token": lookup["aws_session_token"]})
    assert args == ({"aws_session_token": token} if token else {})
