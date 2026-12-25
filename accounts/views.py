import logging
import re
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db.models import Q
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from core.models import City, Offer, VenueApplication
from core.timezones import TIMEZONES
from ledger.services import get_balance
from meetings.models import Booking, MeetingOutcome
from meetings.services import matching_status
from support.audit import audit
from support.services import (
    notify_organizer_new_account,
    notify_organizer_otp_fallback,
    notify_organizer_venue_application,
)
from .decorators import participant_required
from .models import Account, OtpCode, Profile
from .services import (
    email_is_configured,
    generate_code,
    get_current_account,
    hash_code,
    login_throttled,
    record_login_failure,
    send_otp_email,
    verify_captcha,
)

auth_logger = logging.getLogger('svidania.auth')

OFFER_VERSION = '1.0'
MIN_PASSWORD_LENGTH = 8
LOGIN_MAX_ATTEMPTS = 5
LOGIN_LOCKOUT_MINUTES = 15
PLAYLIST_URL = 'https://vk.com/music/playlist/191833780_26_63edb9387a43b5abff'

DAYS = [('1', 'Пн'), ('2', 'Вт'), ('3', 'Ср'), ('4', 'Чт'), ('5', 'Пт'), ('6', 'Сб'), ('7', 'Вс')]
PARTNER_APPLY_LIMIT = 3
PARTNER_APPLY_WINDOW_SECONDS = 3600


def _rate_limited(email: str) -> bool:
    window = timezone.now() - timedelta(seconds=settings.OTP_SEND_WINDOW_SECONDS)
    return OtpCode.objects.filter(email=email, created_at__gte=window).count() >= settings.OTP_SEND_LIMIT


def _to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _partner_apply_rate_limited(request):
    window_start = timezone.now().timestamp() - PARTNER_APPLY_WINDOW_SECONDS
    stamps = [s for s in request.session.get('partner_apply_ts', []) if s > window_start]
    request.session['partner_apply_ts'] = stamps
    return len(stamps) >= PARTNER_APPLY_LIMIT


def _login(request, account):
    request.session['account_id'] = account.pk
    request.session.pop('pending_email', None)
    request.session.cycle_key()


# --- Регистрация: шаг 1 — ввод email, отправка кода ---
@require_http_methods(['GET', 'POST'])
def register(request):
    if request.method == 'POST':
        email = (request.POST.get('email') or '').strip().lower()
        captcha = request.POST.get('captcha_token', '')

        if not email:
            messages.error(request, 'Укажите email')
            return render(request, 'accounts/register.html', {})
        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, 'Некорректный email')
            return render(request, 'accounts/register.html', {})
        try:
            verify_captcha(captcha)
        except PermissionError as exc:
            messages.error(request, str(exc))
            return render(request, 'accounts/register.html', {})
        if _rate_limited(email):
            messages.error(request, 'Слишком много запросов, попробуйте позже')
            return render(request, 'accounts/register.html', {})

        # Не раскрываем, зарегистрирован ли email: одинаковый ответ для нового
        # и существующего адреса. Код шлём только новым адресам участника.
        if not Account.objects.filter(email=email, role=Account.Role.PARTICIPANT).exists():
            code = generate_code()
            OtpCode.objects.create(
                email=email,
                code_hash=hash_code(code),
                expires_at=timezone.now() + timedelta(seconds=settings.OTP_TTL_SECONDS),
            )
            audit('OTP_REQUESTED', 'email', email, actor_id='', details={'registered': False})
            if not email_is_configured():
                # Почта не настроена — код уходит организатору в Telegram.
                notify_organizer_otp_fallback(email, code)
                messages.error(request, 'Отправка писем временно недоступна. Код подтверждения передан организатору.')
            else:
                try:
                    send_otp_email(email, code)
                except Exception:
                    auth_logger.exception('Не удалось отправить OTP-код на %s', email)
                    notify_organizer_otp_fallback(email, code)
                    messages.error(request, 'Не удалось отправить письмо с кодом. Код подтверждения передан организатору.')

        request.session['pending_email'] = email
        messages.info(request, 'Если этот адрес ещё не зарегистрирован, мы отправили код подтверждения. ПРОВЕРЬТЕ ПАПКУ <СПАМ>')
        return redirect('verify_email')

    return render(request, 'accounts/register.html', {})


