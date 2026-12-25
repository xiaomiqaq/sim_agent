"""Immutable element records for the workbench. A scene view is a disposable copy."""

from copy import deepcopy


def capture(thread, revision, scene):
    fields = deepcopy(scene)
    elements = []
    for group in ("platforms", "areas"):
        items = fields.pop(group, [])
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise ValueError("场景元素格式错误")
        for index, attributes in enumerate(items):
            elements.append(
                {
                    "id": f"{revision}/{group}/{index}",
                    "group": group,
                    "attributes": attributes,
                }
            )
    return dict(schemaVersion=1, projectId=thread, revision=revision, fields=fields, elements=elements)


def project_scene(document, thread, revision):
    if (
        not isinstance(document, dict)
        or document.get("schemaVersion") != 1
        or document.get("projectId") != thread
        or document.get("revision") != revision
        or not isinstance(document.get("fields"), dict)
        or not isinstance(document.get("elements"), list)
    ):
        raise ValueError("场景元数据版本或工程不匹配")
    view = {**deepcopy(document["fields"]), "platforms": [], "areas": []}
    for entry in document["elements"]:
        if not isinstance(entry, dict) or entry.get("group") not in ("platforms", "areas"):
            raise ValueError("场景元素类别无效")
        group = entry["group"]
        if entry.get("id") != f"{revision}/{group}/{len(view[group])}" or not isinstance(
            entry.get("attributes"), dict
        ):
            raise ValueError("场景元素标识或内容无效")
        view[group].append(deepcopy(entry["attributes"]))
    return view
