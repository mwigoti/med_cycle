from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import FacilityAssignment, Membership, Organization, RoleGrant, User

admin.site.register(User, UserAdmin)
admin.site.register((Organization, Membership, RoleGrant, FacilityAssignment))