# --- Регистрация: шаг 2 — код + задание пароля ---
@require_http_methods(['GET', 'POST'])
def verify_email(request):
    email = request.session.get('pending_email')
    if not email:
        return redirect('register')

    if request.method == 'POST':
        code = (request.POST.get('code') or '').strip()
        password = request.POST.get('password') or ''
        password2 = request.POST.get('password2') or ''

        if password != password2:
            messages.error(request, 'Пароли не совпадают')
            return render(request, 'accounts/verify.html', {'email': email})
        if len(password) < MIN_PASSWORD_LENGTH:
            messages.error(request, f'Пароль должен быть не короче {MIN_PASSWORD_LENGTH} символов')
            return render(request, 'accounts/verify.html', {'email': email})
        try:
            validate_password(password)
        except ValidationError as exc:
            for msg in exc.messages:
                messages.error(request, msg)
            return render(request, 'accounts/verify.html', {'email': email})

        record = OtpCode.objects.filter(email=email, expires_at__gt=timezone.now()).order_by('-created_at').first()
        if not record:
            messages.error(request, 'Код не найден или истёк')
            return render(request, 'accounts/verify.html', {'email': email})
        if record.attempts >= settings.OTP_MAX_ATTEMPTS:
            messages.error(request, 'Превышено число попыток, запросите новый код')
            return render(request, 'accounts/verify.html', {'email': email})
        if hash_code(code) != record.code_hash:
            record.attempts += 1
            record.save(update_fields=['attempts'])
            messages.error(request, 'Неверный код')
            return render(request, 'accounts/verify.html', {'email': email})

        record.delete()
        account = Account.objects.create(email=email, password=make_password(password))
        _login(request, account)
        audit('ACCOUNT_CREATED', 'account', account.pk, actor_id=account.pk, details={'email': account.email})
        notify_organizer_new_account(account)
        return redirect('meetings')

    return render(request, 'accounts/verify.html', {'email': email})


# --- Вход: email + пароль ---
@require_http_methods(['GET', 'POST'])
def login(request):
    if request.method == 'POST':
        if login_throttled(request):
            messages.error(request, 'Слишком много попыток входа — попробуйте позже')
            return render(request, 'accounts/login.html', {})

        email = (request.POST.get('email') or '').strip().lower()
        password = request.POST.get('password') or ''
        account = Account.objects.filter(email=email, role=Account.Role.PARTICIPANT).first()

        if account and account.locked_until and account.locked_until > timezone.now():
            messages.error(request, 'Слишком много неверных попыток — попробуйте позже')
            return render(request, 'accounts/login.html', {})

        if account and check_password(password, account.password):
            account.failed_logins = 0
            account.locked_until = None
            account.save(update_fields=['failed_logins', 'locked_until'])
            _login(request, account)
            audit('LOGIN_SUCCESS', 'account', account.pk, actor_id=account.pk)
            return redirect('meetings')

        record_login_failure(request)

        if account:
            account.failed_logins += 1
            if account.failed_logins >= LOGIN_MAX_ATTEMPTS:
                account.locked_until = timezone.now() + timedelta(minutes=LOGIN_LOCKOUT_MINUTES)
                account.failed_logins = 0
                audit('LOGIN_LOCKED', 'account', account.pk, actor_id=account.pk,
                      details={'email': email, 'lockout_minutes': LOGIN_LOCKOUT_MINUTES})
            else:
                audit('LOGIN_FAILED', 'account', account.pk, actor_id=account.pk,
                      details={'email': email, 'failed_logins': account.failed_logins})
            account.save(update_fields=['failed_logins', 'locked_until'])
        else:
            audit('LOGIN_FAILED', 'account', '', actor_id='', details={'email': email, 'reason': 'not_found'})

        messages.error(request, 'Неверный email или пароль')
    return render(request, 'accounts/login.html', {})


@require_http_methods(['POST'])
def logout_view(request):
    account_id = request.session.get('account_id')
    request.session.flush()
    if account_id:
        audit('LOGOUT', 'account', account_id, actor_id=account_id)
    return redirect('landing')


# --- Восстановление пароля: шаг 1 — email, отправка кода ---
@require_http_methods(['GET', 'POST'])
def password_reset(request):
    if request.method == 'POST':
        email = (request.POST.get('email') or '').strip().lower()

        if not email:
            messages.error(request, 'Укажите email')
            return render(request, 'accounts/password_reset.html', {})
        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, 'Некорректный email')
            return render(request, 'accounts/password_reset.html', {})
        if _rate_limited(email):
            messages.error(request, 'Слишком много запросов, попробуйте позже')
            return render(request, 'accounts/password_reset.html', {})

        account = Account.objects.filter(email=email, role=Account.Role.PARTICIPANT).first()
        if account is not None:
            code = generate_code()
            OtpCode.objects.create(
                email=email,
                code_hash=hash_code(code),
                expires_at=timezone.now() + timedelta(seconds=settings.OTP_TTL_SECONDS),
            )
            audit('PASSWORD_RESET_REQUESTED', 'account', account.pk, actor_id=account.pk,
                  details={'email': email})
            if not email_is_configured():
                notify_organizer_otp_fallback(email, code, purpose='восстановление пароля')
            else:
                try:
                    send_otp_email(email, code)
                except Exception:
                    auth_logger.exception('Не удалось отправить OTP-код на %s', email)
                    notify_organizer_otp_fallback(email, code, purpose='восстановление пароля')

        request.session['pending_reset_email'] = email
        messages.info(request, 'Если такой аккаунт существует, мы отправили код подтверждения.')
        return redirect('password_reset_verify')

    return render(request, 'accounts/password_reset.html', {})


