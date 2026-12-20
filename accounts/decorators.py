from functools import wraps

from django.shortcuts import redirect


def participant_required(view):
    """Доступ только для авторизованного участника (сессия с account_id)."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        from .services import get_current_account

        account = get_current_account(request)
        if account is None:
            return redirect('login')
        request.account = account
        return view(request, *args, **kwargs)

    return wrapper


def venue_required(view):
    """Доступ только для авторизованного представителя заведения (venue_account_id)."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        from .services import get_current_venue_account

        account = get_current_venue_account(request)
        if account is None:
            return redirect('venue_login')
        venue = getattr(account, 'venue', None)
        if venue is None:
            return redirect('venue_login')
        request.venue_account = account
        request.venue = venue
        return view(request, *args, **kwargs)

    return wrapper
