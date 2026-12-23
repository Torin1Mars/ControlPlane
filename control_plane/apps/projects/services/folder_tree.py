import uuid

from django.db.models import Q
from rest_framework.exceptions import ValidationError

from ..models import ProjectFolder


def get_folder_scope(project, folder_id):
    """Return the selected folder and all descendants; None means whole project."""
    if folder_id is None or folder_id == "root":
        return None
    try:
        folder_id = uuid.UUID(folder_id)
    except (ValueError, TypeError, AttributeError):
        raise ValidationError({"folder": "Invalid folder ID."})

    folders = list(ProjectFolder.objects.filter(project=project).values("id", "parent_id"))
    folder_map = {folder["id"]: folder["parent_id"] for folder in folders}
    if folder_id not in folder_map:
        raise ValidationError({"folder": "Folder does not exist in this project."})

    children_by_parent = {}
    for folder in folders:
        children_by_parent.setdefault(folder["parent_id"], []).append(folder["id"])

    folder_ids = {folder_id}
    pending = [folder_id]
    while pending:
        current_id = pending.pop()
        for child_id in children_by_parent.get(current_id, []):
            if child_id not in folder_ids:
                folder_ids.add(child_id)
                pending.append(child_id)
    return folder_ids


def build_folder_search_query(search):
    """Build case-insensitive folder search with the existing y/ies variants."""
    search_terms = [search]
    if search.lower().endswith("y") and len(search) > 1:
        search_terms.append(search[:-1] + "ies")
    elif search.lower().endswith("ies") and len(search) > 3:
        search_terms.append(search[:-3] + "y")
    query = Q()
    for term in search_terms:
        query |= Q(name__icontains=term)
    return query