# --- Восстановление пароля: шаг 2 — код + новый пароль ---
@require_http_methods(['GET', 'POST'])
def password_reset_verify(request):
    email = request.session.get('pending_reset_email')
    if not email:
        return redirect('password_reset')

    if request.method == 'POST':
        code = (request.POST.get('code') or '').strip()
        password = request.POST.get('password') or ''
        password2 = request.POST.get('password2') or ''

        if password != password2:
            messages.error(request, 'Пароли не совпадают')
            return render(request, 'accounts/password_reset_verify.html', {'email': email})
        if len(password) < MIN_PASSWORD_LENGTH:
            messages.error(request, f'Пароль должен быть не короче {MIN_PASSWORD_LENGTH} символов')
            return render(request, 'accounts/password_reset_verify.html', {'email': email})
        try:
            validate_password(password)
        except ValidationError as exc:
            for msg in exc.messages:
                messages.error(request, msg)
            return render(request, 'accounts/password_reset_verify.html', {'email': email})

        record = OtpCode.objects.filter(email=email, expires_at__gt=timezone.now()).order_by('-created_at').first()
        if not record:
            messages.error(request, 'Код не найден или истёк')
            return render(request, 'accounts/password_reset_verify.html', {'email': email})
        if record.attempts >= settings.OTP_MAX_ATTEMPTS:
            messages.error(request, 'Превышено число попыток, запросите новый код')
            return render(request, 'accounts/password_reset_verify.html', {'email': email})
        if hash_code(code) != record.code_hash:
            record.attempts += 1
            record.save(update_fields=['attempts'])
            messages.error(request, 'Неверный код')
            return render(request, 'accounts/password_reset_verify.html', {'email': email})

        record.delete()
        account = Account.objects.filter(email=email, role=Account.Role.PARTICIPANT).first()
        account.password = make_password(password)
        account.save(update_fields=['password'])
        request.session.pop('pending_reset_email', None)
        audit('PASSWORD_RESET', 'account', account.pk, actor_id=account.pk, details={'email': email})
        messages.success(request, 'Пароль изменён. Войдите с новым паролем.')
        return redirect('login')

    return render(request, 'accounts/password_reset_verify.html', {'email': email})


# --- Анкета: валидация и сохранение (общее для /app/profile/ и /account/) ---
def _save_profile_from_post(account, data):
    name = (data.get('name') or '').strip()
    age = _to_int(data.get('age'))
    age_from = _to_int(data.get('age_from'))
    age_to = _to_int(data.get('age_to'))
    gender = data.get('gender')
    city_id = data.get('city')
    is_adult = data.get('is_adult') == 'on'
    consent = data.get('consent') == 'on'
    accept_offer = data.get('accept_offer') == 'on'

    errors = []
    if not name:
        errors.append('Укажите имя')
    if age is None or age < 18:
        errors.append('Возраст должен быть не меньше 18')
    if age_from is None or age_to is None or age_from > age_to:
        errors.append('Некорректный диапазон возраста партнёра')
    if gender not in ('MALE', 'FEMALE'):
        errors.append('Укажите пол')
    if not City.objects.filter(pk=city_id).exists():
        errors.append('Выберите город')
    if not is_adult:
        errors.append('Подтвердите возраст 18+')
    if not consent:
        errors.append('Нужно согласие на обработку персональных данных')
    if not accept_offer:
        errors.append('Нужно принять оферту')

    if errors:
        return errors

    values = dict(
        name=name, age=age, gender=gender, city_id=city_id,
        age_from=age_from, age_to=age_to, is_adult=is_adult,
        consent_at=timezone.now() if consent else None,
        offer_version=OFFER_VERSION,
        offer_at=timezone.now() if accept_offer else None,
    )
    profile = Profile.objects.filter(account=account).first()
    if profile:
        for key, value in values.items():
            setattr(profile, key, value)
        profile.save()
    else:
        Profile.objects.create(account=account, **values)
    audit('PROFILE_SAVED', 'account', account.pk, actor_id=account.pk,
          details={'name': values['name'], 'gender': values['gender'], 'city_id': values['city_id']})
    return []


