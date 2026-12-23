def delete_stored_file(project_file):
    """Delete the file's stored object without changing the database record."""
    project_file.file.storage.delete(project_file.file.name)


def bulk_move_project_files(project, file_ids, folder_id):
    """Move project files by changing only their database folder reference."""
    from rest_framework.exceptions import ValidationError
    from ..models import ProjectFile, ProjectFolder

    files = ProjectFile.objects.filter(project=project, id__in=file_ids)
    if files.count() != len(file_ids):
        raise ValidationError({"file_ids": "One or more files do not exist in this project."})

    destination_folder = None
    if folder_id is not None:
        destination_folder = ProjectFolder.objects.filter(
            project=project, id=folder_id
        ).first()
        if destination_folder is None:
            raise ValidationError({"folder": "Destination folder does not exist in this project."})

    if destination_folder is None:
        files_to_move = files.exclude(folder__isnull=True)
    else:
        files_to_move = files.exclude(folder_id=destination_folder.id)

    moved_file_ids = list(files_to_move.values_list("id", flat=True))
    moved_count = files_to_move.update(folder=destination_folder)
    return {
        "moved_count": moved_count,
        "file_ids": moved_file_ids,
        "destination_folder": destination_folder,
    }


def bulk_delete_project_files(project, file_ids):
    """Delete storage objects first, then delete their database records."""
    from rest_framework.exceptions import ValidationError
    from ..models import ProjectFile

    files = list(ProjectFile.objects.filter(project=project, id__in=file_ids))
    if len(files) != len(file_ids):
        raise ValidationError({"file_ids": "One or more files do not exist in this project."})

    deleted_file_ids = [str(file_record.id) for file_record in files]
    for file_record in files:
        delete_stored_file(file_record)

    ProjectFile.objects.filter(project=project, id__in=file_ids).delete()
    return {"deleted_count": len(files), "file_ids": deleted_file_ids}


def update_file_metadata(project_file, old_name):
    """Update filename-derived metadata when a file is renamed."""
    import os

    new_name = project_file.original_name
    if old_name == new_name:
        return False
    project_file.file_type = os.path.splitext(new_name)[1].lower().lstrip(".")
    project_file.save(update_fields=["file_type"])
    return True

