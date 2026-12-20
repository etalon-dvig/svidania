from .services import get_current_account


def account(request):
    """Доступ к текущему аккаунту во всех шаблонах (для шапки)."""
    return {'current_account': get_current_account(request)}