def _valid_phone(value):
    value = (value or '').strip()
    if not value:
        return True  # пустое поле — телефон необязателен
    digits = re.sub(r'\D', '', value)
    if not digits:
        return False  # ввели что-то, но цифр нет
    return 10 <= len(digits) <= 15


def _valid_telegram(value):
    value = (value or '').strip()
    if not value:
        return True  # необязательное поле
    return bool(re.fullmatch(r'@?[A-Za-z0-9_]{5,32}', value))


def _save_contacts_from_post(account, data):
    phone = (data.get('phone') or '').strip()
    telegram = (data.get('telegram_username') or '').strip()
    consent = data.get('contacts_consent') == 'on'

    errors = []
    if phone and not _valid_phone(phone):
        errors.append('Некорректный номер телефона')
    if telegram and not _valid_telegram(telegram):
        errors.append('Некорректный юзернейм Telegram (5–32 символа: буквы, цифры, «_»)')
    if not consent:
        errors.append('Нужно согласие на обработку персональных данных')

    if errors:
        return errors

    account.phone = phone
    account.telegram_username = telegram.lstrip('@')
    account.contacts_consent_at = timezone.now()
    account.save(update_fields=['phone', 'telegram_username', 'contacts_consent_at'])
    audit('CONTACTS_SAVED', 'account', account.pk, actor_id=account.pk,
          details={'has_phone': bool(phone), 'has_telegram': bool(telegram)})
    return []


# --- Публичные страницы ---
def landing(request):
    return render(request, 'pages/landing.html', {
        'active_tab': 'home',
        'playlist_url': PLAYLIST_URL,
    })


def meetings_page(request):
    account = get_current_account(request)
    context = {'active_tab': 'meetings'}

    if account:
        profile = Profile.objects.filter(account=account).first()
        mstatus = matching_status(account)
        past = Booking.objects.filter(
            Q(participant_a=account) | Q(participant_b=account),
            status__in=['COMPLETED', 'CANCELLED'],
        ).order_by('-slot_start', '-created_at')

        history = []
        for booking in past:
            other = booking.participant_b if booking.participant_a_id == account.pk else booking.participant_a
            other_profile = getattr(other, 'profile', None)
            history.append({
                'booking': booking,
                'other_name': other_profile.name if other_profile else '—',
                'outcome': MeetingOutcome.objects.filter(booking=booking).first(),
            })

        context.update({
            'profile': profile,
            'balance': get_balance(account),
            'searching': mstatus['searching'],
            'active_booking': mstatus['active_booking'],
            'history': history,
        })

    return render(request, 'pages/meetings.html', context)


@require_http_methods(['GET', 'POST'])
def account_page(request):
    account = get_current_account(request)
    if account is None:
        return render(request, 'pages/account.html', {'active_tab': 'account', 'account': None})

    profile = Profile.objects.filter(account=account).first()
    cities = City.objects.order_by('name')
    errors = []
    contact_errors = []

    if request.method == 'POST':
        form_type = request.POST.get('form_type')
        if form_type == 'profile':
            errors = _save_profile_from_post(account, request.POST)
            if not errors:
                messages.success(request, 'Анкета сохранена')
                return redirect('account')
        elif form_type == 'contacts':
            contact_errors = _save_contacts_from_post(account, request.POST)
            if not contact_errors:
                messages.success(request, 'Контакты сохранены')
                return redirect('account')

    return render(request, 'pages/account.html', {
        'active_tab': 'account',
        'account': account,
        'profile': profile,
        'cities': cities,
        'errors': errors,
        'contact_errors': contact_errors,
        'selected_city': profile.city_id if profile else '',
        'balance': get_balance(account),
        'public_offer': Offer.current(Offer.Kind.PUBLIC),
    })


def offer_page(request):
    public_offer = Offer.current(Offer.Kind.PUBLIC)
    venue_offer = Offer.current(Offer.Kind.VENUE)
    return render(request, 'pages/offer.html', {
        'active_tab': 'offer',
        'public_offer': public_offer,
        'venue_offer': venue_offer,
    })


def contacts_page(request):
    return render(request, 'pages/contacts.html', {'active_tab': 'contacts'})


