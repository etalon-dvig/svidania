from django import forms
from django.contrib import admin
from django.contrib.auth.hashers import make_password

from .models import Account, Profile, OtpCode


class AccountForm(forms.ModelForm):
    password_input = forms.CharField(
        widget=forms.PasswordInput(render_value=False),
        required=False,
        label='Пароль',
        help_text='Пароль хранится в виде хеша. При редактировании оставьте пустым, чтобы не менять.',
    )

    class Meta:
        model = Account
        fields = '__all__'
        exclude = ('password',)

    def save(self, commit=True):
        instance = super().save(commit=False)
        raw = self.cleaned_data.get('password_input')
        if raw:
            instance.password = make_password(raw)
        elif not instance.password:
            # новый аккаунт без пароля — пароль не задан (вход недоступен)
            instance.password = make_password(None)
        if commit:
            instance.save()
        return instance


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    form = AccountForm
    list_display = ('email', 'role', 'phone', 'telegram_username', 'telegram_chat_id', 'created_at')
    list_filter = ('role',)
    search_fields = ('email',)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('name', 'account', 'age', 'gender', 'city')
    search_fields = ('name', 'account__email')


@admin.register(OtpCode)
class OtpCodeAdmin(admin.ModelAdmin):
    list_display = ('email', 'expires_at', 'attempts', 'created_at')
