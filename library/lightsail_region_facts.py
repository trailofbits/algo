#!/usr/bin/python
# Copyright: Ansible Project
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)


from ansible_collections.amazon.aws.plugins.module_utils.modules import AnsibleAWSModule

DOCUMENTATION = """
---
module: lightsail_region_facts
short_description: Gather facts about AWS Lightsail regions.
description:
     - Gather facts about AWS Lightsail regions.
version_added: "2.5.3"
author: "Jack Ivanov (@jackivanov)"
requirements:
  - boto3

extends_documentation_fragment:
  - amazon.aws.common.modules
  - amazon.aws.region.modules
  - amazon.aws.boto3
"""


EXAMPLES = """
# Gather facts about all regions
- lightsail_region_facts:
"""

RETURN = """
data:
    returned: success
    description: Response from the Lightsail GetRegions API.
    type: dict
    contains:
        regions:
            description: Available Lightsail regions.
            type: list
            elements: dict
"""


def main():
    """Return the regions offered by Lightsail with the collection's AWS credentials."""
    module = AnsibleAWSModule(argument_spec={}, supports_check_mode=True)
    # The collection reports missing AWS dependencies when it creates the module.
    from botocore.exceptions import BotoCoreError, ClientError

    client = module.client("lightsail")
    try:
        response = client.get_regions(includeAvailabilityZones=False)
    except (BotoCoreError, ClientError) as error:
        module.fail_json_aws(error, msg="Unable to list Lightsail regions.")
    module.exit_json(changed=False, data=response)


if __name__ == "__main__":
    main()