@require_http_methods(['GET', 'POST'])
def partner_apply(request):
    context = {'timezones': TIMEZONES, 'days': DAYS, 'playlist_url': PLAYLIST_URL}

    if request.method == 'POST':
        if _partner_apply_rate_limited(request):
            messages.error(request, 'Слишком много заявок — попробуйте позже')
            return render(request, 'pages/partner.html', context)

        data = request.POST
        required = [
            'name', 'city', 'address', 'admin_name', 'admin_phone',
            'avg_check', 'tables_count', 'open_time', 'close_time', 'timezone',
            'legal_name', 'inn', 'representative_name', 'authority_basis',
        ]
        errors = []
        for field in required:
            if not (data.get(field) or '').strip():
                errors.append('Заполните обязательные поля')

        submitted_days = data.getlist('days')
        if not submitted_days:
            errors.append('Укажите хотя бы один день приёма бронирований')

        booking_days = []
        for d in submitted_days:
            try:
                day = int(d)
            except (TypeError, ValueError):
                day = 0
            if day not in range(1, 8):
                errors.append('Некорректный день приёма бронирований')
                break
            booking_days.append(day)

        avg_check = _to_int(data.get('avg_check'))
        tables_count = _to_int(data.get('tables_count'))
        if avg_check is None or not (0 <= avg_check <= 1_000_000):
            errors.append('Некорректный средний чек')
        if tables_count is None or not (1 <= tables_count <= 1000):
            errors.append('Некорректное количество столиков')

        if data.get('offer_accepted') != 'on':
            errors.append('Подтвердите полномочия и принятие оферты')
        if data.get('requirements_accepted') != 'on':
            errors.append('Подтвердите обязательства по обслуживанию')
        if data.get('data_consent') != 'on':
            errors.append('Нужно согласие на обработку данных')

        if errors:
            messages.error(request, 'Проверьте форму: заполнены не все обязательные поля')
            context.update({'submitted': request.POST, 'submitted_days': submitted_days})
            return render(request, 'pages/partner.html', context)

        stamps = request.session.get('partner_apply_ts', [])
        stamps.append(timezone.now().timestamp())
        request.session['partner_apply_ts'] = stamps[-20:]

        application = VenueApplication.objects.create(
            name=(data.get('name') or '').strip(),
            city=(data.get('city') or '').strip(),
            address=(data.get('address') or '').strip(),
            admin_name=(data.get('admin_name') or '').strip(),
            admin_phone=(data.get('admin_phone') or '').strip(),
            avg_check=avg_check or 0,
            tables_count=tables_count or 1,
            open_time=data.get('open_time') or '17:00',
            close_time=data.get('close_time') or '22:00',
            timezone=(data.get('timezone') or '').strip(),
            booking_days=booking_days,
            legal_name=(data.get('legal_name') or '').strip(),
            inn=(data.get('inn') or '').strip(),
            representative_name=(data.get('representative_name') or '').strip(),
            authority_basis=(data.get('authority_basis') or '').strip(),
            offer_accepted=True,
            requirements_accepted=True,
            payee_name=(data.get('payee_name') or '').strip(),
            payee_inn=(data.get('payee_inn') or '').strip(),
            kpp=(data.get('kpp') or '').strip(),
            account_number=(data.get('account_number') or '').strip(),
            bank_name=(data.get('bank_name') or '').strip(),
            bic=(data.get('bic') or '').strip(),
            correspondent_account=(data.get('correspondent_account') or '').strip(),
            data_consent=True,
            status=VenueApplication.Status.PENDING,
        )
        audit('VENUE_APPLICATION_CREATED', 'venue_application', application.pk, actor_id='',
              details={'name': application.name, 'city': application.city})
        notify_organizer_venue_application(application)
        messages.success(request, 'Заявка принята. Организатор свяжется с вами после проверки.')
        return redirect('partner_apply')

    return render(request, 'pages/partner.html', context)


# --- Защищённые страницы участника (прежние маршруты) ---
@participant_required
def home(request):
    return redirect('meetings')


@participant_required
@require_http_methods(['GET', 'POST'])
def contacts(request):
    account = request.account
    if request.method == 'POST':
        _save_contacts_from_post(account, request.POST)
        messages.success(request, 'Контакты сохранены')
        return redirect('account')
    return render(request, 'accounts/contacts.html', {'account': account})


@participant_required
def profile(request):
    account = request.account
    cities = City.objects.order_by('name')
    profile = Profile.objects.filter(account=account).first()
    errors = []

    if request.method == 'POST':
        errors = _save_profile_from_post(account, request.POST)
        if not errors:
            return redirect('account')

    return render(request, 'accounts/profile.html', {
        'profile': profile,
        'cities': cities,
        'errors': errors,
        'selected_city': profile.city_id if profile else '',
    })
