from django.core.management.base import BaseCommand
from django.db import transaction

from ....metadata.models import MetadataTemplate, MetadataField


TEMPLATES = [
    {
        "name": "CAD / STEP",
        "description": (
            "Engineering metadata for CAD models and STEP files."
        ),
        "file_extensions": ["step", "stp"],
        "fields": [
            {
                "key": "part_number",
                "label": "Part Number",
                "field_type": MetadataField.FieldType.TEXT,
                "is_required": True,
                "position": 10,
                "help_text": "Unique engineering identification number.",
            },
            {
                "key": "name",
                "label": "Part Name",
                "field_type": MetadataField.FieldType.TEXT,
                "is_required": True,
                "position": 20,
            },
            {
                "key": "description",
                "label": "Description",
                "field_type": MetadataField.FieldType.LONG_TEXT,
                "position": 30,
            },
            {
                "key": "material",
                "label": "Material",
                "field_type": MetadataField.FieldType.TEXT,
                "position": 40,
            },
            {
                "key": "standard",
                "label": "Standard / Norm",
                "field_type": MetadataField.FieldType.TEXT,
                "position": 50,
            },
            {
                "key": "surface_finish",
                "label": "Surface Finish",
                "field_type": MetadataField.FieldType.TEXT,
                "position": 60,
            },
            {
                "key": "revision",
                "label": "Revision",
                "field_type": MetadataField.FieldType.TEXT,
                "position": 70,
            },
        ],
    },
    {
        "name": "PDF / Technical Drawing",
        "description": (
            "Metadata for technical drawings and PDF engineering documents."
        ),
        "file_extensions": ["pdf"],
        "fields": [
            {
                "key": "document_number",
                "label": "Document Number",
                "field_type": MetadataField.FieldType.TEXT,
                "is_required": True,
                "position": 10,
            },
            {
                "key": "title",
                "label": "Document Title",
                "field_type": MetadataField.FieldType.TEXT,
                "is_required": True,
                "position": 20,
            },
            {
                "key": "description",
                "label": "Description",
                "field_type": MetadataField.FieldType.LONG_TEXT,
                "position": 30,
            },
            {
                "key": "document_type",
                "label": "Document Type",
                "field_type": MetadataField.FieldType.CHOICE,
                "position": 40,
                "options": [
                    "Technical Drawing",
                    "Specification",
                    "Manual",
                    "Report",
                    "Other",
                ],
            },
            {
                "key": "revision",
                "label": "Revision",
                "field_type": MetadataField.FieldType.TEXT,
                "position": 50,
            },
            {
                "key": "standard",
                "label": "Standard / Norm",
                "field_type": MetadataField.FieldType.TEXT,
                "position": 60,
            },
            {
                "key": "issue_date",
                "label": "Issue Date",
                "field_type": MetadataField.FieldType.DATE,
                "position": 70,
            },
        ],
    },
    {
        "name": "Office Documents",
        "description": (
            "Metadata for office documents, spreadsheets and presentations."
        ),
        "file_extensions": [
            "doc",
            "docx",
            "xls",
            "xlsx",
            "ppt",
            "pptx",
            "odt",
            "ods",
            "odp",
        ],
        "fields": [
            {
                "key": "title",
                "label": "Document Title",
                "field_type": MetadataField.FieldType.TEXT,
                "is_required": True,
                "position": 10,
            },
            {
                "key": "description",
                "label": "Description",
                "field_type": MetadataField.FieldType.LONG_TEXT,
                "position": 20,
            },
            {
                "key": "document_type",
                "label": "Document Type",
                "field_type": MetadataField.FieldType.CHOICE,
                "position": 30,
                "options": [
                    "Specification",
                    "Procedure",
                    "Report",
                    "Calculation",
                    "Presentation",
                    "Other",
                ],
            },
            {
                "key": "document_number",
                "label": "Document Number",
                "field_type": MetadataField.FieldType.TEXT,
                "position": 40,
            },
            {
                "key": "revision",
                "label": "Revision",
                "field_type": MetadataField.FieldType.TEXT,
                "position": 50,
            },
            {
                "key": "author",
                "label": "Author",
                "field_type": MetadataField.FieldType.TEXT,
                "position": 60,
            },
        ],
    },
    {
        "name": "General Files",
        "description": (
            "Basic metadata for files without a specialized template."
        ),
        "file_extensions": [],
        "fields": [
            {
                "key": "name",
                "label": "Name",
                "field_type": MetadataField.FieldType.TEXT,
                "is_required": True,
                "position": 10,
            },
            {
                "key": "description",
                "label": "Description",
                "field_type": MetadataField.FieldType.LONG_TEXT,
                "position": 20,
            },
            {
                "key": "category",
                "label": "Category",
                "field_type": MetadataField.FieldType.CHOICE,
                "position": 30,
                "options": [
                    "Engineering",
                    "Administrative",
                    "Reference",
                    "Other",
                ],
            },
        ],
    },
]


class Command(BaseCommand):
    help = "Create or update the default OpenPLM system metadata templates."

    @transaction.atomic
    def handle(self, *args, **options):
        verbosity = options.get("verbosity", 1)

        templates_created = 0
        templates_updated = 0
        fields_created = 0
        fields_updated = 0

        for template_data in TEMPLATES:
            fields_data = template_data["fields"]

            template, created = MetadataTemplate.objects.update_or_create(
                company=None,
                name=template_data["name"],
                defaults={
                    "description": template_data["description"],
                    "target_type": MetadataTemplate.TargetType.FILE,
                    "file_extensions": template_data["file_extensions"],
                    "is_active": True,
                },
            )

            if created:
                templates_created += 1
            else:
                templates_updated += 1

            for field_data in fields_data:
                field, field_created = MetadataField.objects.update_or_create(
                    template=template,
                    key=field_data["key"],
                    defaults={
                        "label": field_data["label"],
                        "field_type": field_data["field_type"],
                        "is_required": field_data.get("is_required", False),
                        "is_active": True,
                        "position": field_data["position"],
                        "help_text": field_data.get("help_text", ""),
                        "options": field_data.get("options", []),
                        "unit": field_data.get("unit", ""),
                    },
                )

                if field_created:
                    fields_created += 1
                else:
                    fields_updated += 1

            if verbosity >= 1:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Processed template: {template.name}"
                    )
                )

        if verbosity >= 1:
            self.stdout.write("")
            self.stdout.write(
                self.style.SUCCESS(
                    "Metadata templates initialization completed."
                )
            )
            self.stdout.write(f"Templates created: {templates_created}")
            self.stdout.write(f"Templates updated: {templates_updated}")
            self.stdout.write(f"Fields created: {fields_created}")
            self.stdout.write(f"Fields updated: {fields_updated}")
