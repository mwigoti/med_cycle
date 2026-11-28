from rest_framework import serializers


class ApiRootSerializer(serializers.Serializer):
    service = serializers.CharField()
    version = serializers.CharField()


class CurrentUserSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    username = serializers.CharField()
    email = serializers.EmailField(allow_blank=True)
    isStaff = serializers.BooleanField()
