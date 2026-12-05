"""Private SVG attributes shared by the tracer and the PowerPoint exporter."""
import re


EDIT_FACE_COUNT = "data-free-svg-faces"


def is_edit_group(element):
    """Recognize a generated group, including groups from previously saved SVGs."""
    if element.tag.rsplit("}", 1)[-1] != "g":
        return False
    count = element.get(EDIT_FACE_COUNT)
    if count is not None:
        return count.isdigit()
    return any(re.fullmatch(r"data-v[0-9]+-faces", key) and value.isdigit()
               for key, value in element.attrib.items())
