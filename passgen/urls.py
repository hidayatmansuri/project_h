from django.urls import path
from .views import passgen, passgen_api_generate, passgen_api_qr

urlpatterns = [
    path('passgen/', passgen, name='passgen'),
    path('passgen/api/generate/', passgen_api_generate, name='passgen_api_generate'),
    path('passgen/api/qr/', passgen_api_qr, name='passgen_api_qr'),
]
