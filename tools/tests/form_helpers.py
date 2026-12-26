"""Shared XML helpers for inspecting 1C:EDT Form.form files."""

from collections import Counter
import xml.etree.ElementTree as ET


def find_form_element(root: ET.Element, name: str) -> ET.Element | None:
    """Return the first element whose direct <name> child matches `name`."""
    for elem in root.iter():
        child_name = elem.find("name")
        if child_name is not None and child_name.text == name:
            return elem
    return None


def direct_child_items(elem: ET.Element) -> list[ET.Element]:
    """Return direct <items> child elements in document order."""
    return elem.findall("items")


def direct_item_names(elem: ET.Element) -> list[str]:
    """Return names of direct <items> child elements in document order."""
    return [child.findtext("name") or "" for child in direct_child_items(elem)]


def collect_item_ids(root: ET.Element) -> list[int]:
    """Collect all numeric <id> values nested inside top-level <items>."""
    ids: list[int] = []
    for item in root.findall("items"):
        for elem in item.iter("id"):
            if elem.text and elem.text.isdigit():
                ids.append(int(elem.text))
    return ids


def collect_direct_ids(root: ET.Element, section: str) -> list[int]:
    """Collect direct child numeric <id> values for a top-level section tag."""
    ids: list[int] = []
    for child in root.findall(section):
        text = child.findtext("id")
        if text and text.isdigit():
            ids.append(int(text))
    return ids


def find_duplicate_ids(ids: list[int]) -> dict[int, int]:
    """Return {id: count} for IDs appearing more than once."""
    return {item_id: count for item_id, count in Counter(ids).items() if count > 1}
