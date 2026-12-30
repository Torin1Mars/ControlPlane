from rest_framework import serializers

from .models import Company, CompanyMembership


class CompanySerializer(serializers.ModelSerializer):

    def validate_name(self, value):
        request = self.context.get("request")

        if request and request.user.is_authenticated:
            existing_company = Company.objects.filter(
                created_by=request.user,
                name=value,
            ).exists()

            if existing_company:
                raise serializers.ValidationError(
                    "You already have a company with this name."
                )

        return value

    class Meta:
        model = Company
        fields = [
            "id",
            "name",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class CompanyMembershipSerializer(serializers.ModelSerializer):

    user_email = serializers.EmailField(
        source="user.email",
        read_only=True,
    )

    class Meta:
        model = CompanyMembership
        fields = [
            "id",
            "user",
            "user_email",
            "role",
            "joined_at",
        ]
        read_only_fields = ["id", "joined_at"]