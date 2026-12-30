from django.db.models import Q

from ..models import ProjectFolderTemplate
from ...companies.models import CompanyMembership


def can_manage_company_templates(user, company_id):
    return CompanyMembership.objects.filter(
        company_id=company_id,
        company__is_archived=False,
        user=user,
        role__in=["owner", "admin"],
    ).exists()


def get_accessible_templates(user):
    return ProjectFolderTemplate.objects.filter(
        Q(company__isnull=True)
        | Q(
            company__is_archived=False,
            company__memberships__user=user,
        )
    ).distinct()

def require_template_management_permission(user, company_id, message):
    """Raise PermissionDenied unless the user can manage company templates."""
    from rest_framework.exceptions import PermissionDenied

    if not can_manage_company_templates(user, company_id):
        raise PermissionDenied(message)

