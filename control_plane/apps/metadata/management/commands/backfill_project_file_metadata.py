
from django.core.management.base import BaseCommand
from django.db import transaction

from ....projects.models import ProjectFile
from ....metadata.models import MetadataRecord
from ....metadata.services import select_metadata_template


class Command(BaseCommand):
    help = "Create and link metadata records for existing project files."

    @transaction.atomic
    def handle(self, *args, **options):
        files = (
            ProjectFile.objects
            .filter(metadata_record__isnull=True)
            .select_related(
                "project__workspace__company",
                "uploaded_by",
            )
            .order_by("created_at")
        )

        created_count = 0

        for project_file in files:
            company = project_file.project.workspace.company

            template = select_metadata_template(
                company=company,
                filename=project_file.original_name,
            )

            metadata_record = MetadataRecord.objects.create(
                template=template,
                values={},
                created_by=project_file.uploaded_by,
                updated_by=project_file.uploaded_by,
            )

            project_file.metadata_record = metadata_record
            project_file.save(update_fields=["metadata_record"])

            created_count += 1

            self.stdout.write(
                f"Linked metadata: {project_file.original_name} "
                f"-> {template.name}"
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Backfill completed. Records created: {created_count}"
            )
        )
