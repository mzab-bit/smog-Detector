"""URL configuration for the Smog Detector project."""
from django.contrib import admin
from django.urls import path

from myapp import views

admin.site.site_header = "Smog Detector — Admin Panel"
admin.site.site_title = "Smog Detector Admin"
admin.site.index_title = "Manage cities, readings, users and alerts"

urlpatterns = [
    # Website pages
    path('', views.home, name='home'),
    path('history/', views.history_page, name='history'),
    path('compare/', views.compare_page, name='compare'),
    path('map/', views.map_page, name='map'),
    path('predict/', views.predict_page, name='predict'),
    path('health/', views.health_page, name='health'),
    path('service/', views.service_page, name='service'),
    path('contact/', views.contact_page, name='contact'),

    # Accounts
    path('login/', views.login_page, name='login'),
    path('signup/', views.signup_page, name='signup'),
    path('logout/', views.logout_page, name='logout'),
    path('account/', views.account_page, name='account'),
    path('favourite/<slug:slug>/', views.toggle_favourite, name='toggle_favourite'),
    path('alerts/<int:pk>/', views.alert_action, name='alert_action'),

    # REST API
    path('api/', views.api_index, name='api_index'),
    path('api/cities/', views.api_cities, name='api_cities'),
    path('api/cities/<slug:slug>/latest/', views.api_city_latest, name='api_city_latest'),
    path('api/cities/<slug:slug>/history/', views.api_city_history, name='api_city_history'),
    path('api/levels/', views.api_levels, name='api_levels'),
    path('api/predict/', views.api_predict, name='api_predict'),

    # Admin panel
    path('admin/', admin.site.urls),
]
