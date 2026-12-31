"""Render the actual cron schedule with Ansible on repeated deployments."""

from pathlib import Path

from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar


def test_adblock_schedule_is_stable_per_host():
    loader = DataLoader()
    path = Path(__file__).resolve().parents[1] / "roles/dns/tasks/dns_adblocking.yml"
    tasks = loader.load_from_file(str(path), trusted_as_template=True)
    cron = next(task["cron"] for task in tasks if "cron" in task)

    def schedule(host):
        templar = Templar(loader=loader, variables={"inventory_hostname": host})
        return int(templar.template(cron["hour"])), int(templar.template(cron["minute"]))

    hosts = [f"vpn-{i}" for i in range(8)]
    times = [schedule(host) for host in hosts]
    assert [schedule(host) for host in hosts] == times
    assert len(set(times)) > 1
    assert all(0 <= hour < 24 and 0 <= minute < 60 for hour, minute in times)
