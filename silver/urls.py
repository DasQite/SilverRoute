from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import path
from center import views as v

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", v.home, name="home"),
    path("login/", auth.LoginView.as_view(), name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("register/", v.register, name="register"),
    path("demo/", v.demo, name="demo"),
    path("profile/", v.profile, name="profile"),
    path("activities/<int:pk>/", v.detail, name="detail"),
    path("bookings/", v.records, name="records"),
    path("bookings/<int:pk>/cancel/", v.remove, name="remove"),
    path("bookings/<int:pk>/", v.kit, name="kit"),
    path("cart/", v.carts, name="carts"),
    path("cart/<int:pk>/share/", v.share, name="share"),
    path("cart/<uuid:token>/revoke/", v.revoke, name="revoke"),
    path("s/<uuid:token>/", v.shared, name="shared"),
    path("s/<uuid:token>/pay/<int:seller>/", v.checkout, name="pay_shared"),
    path("cart/<int:pk>/pay/<int:seller>/", v.checkout, name="pay"),
    path("seller/item/<int:pk>/", v.product, name="product"),
    path("staff/import/", v.upload, name="upload"),
    path("api/activities/", v.api_search, name="api_search"),
    path("api/kit/<int:pk>/", v.api_plan, name="api_plan"),
]
