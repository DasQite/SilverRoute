from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import Profile


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ("age", "height", "size", "budget", "shock")


class Registration(UserCreationForm):
    age = forms.IntegerField(label="Возраст, лет", min_value=1, max_value=120)
    field_order = ["username", "age", "password1", "password2"]
