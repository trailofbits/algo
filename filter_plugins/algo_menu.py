"""Select an item from one of Algo's numbered deployment menus."""

from collections.abc import Sequence

from ansible.errors import AnsibleFilterError


def menu_choice[T](items: Sequence[T], reply: str, default: int | str = "") -> T:
    """Return the menu item at the one-based reply or the displayed default."""
    if not items:
        raise AnsibleFilterError("No choices are available. Check the provider configuration and try again.")
    number = reply.strip() or str(default).strip()
    digits = number.lstrip("0")
    if digits.isascii() and digits.isdecimal() and len(digits) <= len(str(len(items))):
        index = int(digits)
        if 1 <= index <= len(items):
            return items[index - 1]
    raise AnsibleFilterError(f"Enter a number from 1 to {len(items)}.")


class FilterModule:
    """Expose the menu selection filter to playbooks."""

    def filters(self):
        return {"algo_menu_choice": menu_choice}
