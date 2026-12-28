from rest_framework.permissions import BasePermission

from ..companies.models import CompanyMembership


class CanManageCompanyMetadataTemplates(BasePermission):
    """
    Only company Owners and Administrators can manage
    company-owned metadata templates.

    System templates cannot be managed through company APIs.
    """

    message = (
        "You do not have permission to manage metadata templates "
        "for this company."
    )

    allowed_roles = {
        CompanyMembership.Role.OWNER,
        CompanyMembership.Role.ADMIN,
    }

    def has_permission(self, request, view):
        company_id = (
                view.kwargs.get("company_id")
                or request.data.get("company_id")
        )

        if not company_id:
            return False

        return CompanyMembership.objects.filter(
            company_id=company_id,
            user=request.user,
            role__in=self.allowed_roles,
        ).exists()

    def has_object_permission(self, request, view, obj):
        # System templates are never editable through this permission.
        if obj.company_id is None:
            return False

        return CompanyMembership.objects.filter(
            company_id=obj.company_id,
            user=request.user,
            role__in=self.allowed_roles,
        ).exists()
